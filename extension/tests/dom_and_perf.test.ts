import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  invalidateLocalToken,
  invalidateSyncConfig,
  requestBackend,
  resetWorkerStateForTests,
} from '~/lib/background/worker_logic';
import { domScanner } from '~/lib/content/dom_scanner';
import { hasPromptLeak, isCodeLike, scanPageForIssues } from '~/lib/content/page_scanner';
import { createTextReplacer } from '~/lib/content/text_replacer';
import {
  createViewportTranslator,
  type ContentTranslationState,
  type ViewportTranslatorApi,
} from '~/lib/content/viewport_translator';
import { api, invalidateOptionsCache } from '~/utils/api';
import {
  MAX_BATCH_SIZE,
  SETTINGS_STORAGE_KEY,
  SKIP_SELECTOR,
  TOKEN_STORAGE_KEY,
} from '~/utils/constants';
import { detectLanguage, shouldSkipTranslation } from '~/utils/language_detector';
import { DEFAULT_SETTINGS, parseDisabledHosts, PRESETS } from '~/utils/settings';
import type { TranslateItem } from '~/utils/types';

interface MockCounters {
  closest: number;
  getBoundingClientRect: number;
}

interface MockStyle {
  display: string;
  visibility: string;
  opacity: string;
}

interface MockRect {
  top: number;
  left: number;
  bottom: number;
  right: number;
  width: number;
  height: number;
}

interface MockElement {
  nodeType: 1;
  tagName: string;
  className: string;
  dataset: Record<string, string>;
  children: MockElement[];
  parentElement: MockElement | null;
  _style: MockStyle;
  _rect: MockRect;
  closest: (selector: string) => MockElement | null;
  getBoundingClientRect: () => MockRect;
  contains: (target: unknown) => boolean;
}

interface MockTextNode {
  nodeType: 3;
  nodeValue: string;
  parentElement: MockElement | null;
}

function createMockElement({
  tagName = 'DIV',
  className = '',
  dataset = {},
  children = [],
  parentElement = null,
  style = { display: 'block', visibility: 'visible', opacity: '1' },
  rect = { top: 10, left: 10, bottom: 30, right: 200, width: 190, height: 20 },
  closestMatch = null,
  counters = null,
}: {
  tagName?: string;
  className?: string;
  dataset?: Record<string, string>;
  children?: MockElement[];
  parentElement?: MockElement | null;
  style?: MockStyle;
  rect?: MockRect;
  closestMatch?: ((selector: string) => MockElement | null) | MockElement | null;
  counters?: MockCounters | null;
} = {}): MockElement {
  const element: MockElement = {
    nodeType: 1,
    tagName,
    className,
    dataset,
    children,
    parentElement,
    _style: style,
    _rect: rect,
    closest(selector: string) {
      if (counters) counters.closest += 1;
      if (typeof closestMatch === 'function') return closestMatch(selector);
      return closestMatch;
    },
    getBoundingClientRect() {
      if (counters) counters.getBoundingClientRect += 1;
      return this._rect;
    },
    contains(target: unknown) {
      let current = target as MockElement | null;
      while (current) {
        if (current === this) return true;
        current = current.parentElement;
      }
      return false;
    },
  };

  for (const child of children) {
    if (child && !child.parentElement) {
      child.parentElement = element;
    }
  }

  return element;
}

function createTextNode(nodeValue: string, parentElement: MockElement | null): Text {
  const node: MockTextNode = {
    nodeType: 3,
    nodeValue,
    parentElement,
  };
  return node as unknown as Text;
}

async function withDomEnvironment<T>(
  {
    lang = 'en',
    textNodes = [],
    getComputedStyleSpy,
  }: {
    lang?: string;
    textNodes?: Text[];
    getComputedStyleSpy?: (el: MockElement) => void;
  },
  fn: (ctx: { body: MockElement }) => Promise<T> | T,
): Promise<T> {
  const g = globalThis as Record<string, unknown>;
  const prev = {
    chrome: g.chrome,
    browser: g.browser,
    document: g.document,
    window: g.window,
    NodeFilter: g.NodeFilter,
    fetch: g.fetch,
  };

  const body = createMockElement({ tagName: 'BODY' });
  const nodeFilter = {
    SHOW_TEXT: 4,
    FILTER_ACCEPT: 1,
    FILTER_REJECT: 2,
  };

  g.NodeFilter = nodeFilter;
  g.window = {
    innerHeight: 800,
    innerWidth: 1200,
    getComputedStyle(el: MockElement) {
      if (getComputedStyleSpy) getComputedStyleSpy(el);
      return el._style || { display: 'block', visibility: 'visible', opacity: '1' };
    },
  };
  g.document = {
    documentElement: { lang },
    body,
    createTreeWalker(
      _root: unknown,
      _whatToShow: unknown,
      filter?: { acceptNode: (node: Node) => number },
    ) {
      let index = 0;
      return {
        nextNode() {
          while (index < textNodes.length) {
            const candidate = textNodes[index++];
            if (
              candidate &&
              (!filter || filter.acceptNode(candidate) === nodeFilter.FILTER_ACCEPT)
            ) {
              return candidate;
            }
          }
          return null;
        },
      };
    },
  };

  try {
    return await fn({ body });
  } finally {
    for (const [key, value] of Object.entries(prev)) {
      if (value === undefined) {
        delete g[key];
      } else {
        g[key] = value;
      }
    }
  }
}

describe('DOM, language detection, perf caching, and settings', () => {
  afterEach(() => {
    vi.useRealTimers();
    invalidateOptionsCache();
    resetWorkerStateForTests();
  });

  it('languageDetector strips URLs, inline code, and placeholders and detects technical ID/EN', () => {
    const techId =
      'Pastikan berkas konfigurasi di https://example.com/docs/setup/guide/index.html dan perintah `npm run build` serta {{CODE_0}} tersedia untuk pengguna.';
    const idResult = detectLanguage(techId);
    expect(idResult.language).toBe('id');
    expect(shouldSkipTranslation(techId)).toBe(true);

    const techEn =
      'Before you configure `my_service` at https://example.com/api/v1/docs with {{CODE_0}}, each step should ensure these values will work without errors.';
    const enResult = detectLanguage(techEn);
    expect(enResult.language).toBe('en');
    expect(shouldSkipTranslation(techEn)).toBe(false);

    const onlyTechTokens = 'See https://example.com/a/b/c `fooBarBaz` {{CODE_12}}';
    expect(detectLanguage(onlyTechTokens).language).toBe('unknown');

    // Aligned thresholds with server/app/utils/language_detector.py:
    // id requires indonesianScore > englishScore (not * 1.35): 4 id hits vs 3 en hits out of 10 words
    const mixedIdDominant = 'dan untuk dengan dari and for with alpha beta gamma';
    expect(detectLanguage(mixedIdDominant).language).toBe('id');
    expect(shouldSkipTranslation(mixedIdDominant)).toBe(true);

    // en requires englishScore > indonesianScore * 1.2: 4 en hits vs 4 id hits -> unknown; 5 en hits vs 4 id hits -> en
    const tiedEnId = 'and for with from dan untuk dengan dari alpha beta';
    expect(detectLanguage(tiedEnId).language).toBe('unknown');

    const mixedEnDominant = 'and for with from this dan untuk dengan dari alpha';
    expect(detectLanguage(mixedEnDominant).language).toBe('en');
    expect(shouldSkipTranslation(mixedEnDominant)).toBe(false);
  });

  it('domScanner caches per-parent visibility and viewport checks within a scan', async () => {
    const styleCalls: MockElement[] = [];
    const counters: MockCounters = { closest: 0, getBoundingClientRect: 0 };
    const textNodes: Text[] = [];

    await withDomEnvironment(
      {
        textNodes,
        getComputedStyleSpy: (el) => {
          styleCalls.push(el);
        },
      },
      ({ body }) => {
        const paragraph = createMockElement({
          tagName: 'P',
          parentElement: body,
          counters,
        });
        const hiddenCounters: MockCounters = { closest: 0, getBoundingClientRect: 0 };
        const hiddenDiv = createMockElement({
          tagName: 'DIV',
          parentElement: body,
          style: { display: 'none', visibility: 'visible', opacity: '1' },
          counters: hiddenCounters,
        });
        const codeCounters: MockCounters = { closest: 0, getBoundingClientRect: 0 };
        const codeBlock = createMockElement({
          tagName: 'CODE',
          parentElement: body,
          closestMatch: () => createMockElement({ tagName: 'CODE' }),
          counters: codeCounters,
        });

        const visibleSiblings = [
          createTextNode('First sibling prose sentence.', paragraph),
          createTextNode('Second sibling prose sentence.', paragraph),
          createTextNode('Third sibling prose sentence.', paragraph),
          createTextNode('Fourth sibling prose sentence.', paragraph),
        ];
        const hiddenSiblings = [
          createTextNode('Hidden sibling text one.', hiddenDiv),
          createTextNode('Hidden sibling text two.', hiddenDiv),
        ];
        const skippedSiblings = [
          createTextNode('Skipped code prose one.', codeBlock),
          createTextNode('Skipped code prose two.', codeBlock),
        ];

        textNodes.push(...visibleSiblings, ...hiddenSiblings, ...skippedSiblings);

        const collected = domScanner.collectTextNodes({ visibleOnly: true }, new Map());

        expect(collected).toHaveLength(4);
        expect(collected).toEqual(visibleSiblings);
        expect(styleCalls.filter((el) => el === paragraph)).toHaveLength(1);
        expect(counters.getBoundingClientRect).toBe(1);
        expect(counters.closest).toBe(1);

        expect(styleCalls.filter((el) => el === hiddenDiv)).toHaveLength(1);
        expect(hiddenCounters.getBoundingClientRect).toBe(0);
        expect(hiddenCounters.closest).toBe(1);

        expect(codeCounters.closest).toBe(1);
        expect(styleCalls.filter((el) => el === codeBlock)).toHaveLength(0);

        // Direct single-node call without scanCache remains backward compatible
        expect(
          domScanner.isTranslatableNode(visibleSiblings[0]!, { visibleOnly: true }, new Map()),
        ).toBe(true);
        expect(counters.getBoundingClientRect).toBe(2);
        expect(counters.closest).toBe(2);
      },
    );
  });

  it('domScanner accepts short prose fragments and rejects code-like tokens', async () => {
    await withDomEnvironment({}, ({ body }) => {
      const inlineCodeChild = createMockElement({ tagName: 'CODE' });
      const proseWithInline = createMockElement({
        tagName: 'P',
        parentElement: body,
        children: [inlineCodeChild],
      });
      const headingWithSpan = createMockElement({
        tagName: 'H2',
        parentElement: body,
        children: [createMockElement({ tagName: 'SPAN' })],
      });
      const plainParagraph = createMockElement({
        tagName: 'P',
        parentElement: body,
      });
      const plainButton = createMockElement({
        tagName: 'BUTTON',
        parentElement: body,
      });
      const plainDiv = createMockElement({
        tagName: 'DIV',
        parentElement: body,
      });

      for (const bad of [
        '',
        '   ',
        '--- === ***',
        '1234567890',
        'camelCaseIdentifier',
        'snake_case_identifier',
        '--verbose-flag',
        'v1.2.3',
        '/path/to/file',
        'src/content/dom_scanner.js',
        'runTask()',
      ]) {
        expect(
          domScanner.isTranslatableNode(createTextNode(bad, plainDiv), {}, new Map()),
          `Expected token to be rejected: ${bad}`,
        ).toBe(false);
      }

      // Accepted >= 10 char prose
      expect(
        domScanner.isTranslatableNode(createTextNode('Configuration', plainDiv), {}, new Map()),
      ).toBe(true);

      // Accepted 4 <= len < 10 with space and alphabetic word
      expect(
        domScanner.isTranslatableNode(createTextNode('See also', plainDiv), {}, new Map()),
      ).toBe(true);

      // Accepted 4 <= len < 10 inside prose element with inline child element
      expect(
        domScanner.isTranslatableNode(createTextNode('Call ', proseWithInline), {}, new Map()),
      ).toBe(true);
      expect(
        domScanner.isTranslatableNode(createTextNode('Setup', headingWithSpan), {}, new Map()),
      ).toBe(true);

      // Rejected < 10 single words without spaces outside inline-child prose parents, or < 4 chars
      expect(
        domScanner.isTranslatableNode(createTextNode('Save', plainButton), {}, new Map()),
      ).toBe(false);
      expect(
        domScanner.isTranslatableNode(createTextNode('Click', plainParagraph), {}, new Map()),
      ).toBe(false);
      expect(
        domScanner.isTranslatableNode(createTextNode('For ', proseWithInline), {}, new Map()),
      ).toBe(false);
    });
  });

  it('viewportTranslator deduplicates identical trimmed text in translateNodeBatch', async () => {
    const textNodes: Text[] = [];

    await withDomEnvironment({ textNodes }, async ({ body }) => {
      const container = createMockElement({ tagName: 'DIV', parentElement: body });
      const node1 = createTextNode('Submit form', container);
      const node2 = createTextNode('  Submit form  ', container);
      const node3 = createTextNode('Cancel order', container);
      const node4 = createTextNode('Submit form', container);
      textNodes.push(node1, node2, node3, node4);

      const state: ContentTranslationState = {
        originalTextMap: new Map(),
        translationCache: new Map(),
        priorityQueue: [],
        backgroundQueue: [],
        queuedNodeSet: new Set(),
        priorityNodeSet: new Set(),
        backgroundNodeSet: new Set(),
        autoTranslatePreference: true,
        autoTranslateEnabled: true,
        maxBatchSize: MAX_BATCH_SIZE,
        activeModel: 'test-model',
        translationProfile: 'profile-1',
        optionsFingerprint: '',
        cacheContext: {
          translationProfile: 'profile-1',
          model: 'test-model',
          optionsFingerprint: '',
        },
        priorityTimer: null,
        backgroundTimer: null,
        isProcessingQueue: false,
        isApplyingTranslations: false,
        activePageToken: 1,
      };

      const textReplacer = createTextReplacer({
        originalTextMap: state.originalTextMap,
        translationCache: state.translationCache,
        isTranslatableNode: (node, options = {}) =>
          domScanner.isTranslatableNode(node, options, state.originalTextMap),
        getApplyingState: () => state.isApplyingTranslations,
        setApplyingState: (val) => {
          state.isApplyingTranslations = val;
        },
        getCacheContext: () => state.cacheContext,
      });

      const apiCalls: TranslateItem[][] = [];
      const mockApi: ViewportTranslatorApi = {
        async translateBatch(items) {
          apiCalls.push(items);
          return {
            model: 'test-model',
            translation_profile: 'profile-1',
            results: items.map((item) => ({
              id: item.id,
              translated_text:
                item.text === 'Submit form' ? 'Kirim formulir' : 'Batalkan pesanan',
            })),
          };
        },
      };

      const viewportTranslator = createViewportTranslator({
        state,
        domScanner,
        textReplacer,
        api: mockApi,
      });

      const response = await viewportTranslator.translateViewportNow();
      expect(response.ok).toBe(true);
      expect(apiCalls).toHaveLength(1);
      expect(apiCalls[0]).toHaveLength(2);
      expect(apiCalls[0]?.map((item) => item.text)).toEqual(['Submit form', 'Cancel order']);

      expect(node1.nodeValue).toBe('Kirim formulir');
      expect(node2.nodeValue).toBe('  Kirim formulir  ');
      expect(node3.nodeValue).toBe('Batalkan pesanan');
      expect(node4.nodeValue).toBe('Kirim formulir');
    });
  });

  it('api and worker_logic cache storage reads when onChanged exists and invalidate cleanly', async () => {
    await withDomEnvironment({}, async () => {
      invalidateOptionsCache();
      resetWorkerStateForTests();

      const g = globalThis as Record<string, unknown>;
      type StorageListener = (
        changes: Record<string, { newValue?: unknown }>,
        areaName: string,
      ) => void;

      const listeners: StorageListener[] = [];
      let syncReads = 0;
      let currentSettings = { numCtx: 1024, apiBaseUrl: 'http://127.0.0.1:8000' };
      const sendCalls: Array<{ payload?: { options?: { num_ctx?: number } } }> = [];

      const syncRef1 = {
        get: async () => {
          syncReads += 1;
          return { [SETTINGS_STORAGE_KEY]: { ...currentSettings } };
        },
      };
      const onChanged = {
        addListener(fn: StorageListener) {
          listeners.push(fn);
        },
      };

      const mockChrome: Record<string, unknown> = {
        runtime: {
          sendMessage: async (msg: { payload?: { options?: { num_ctx?: number } } }) => {
            sendCalls.push(msg);
            return { ok: true, data: { results: [] } };
          },
        },
        storage: {
          sync: syncRef1,
          onChanged,
        },
      };
      g.chrome = mockChrome;

      await api.translateBatch([{ id: '1', text: 'First' }]);
      await api.translateBatch([{ id: '2', text: 'Second' }]);
      expect(syncReads).toBe(1);
      expect(sendCalls[0]?.payload?.options?.num_ctx).toBe(1024);
      expect(sendCalls[1]?.payload?.options?.num_ctx).toBe(1024);

      // Fire storage.onChanged to invalidate cache
      currentSettings = { numCtx: 2048, apiBaseUrl: 'http://127.0.0.1:8000' };
      listeners.forEach((fn) =>
        fn({ [SETTINGS_STORAGE_KEY]: { newValue: currentSettings } }, 'sync'),
      );

      await api.translateBatch([{ id: '3', text: 'Third' }]);
      expect(syncReads).toBe(2);
      expect(sendCalls[2]?.payload?.options?.num_ctx).toBe(2048);

      // Replace chrome.storage.sync reference directly
      let sync2Reads = 0;
      (mockChrome.storage as Record<string, unknown>).sync = {
        get: async () => {
          sync2Reads += 1;
          return { [SETTINGS_STORAGE_KEY]: { numCtx: 4096 } };
        },
      };
      await api.translateBatch([{ id: '4', text: 'Fourth' }]);
      expect(sync2Reads).toBe(1);
      expect(sendCalls[3]?.payload?.options?.num_ctx).toBe(4096);

      // Remove onChanged -> caching must stay disabled
      let uncachedReads = 0;
      g.chrome = {
        runtime: mockChrome.runtime,
        storage: {
          sync: {
            get: async () => {
              uncachedReads += 1;
              return { [SETTINGS_STORAGE_KEY]: { numCtx: uncachedReads * 100 } };
            },
          },
        },
      };
      await api.translateBatch([{ id: '5', text: 'Fifth' }]);
      await api.translateBatch([{ id: '6', text: 'Sixth' }]);
      expect(uncachedReads).toBe(2);
      expect(sendCalls[4]?.payload?.options?.num_ctx).toBe(100);
      expect(sendCalls[5]?.payload?.options?.num_ctx).toBe(200);

      // Verify worker_logic caching with onChanged + selective invalidation
      resetWorkerStateForTests();
      const swListeners: StorageListener[] = [];
      let swSyncReads = 0;
      let swLocalReads = 0;
      let swBaseUrl = 'http://127.0.0.1:8000';
      const swToken = 'abcdefghijklmnopqrstuvwxyz-0123456789-token';

      g.chrome = {
        storage: {
          sync: {
            get: async () => {
              swSyncReads += 1;
              return { [SETTINGS_STORAGE_KEY]: { apiBaseUrl: swBaseUrl } };
            },
          },
          local: {
            get: async () => {
              swLocalReads += 1;
              return { [TOKEN_STORAGE_KEY]: swToken };
            },
          },
          onChanged: {
            addListener(fn: StorageListener) {
              swListeners.push(fn);
            },
          },
        },
      };

      const fetchedUrls: string[] = [];
      g.fetch = async (url: RequestInfo | URL) => {
        fetchedUrls.push(String(url));
        return { ok: true, status: 200, json: async () => ({ status: 'ok' }) } as Response;
      };

      await requestBackend('health');
      await requestBackend('health');
      expect(swSyncReads).toBe(1);
      expect(swLocalReads).toBe(1);

      // Invalidate only sync
      swBaseUrl = 'http://localhost:9000';
      swListeners.forEach((fn) =>
        fn({ [SETTINGS_STORAGE_KEY]: { newValue: { apiBaseUrl: swBaseUrl } } }, 'sync'),
      );
      await requestBackend('health');
      expect(swSyncReads).toBe(2);
      expect(swLocalReads).toBe(1);
      expect(fetchedUrls[2]).toBe('http://localhost:9000/api/v1/health/');

      // Also verify direct invalidation helpers work cleanly
      invalidateSyncConfig();
      invalidateLocalToken();
    });
  });

  it('options presets and disabledHosts parser prevent batch truncation and normalize host rules', () => {
    expect(DEFAULT_SETTINGS.numCtx).toBe(4096);
    expect(DEFAULT_SETTINGS.numPredict).toBeGreaterThanOrEqual(1024);
    expect(PRESETS.subtitle.numPredict).toBeGreaterThanOrEqual(512);
    expect(PRESETS.balanced.numPredict).toBeGreaterThanOrEqual(1024);
    expect(PRESETS.quality.numPredict).toBeGreaterThanOrEqual(2048);
    expect(PRESETS.balanced.numCtx).toBeLessThanOrEqual(4096);
    expect(PRESETS.quality.numCtx).toBeLessThanOrEqual(4096);

    const parsed = parseDisabledHosts(
      'https://docs.github.com/en/actions\nGITHUB.COM\nlocalhost:3000, docs.github.com\n',
    );
    expect(parsed).toEqual(['docs.github.com', 'github.com', 'localhost']);
  });

  it('SKIP_SELECTOR excludes live regions, editable fields, timestamps, and caption overlays', () => {
    const selectors = SKIP_SELECTOR.split(',').map((s) => s.trim());
    for (const required of [
      'time',
      '[contenteditable="true"]',
      '[contenteditable=""]',
      '[aria-live="polite"]',
      '[aria-live="assertive"]',
      '.ytp-caption-segment',
      '.captions-text',
      '.caption-window',
      '.vjs-text-track-display',
      '.shaka-text-container',
      '.jw-captions',
      '.plyr__captions',
      '[data-purpose="captions-cue-text"]',
    ]) {
      expect(selectors).toContain(required);
    }
  });

  it('anti-flicker circuit breaker freezes elements after external reverts or rapid re-translations and domScanner skips them', async () => {
    vi.useFakeTimers();
    const textNodes: Text[] = [];

    await withDomEnvironment({ textNodes }, ({ body }) => {
      const parentEl = createMockElement({
        tagName: 'DIV',
        parentElement: body,
      }) as unknown as Element;
      const childSpan = createMockElement({
        tagName: 'SPAN',
        parentElement: parentEl as unknown as MockElement,
      }) as unknown as Element;
      const normalEl = createMockElement({
        tagName: 'P',
        parentElement: body,
      }) as unknown as Element;

      const originalTextMap = new Map<Text, string>();
      const replacer = createTextReplacer({
        originalTextMap,
        translationCache: new Map(),
        isTranslatableNode: (node, options = {}) =>
          domScanner.isTranslatableNode(node, options, originalTextMap),
        getApplyingState: () => false,
        setApplyingState: () => {},
        getCacheContext: () => ({
          translationProfile: 'p1',
          model: 'm1',
          optionsFingerprint: '',
        }),
      });

      const revertNode = createTextNode('Live status update', parentEl as unknown as MockElement);
      const descendantNode = createTextNode('Child status detail', childSpan as unknown as MockElement);
      const normalNode = createTextNode('Normal paragraph text', normalEl as unknown as MockElement);
      textNodes.push(revertNode, descendantNode, normalNode);

      // 1st external revert does not freeze; window resets after 5000ms
      expect(replacer.recordExternalRevert(revertNode)).toBe(false);
      expect(replacer.isElementFrozen(parentEl)).toBe(false);

      vi.advanceTimersByTime(5001);
      expect(replacer.recordExternalRevert(revertNode)).toBe(false);
      expect(replacer.isElementFrozen(parentEl)).toBe(false);

      // 2nd external revert within 5000ms freezes parentEl and descendants
      expect(replacer.recordExternalRevert(revertNode)).toBe(true);
      expect(replacer.isElementFrozen(parentEl)).toBe(true);
      expect(replacer.isElementFrozen(childSpan)).toBe(true);

      const frozenOpt = {
        isElementFrozen: (el: Element) => replacer.isElementFrozen(el),
      };
      expect(domScanner.isTranslatableNode(revertNode, frozenOpt, originalTextMap)).toBe(false);
      expect(domScanner.isTranslatableNode(descendantNode, frozenOpt, originalTextMap)).toBe(false);
      expect(domScanner.isTranslatableNode(normalNode, frozenOpt, originalTextMap)).toBe(true);
      expect(domScanner.collectTextNodes(frozenOpt, originalTextMap)).toEqual([normalNode]);

      // Reset clears frozen state
      replacer.resetFlickerTracking();
      expect(replacer.isElementFrozen(parentEl)).toBe(false);
      expect(domScanner.isTranslatableNode(revertNode, frozenOpt, originalTextMap)).toBe(true);

      // >= 3 rapid re-translations for same normalized original text within 5000ms freeze parentEl
      const rapidNode = createTextNode('Submit form', parentEl as unknown as MockElement);
      expect(
        replacer.applyTranslation(rapidNode, 'Submit form', 'Kirim formulir', {
          saveToCache: false,
        }),
      ).toBe(true);
      rapidNode.nodeValue = 'Submit form';
      expect(
        replacer.applyTranslation(rapidNode, 'Submit form', 'Kirim formulir', {
          saveToCache: false,
        }),
      ).toBe(true);
      expect(replacer.isElementFrozen(parentEl)).toBe(false);

      rapidNode.nodeValue = 'Submit form';
      expect(
        replacer.applyTranslation(rapidNode, 'Submit form', 'Kirim formulir', {
          saveToCache: false,
        }),
      ).toBe(true);
      expect(replacer.isElementFrozen(parentEl)).toBe(true);

      // 4th attempt is blocked while frozen
      rapidNode.nodeValue = 'Submit form';
      expect(
        replacer.applyTranslation(rapidNode, 'Submit form', 'Kirim formulir', {
          saveToCache: false,
        }),
      ).toBe(false);
      expect(rapidNode.nodeValue).toBe('Submit form');
    });
  });

  it('aggressive pre-filter rejects CLI, code, URLs, metadata while keeping English prose and 3-word ID phrases', async () => {
    await withDomEnvironment({}, ({ body }) => {
      const plainDiv = createMockElement({ tagName: 'DIV', parentElement: body });

      for (const rejected of [
        'npm install react-dom',
        'git checkout -b feat/perf',
        'docker compose up -d',
        'pip install -r requirements.txt',
        'curl https://example.com/api',
        'const res = await fetch(url);',
        'import { useState } from "react";',
        'def run_task(ctx):',
        'SELECT id, name FROM users WHERE active = 1',
        'items.map((x) => { return x.id; })',
        '(https://example.com/docs)',
        '[mailto:team@example.com]',
        '(/var/log/server.log)',
        '@octocat · 2h ago',
        '#TypeScript',
        '2026-12-13T14:30:00Z',
        '128.5 MB',
        'HTTP 404',
        'v2.4.1 beta',
        'a1b2c3d4e5f6a1b2c3d4',
      ]) {
        expect(
          domScanner.isGoodText(rejected, plainDiv as unknown as Element),
          `Expected pre-filter to reject: ${rejected}`,
        ).toBe(false);
      }

      for (const accepted of [
        'Install React in 5 minutes',
        'Click Submit to save',
        'Select an item from the menu',
        'Update your account settings',
        'Return to the previous page',
      ]) {
        expect(
          domScanner.isGoodText(accepted, plainDiv as unknown as Element),
          `Expected pre-filter to accept: ${accepted}`,
        ).toBe(true);
      }

      expect(detectLanguage('Simpan pengaturan baru').language).toBe('id');
      expect(detectLanguage('Tampilkan semua komentar').language).toBe('id');
      expect(detectLanguage('Buka halaman beranda').language).toBe('id');
      expect(detectLanguage('Simpan pengaturan').language).toBe('unknown');
      expect(detectLanguage('Open home page').language).toBe('unknown');
    });
  });

  it('viewportTranslator renders items progressively on onItem before stream resolves', async () => {
    const textNodes: Text[] = [];

    await withDomEnvironment({ textNodes }, async ({ body }) => {
      const container = createMockElement({ tagName: 'DIV', parentElement: body });
      const node1 = createTextNode('First stream item', container);
      const node2 = createTextNode('Second stream item', container);
      textNodes.push(node1, node2);

      const state: ContentTranslationState = {
        originalTextMap: new Map(),
        translationCache: new Map(),
        priorityQueue: [],
        backgroundQueue: [],
        queuedNodeSet: new Set(),
        priorityNodeSet: new Set(),
        backgroundNodeSet: new Set(),
        autoTranslatePreference: true,
        autoTranslateEnabled: true,
        maxBatchSize: MAX_BATCH_SIZE,
        activeModel: null,
        translationProfile: null,
        optionsFingerprint: '',
        cacheContext: null,
        priorityTimer: null,
        backgroundTimer: null,
        isProcessingQueue: false,
        isApplyingTranslations: false,
        activePageToken: 1,
      };

      const textReplacer = createTextReplacer({
        originalTextMap: state.originalTextMap,
        translationCache: state.translationCache,
        isTranslatableNode: (node, options = {}) =>
          domScanner.isTranslatableNode(node, options, state.originalTextMap),
        getApplyingState: () => state.isApplyingTranslations,
        setApplyingState: (val) => {
          state.isApplyingTranslations = val;
        },
        getCacheContext: () => state.cacheContext,
      });

      let resolveSecondWave!: () => void;
      const secondWaveGate = new Promise<void>((resolve) => {
        resolveSecondWave = resolve;
      });
      let streamStarted!: () => void;
      const streamStartedPromise = new Promise<void>((resolve) => {
        streamStarted = resolve;
      });

      const mockApi: ViewportTranslatorApi = {
        async translateBatch() {
          throw new Error('Should use translateBatchStream');
        },
        async translateBatchStream(items, options) {
          options?.onProfile?.('profile-stream', 'test-model');
          const first = items[0]!;
          const second = items[1]!;
          options?.onItem?.({
            id: first.id,
            translated_text: 'Item aliran pertama',
            model: 'test-model',
            translation_profile: 'profile-stream',
          });
          streamStarted();
          await secondWaveGate;
          options?.onItem?.({
            id: second.id,
            translated_text: 'Item aliran kedua',
            model: 'test-model',
            translation_profile: 'profile-stream',
          });
          return {
            model: 'test-model',
            translation_profile: 'profile-stream',
            results: [
              { id: first.id, translated_text: 'Item aliran pertama' },
              { id: second.id, translated_text: 'Item aliran kedua' },
            ],
          };
        },
      };

      const translator = createViewportTranslator({
        state,
        domScanner,
        textReplacer,
        api: mockApi,
      });

      const pendingTranslate = translator.translateViewportNow();
      await streamStartedPromise;

      expect(node1.nodeValue).toBe('Item aliran pertama');
      expect(node2.nodeValue).toBe('Second stream item');
      expect(state.cacheContext?.translationProfile).toBe('profile-stream');
      expect(
        textReplacer.getCachedTranslation('First stream item', state.cacheContext),
      ).toBe('Item aliran pertama');

      resolveSecondWave();
      const res = await pendingTranslate;
      expect(res.ok).toBe(true);
      expect(node2.nodeValue).toBe('Item aliran kedua');
    });
  });

  it('viewportTranslator aborts in-flight requests on page change, restore, background preemption, and >=80% scroll displacement', async () => {
    const textNodes: Text[] = [];

    await withDomEnvironment({ textNodes }, async ({ body }) => {
      const makeState = (): ContentTranslationState => ({
        originalTextMap: new Map(),
        translationCache: new Map(),
        priorityQueue: [],
        backgroundQueue: [],
        queuedNodeSet: new Set(),
        priorityNodeSet: new Set(),
        backgroundNodeSet: new Set(),
        autoTranslatePreference: true,
        autoTranslateEnabled: true,
        maxBatchSize: MAX_BATCH_SIZE,
        activeModel: 'test-model',
        translationProfile: 'p1',
        optionsFingerprint: '',
        cacheContext: { translationProfile: 'p1', model: 'test-model', optionsFingerprint: '' },
        priorityTimer: null,
        backgroundTimer: null,
        isProcessingQueue: false,
        isApplyingTranslations: false,
        activePageToken: 1,
      });

      // 1. handlePageChange and restoreOriginalText abort active signal
      {
        const container = createMockElement({ tagName: 'DIV', parentElement: body });
        const n1 = createTextNode('Page change sentence one', container);
        textNodes.push(n1);

        const state = makeState();
        const replacer = createTextReplacer({
          originalTextMap: state.originalTextMap,
          translationCache: state.translationCache,
          isTranslatableNode: (node, options = {}) =>
            domScanner.isTranslatableNode(node, options, state.originalTextMap),
          getApplyingState: () => state.isApplyingTranslations,
          setApplyingState: (val) => {
            state.isApplyingTranslations = val;
          },
          getCacheContext: () => state.cacheContext,
        });

        const capturedSignals: AbortSignal[] = [];
        const translator = createViewportTranslator({
          state,
          domScanner,
          textReplacer: replacer,
          api: {
            async translateBatch() {
              return { results: [] };
            },
            translateBatchStream(_items, options) {
              if (options?.signal) capturedSignals.push(options.signal);
              return new Promise((_resolve, reject) => {
                options?.signal?.addEventListener('abort', () => {
                  const err = new Error('Aborted');
                  err.name = 'AbortError';
                  reject(err);
                });
              });
            },
          },
        });

        const run1 = translator.translateViewportNow();
        await Promise.resolve();
        expect(capturedSignals).toHaveLength(1);
        expect(capturedSignals[0]?.aborted).toBe(false);

        translator.handlePageChange();
        expect(capturedSignals[0]?.aborted).toBe(true);
        await run1;
        translator.clearTimers();

        // restoreOriginalText abort
        const run2 = translator.translateViewportNow();
        await Promise.resolve();
        expect(capturedSignals).toHaveLength(2);
        expect(capturedSignals[1]?.aborted).toBe(false);

        translator.restoreOriginalText();
        expect(capturedSignals[1]?.aborted).toBe(true);
        await run2;
        translator.dispose();
      }

      // 2. Priority preempts active background batch and re-queues untranslated background nodes
      {
        textNodes.length = 0;
        const offscreenEl = createMockElement({
          tagName: 'P',
          parentElement: body,
          rect: { top: 2000, left: 0, bottom: 2020, right: 200, width: 200, height: 20 },
        });
        const bg1 = createTextNode('Background text alpha', offscreenEl);
        const bg2 = createTextNode('Background text beta', offscreenEl);
        textNodes.push(bg1, bg2);

        const state = makeState();
        const replacer = createTextReplacer({
          originalTextMap: state.originalTextMap,
          translationCache: state.translationCache,
          isTranslatableNode: (node, options = {}) =>
            domScanner.isTranslatableNode(node, options, state.originalTextMap),
          getApplyingState: () => state.isApplyingTranslations,
          setApplyingState: (val) => {
            state.isApplyingTranslations = val;
          },
          getCacheContext: () => state.cacheContext,
        });

        let bgStarted!: () => void;
        const bgStartedPromise = new Promise<void>((r) => {
          bgStarted = r;
        });
        const callLog: Array<{ texts: string[]; aborted: boolean }> = [];

        const translator = createViewportTranslator({
          state,
          domScanner,
          textReplacer: replacer,
          api: {
            async translateBatch() {
              return { results: [] };
            },
            translateBatchStream(items, options) {
              const entry = { texts: items.map((i) => i.text), aborted: false };
              callLog.push(entry);
              if (items[0]?.text === 'Background text alpha') {
                options?.onItem?.({ id: items[0].id, translated_text: 'Teks latar alfa' });
                bgStarted();
                return new Promise((_resolve, reject) => {
                  options?.signal?.addEventListener('abort', () => {
                    entry.aborted = true;
                    const err = new Error('Aborted');
                    err.name = 'AbortError';
                    reject(err);
                  });
                });
              }
              return Promise.resolve({
                model: 'test-model',
                translation_profile: 'p1',
                results: items.map((item) => ({
                  id: item.id,
                  translated_text: `ID:${item.text}`,
                })),
              });
            },
          },
        });

        vi.useFakeTimers();
        translator.scheduleBackgroundTranslate(0);
        vi.advanceTimersByTime(10);
        await bgStartedPromise;
        expect(bg1.nodeValue).toBe('Teks latar alfa');

        // New priority node appears in viewport -> preempts background batch
        const visibleEl = createMockElement({ tagName: 'P', parentElement: body });
        const prio1 = createTextNode('Priority viewport heading', visibleEl);
        textNodes.push(prio1);

        vi.useRealTimers();
        const res = await translator.translateViewportNow();
        expect(res.ok).toBe(true);
        await vi.waitFor(() => {
          expect(state.isProcessingQueue).toBe(false);
          expect(bg2.nodeValue).toBe('ID:Background text beta');
        });
        expect(callLog[0]?.aborted).toBe(true);
        expect(prio1.nodeValue).toBe('ID:Priority viewport heading');
        translator.dispose();
      }

      // 3. >= 80% off-screen displacement aborts active priority batch and demotes to background
      {
        textNodes.length = 0;
        const pEls = Array.from({ length: 5 }, () =>
          createMockElement({ tagName: 'P', parentElement: body }),
        );
        const pNodes = pEls.map((el, idx) =>
          createTextNode(`Viewport sentence number ${idx + 1}`, el),
        );
        textNodes.push(...pNodes);

        const state = makeState();
        const replacer = createTextReplacer({
          originalTextMap: state.originalTextMap,
          translationCache: state.translationCache,
          isTranslatableNode: (node, options = {}) =>
            domScanner.isTranslatableNode(node, options, state.originalTextMap),
          getApplyingState: () => state.isApplyingTranslations,
          setApplyingState: (val) => {
            state.isApplyingTranslations = val;
          },
          getCacheContext: () => state.cacheContext,
        });

        let firstPriorityStarted!: () => void;
        const firstStartedPromise = new Promise<void>((r) => {
          firstPriorityStarted = r;
        });
        let firstAborted = false;
        let streamCallCount = 0;

        const translator = createViewportTranslator({
          state,
          domScanner,
          textReplacer: replacer,
          api: {
            async translateBatch() {
              return { results: [] };
            },
            translateBatchStream(items, options) {
              streamCallCount += 1;
              if (streamCallCount === 1) {
                firstPriorityStarted();
                return new Promise((_resolve, reject) => {
                  options?.signal?.addEventListener('abort', () => {
                    firstAborted = true;
                    const err = new Error('Aborted');
                    err.name = 'AbortError';
                    reject(err);
                  });
                });
              }
              return Promise.resolve({
                model: 'test-model',
                translation_profile: 'p1',
                results: items.map((item) => ({
                  id: item.id,
                  translated_text: `ID:${item.text}`,
                })),
              });
            },
          },
        });

        const firstRun = translator.translateViewportNow();
        await firstStartedPromise;

        // Scroll past 4 of 5 (80%) elements and introduce a new visible element
        for (let i = 0; i < 4; i += 1) {
          pEls[i]!._rect = {
            top: -1000,
            left: 0,
            bottom: -980,
            right: 200,
            width: 200,
            height: 20,
          };
        }
        const newVisibleEl = createMockElement({ tagName: 'P', parentElement: body });
        const newPrio = createTextNode('Newly scrolled into view', newVisibleEl);
        textNodes.push(newPrio);

        await translator.translateViewportNow();
        await firstRun;
        await vi.waitFor(() => {
          expect(state.isProcessingQueue).toBe(false);
          expect(pNodes[0]?.nodeValue).toBe('ID:Viewport sentence number 1');
        });

        expect(firstAborted).toBe(true);
        expect(newPrio.nodeValue).toBe('ID:Newly scrolled into view');
        translator.dispose();
      }
    });
  });

  it('IntersectionObserver tracks visibility without getBoundingClientRect reflows and disconnects on dispose', async () => {
    const textNodes: Text[] = [];
    const g = globalThis as Record<string, unknown>;
    const prevIO = g.IntersectionObserver;

    let ioCallback:
      | ((entries: Array<{ target: Element; isIntersecting: boolean }>) => void)
      | null = null;
    const observed: Element[] = [];
    let disconnected = false;

    g.IntersectionObserver = class MockIntersectionObserver {
      constructor(
        cb: (entries: Array<{ target: Element; isIntersecting: boolean }>) => void,
      ) {
        ioCallback = cb;
      }
      observe(el: Element) {
        observed.push(el);
      }
      disconnect() {
        disconnected = true;
      }
    };

    try {
      await withDomEnvironment({ textNodes }, async ({ body }) => {
        const visibleCounters: MockCounters = { closest: 0, getBoundingClientRect: 0 };
        const visibleEl = createMockElement({
          tagName: 'P',
          parentElement: body,
          counters: visibleCounters,
        });
        const hiddenEl = createMockElement({
          tagName: 'P',
          parentElement: body,
          style: { display: 'none', visibility: 'visible', opacity: '1' },
        });
        const visibleNode = createTextNode('Visible IO paragraph text', visibleEl);
        const hiddenNode = createTextNode('Hidden display none text', hiddenEl);
        textNodes.push(visibleNode, hiddenNode);

        // domScanner skips getBoundingClientRect when visibleElements contains parent,
        // while still filtering out display: none elements
        const visibleSet = new Set<Element>([
          visibleEl as unknown as Element,
          hiddenEl as unknown as Element,
        ]);
        const collected = domScanner.collectTextNodes(
          { visibleOnly: true, visibleElements: visibleSet },
          new Map(),
        );
        expect(collected).toEqual([visibleNode]);
        expect(visibleCounters.getBoundingClientRect).toBe(0);

        // ViewportTranslator observes candidates and demotes elements marked non-intersecting
        const state: ContentTranslationState = {
          originalTextMap: new Map(),
          translationCache: new Map(),
          priorityQueue: [],
          backgroundQueue: [],
          queuedNodeSet: new Set(),
          priorityNodeSet: new Set(),
          backgroundNodeSet: new Set(),
          autoTranslatePreference: true,
          autoTranslateEnabled: true,
          maxBatchSize: MAX_BATCH_SIZE,
          activeModel: 'm1',
          translationProfile: 'p1',
          optionsFingerprint: '',
          cacheContext: { translationProfile: 'p1', model: 'm1', optionsFingerprint: '' },
          priorityTimer: null,
          backgroundTimer: null,
          isProcessingQueue: false,
          isApplyingTranslations: false,
          activePageToken: 1,
        };
        const replacer = createTextReplacer({
          originalTextMap: state.originalTextMap,
          translationCache: state.translationCache,
          isTranslatableNode: (node, options = {}) =>
            domScanner.isTranslatableNode(node, options, state.originalTextMap),
          getApplyingState: () => false,
          setApplyingState: () => {},
          getCacheContext: () => state.cacheContext,
        });

        const translator = createViewportTranslator({
          state,
          domScanner,
          textReplacer: replacer,
          api: {
            async translateBatch(items) {
              return {
                model: 'm1',
                translation_profile: 'p1',
                results: items.map((i) => ({ id: i.id, translated_text: `ID:${i.text}` })),
              };
            },
          },
        });

        vi.useFakeTimers();
        translator.scheduleViewportTranslate(0);
        vi.advanceTimersByTime(0);
        expect(observed).toContain(visibleEl as unknown as Element);

        // Mark visibleEl as out-of-viewport via IntersectionObserver before queue processes
        ioCallback?.([{ target: visibleEl as unknown as Element, isIntersecting: false }]);
        await vi.advanceTimersByTimeAsync(20);

        // Node was demoted from priorityQueue to backgroundQueue and translated there
        expect(visibleNode.nodeValue).toBe('ID:Visible IO paragraph text');

        translator.dispose();
        expect(disconnected).toBe(true);
      });
    } finally {
      if (prevIO === undefined) {
        delete g.IntersectionObserver;
      } else {
        g.IntersectionObserver = prevIO;
      }
    }
  });

  it('domScanner rejects oversized >4000-char text nodes and pageScanner detects pure Chinese text & short prompt leaks', async () => {
    const textNodes: Text[] = [];
    await withDomEnvironment({ textNodes }, ({ body }) => {
      const p = createMockElement({ tagName: 'P', parentElement: body });
      expect(domScanner.isGoodText('word '.repeat(850), p as unknown as Element)).toBe(false);
      expect(domScanner.isGoodText('word '.repeat(10), p as unknown as Element)).toBe(true);

      const chineseNode = createTextNode('这是一个中文翻译错误输出测试', p);
      textNodes.push(chineseNode);
      const originalTextMap = new Map<Text, string>([[chineseNode, 'This is an English sentence']]);

      expect(isCodeLike('这是一个中文翻译错误输出测试')).toBe(false);
      expect(hasPromptLeak('Output: ATURAN OUTPUT')).toBe(true);
      expect(hasPromptLeak('Output: short text')).toBe(false);

      const issues = scanPageForIssues(originalTextMap);
      expect(issues).toHaveLength(1);
      expect(issues[0]?.issueTypes).toContain('chinese');
      expect(issues[0]?.canFix).toBe(true);
    });
  });

  it('viewportTranslator avoids forced layout reflows during cached apply and enqueue', async () => {
    const textNodes: Text[] = [];
    const counters: MockCounters = { closest: 0, getBoundingClientRect: 0 };
    let styleCalls = 0;

    await withDomEnvironment(
      {
        textNodes,
        getComputedStyleSpy: () => {
          styleCalls += 1;
        },
      },
      async ({ body }) => {
        const container = createMockElement({
          tagName: 'P',
          parentElement: body,
          counters,
        });
        const cachedNode = createTextNode('Cached English sentence', container);
        const freshNode = createTextNode('Fresh English sentence', container);
        textNodes.push(cachedNode, freshNode);

        const state: ContentTranslationState = {
          originalTextMap: new Map(),
          translationCache: new Map(),
          priorityQueue: [],
          backgroundQueue: [],
          queuedNodeSet: new Set(),
          priorityNodeSet: new Set(),
          backgroundNodeSet: new Set(),
          autoTranslatePreference: true,
          autoTranslateEnabled: true,
          maxBatchSize: MAX_BATCH_SIZE,
          activeModel: 'm1',
          translationProfile: 'p1',
          optionsFingerprint: '',
          cacheContext: { translationProfile: 'p1', model: 'm1', optionsFingerprint: '' },
          priorityTimer: null,
          backgroundTimer: null,
          isProcessingQueue: false,
          isApplyingTranslations: false,
          activePageToken: 1,
        };

        const replacer = createTextReplacer({
          originalTextMap: state.originalTextMap,
          translationCache: state.translationCache,
          isTranslatableNode: (node, options = {}) =>
            domScanner.isTranslatableNode(node, options, state.originalTextMap),
          getApplyingState: () => state.isApplyingTranslations,
          setApplyingState: (val) => {
            state.isApplyingTranslations = val;
          },
          getCacheContext: () => state.cacheContext,
        });
        replacer.setCachedTranslation('Cached English sentence', 'Kalimat Inggris dari cache');

        const translator = createViewportTranslator({
          state,
          domScanner,
          textReplacer: replacer,
          api: {
            async translateBatch(items) {
              return {
                model: 'm1',
                translation_profile: 'p1',
                results: items.map((i) => ({ id: i.id, translated_text: `ID:${i.text}` })),
              };
            },
          },
        });

        await translator.translateViewportNow();
        expect(cachedNode.nodeValue).toBe('Kalimat Inggris dari cache');
        expect(freshNode.nodeValue).toBe('ID:Fresh English sentence');
        // 1 pass in collectTextNodes + 1 pass in dequeueBatch (0 extra layout reads in applyCachedTranslations/enqueueNodes)
        expect(counters.getBoundingClientRect).toBeLessThanOrEqual(2);
        expect(styleCalls).toBeLessThanOrEqual(2);
        translator.dispose();
        replacer.dispose?.();
      },
    );
  });
});
