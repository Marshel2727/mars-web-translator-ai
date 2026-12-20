import fs from 'node:fs';
import path from 'node:path';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { ActionPanel } from '~/components/popup/ActionPanel';
import { describeApiError, formatNativeHostPhase } from '~/components/popup/helpers';
import { VideoInfoCard } from '~/components/popup/VideoInfoCard';
import { updateTabBadge } from '~/lib/background/worker_logic';
import { MESSAGE_TYPES } from '~/utils/message_types';
import {
  getSubtitleType,
  isValidVttPayload,
  isValidYouTubePayload,
  resolveValidatedSubtitleFormat,
} from '~/lib/content/subtitle_matcher';
import {
  clearSubtitleCache,
  didLastTranslateAbort,
  dismissSubtitleToast,
  getSessionToken,
  initSubtitleTranslator,
  parseVTT,
  processTrackElement,
  restoreSubtitle,
  scanVideoInfo,
  showSubtitleStatus,
  translateSubtitleChunks,
} from '~/lib/content/subtitle_translator';
import {
  escapeHtml,
  formatTooltipHtml,
  isAiChatBlocked,
  isHostMatched,
  removeTooltip,
  showTranslationTooltip,
} from '~/lib/content/tooltip';
import { MarsExtensionApiError } from '~/utils/api';
import { detectMatchingPreset, parseDisabledHosts, PRESETS } from '~/utils/settings';

const EXTENSION_DIR = path.resolve(import.meta.dirname, '..');

async function withGlobals<T>(
  overrides: Record<string, unknown>,
  fn: () => Promise<T> | T,
): Promise<T> {
  const g = globalThis as Record<string, unknown>;
  const prevDescriptors: Record<string, PropertyDescriptor | undefined> = {};

  for (const key of Object.keys(overrides)) {
    prevDescriptors[key] = Object.getOwnPropertyDescriptor(g, key);
    if (overrides[key] === undefined) {
      delete g[key];
    } else {
      Object.defineProperty(g, key, {
        value: overrides[key],
        writable: true,
        enumerable: true,
        configurable: true,
      });
    }
  }

  try {
    return await fn();
  } finally {
    for (const [key, desc] of Object.entries(prevDescriptors)) {
      if (desc === undefined) {
        delete g[key];
      } else {
        Object.defineProperty(g, key, desc);
      }
    }
  }
}

describe('UI components and migrated helpers', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('public/icon PNG files and wxt.config.ts extension metadata are valid', () => {
    const expectedSizes = ['16', '32', '48', '128'] as const;
    const pngMagic = Buffer.from([0x89, 0x50, 0x4e, 0x47]);

    for (const size of expectedSizes) {
      const iconPath = path.join(EXTENSION_DIR, 'public', 'icon', `${size}.png`);
      expect(fs.existsSync(iconPath), `Icon file missing: public/icon/${size}.png`).toBe(true);
      const bytes = fs.readFileSync(iconPath);
      expect(bytes.length).toBeGreaterThan(8);
      expect(bytes.subarray(0, 4).equals(pngMagic)).toBe(true);
    }

    const wxtConfigText = fs.readFileSync(path.join(EXTENSION_DIR, 'wxt.config.ts'), 'utf8');
    expect(wxtConfigText).toContain('interceptor.js');
    expect(wxtConfigText).toContain('web_accessible_resources');
    expect(wxtConfigText).toContain("'nativeMessaging'");
  });

  it('formatNativeHostPhase and describeApiError handle native host phases and error codes', () => {
    expect(formatNativeHostPhase('starting_ollama', 'starting')).toBe('Menyalakan Ollama...');
    expect(formatNativeHostPhase('loading_model', 'starting')).toBe('Memuat model GPU...');
    expect(formatNativeHostPhase('starting_backend', 'starting')).toBe('Menjalankan server...');
    expect(formatNativeHostPhase('unloading_model', 'stopping')).toBe('Melepas VRAM...');
    expect(formatNativeHostPhase('stopping_backend', 'stopping')).toBe('Menghentikan server...');
    expect(formatNativeHostPhase('stopping_ollama', 'stopping')).toBe('Mematikan Ollama...');
    expect(formatNativeHostPhase(null, 'starting')).toBe('Menyalakan server...');
    expect(formatNativeHostPhase(null, 'stopping')).toBe('Menghentikan server...');
    expect(formatNativeHostPhase(null, 'running')).toBeNull();

    expect(
      describeApiError(
        new MarsExtensionApiError({
          code: 'NATIVE_HOST_NOT_INSTALLED',
          status: 0,
          message: 'raw',
        }),
      ),
    ).toBe('Native host belum terpasang. Jalankan native_host\\install_host.bat');

    expect(
      describeApiError(
        new MarsExtensionApiError({
          code: 'NATIVE_HOST_ERROR',
          status: 0,
          message: 'raw',
        }),
      ),
    ).toBe('Gagal menghubungi native host lokal');
  });

  it('detectMatchingPreset and parseDisabledHosts handle presets, custom values, and hosts', () => {
    expect(detectMatchingPreset({ ...PRESETS.subtitle })).toBe('subtitle');
    expect(detectMatchingPreset({ ...PRESETS.balanced })).toBe('balanced');
    expect(detectMatchingPreset({ ...PRESETS.quality })).toBe('quality');

    expect(
      detectMatchingPreset({
        ...PRESETS.balanced,
        numPredict: 768,
      }),
    ).toBeNull();
    expect(
      detectMatchingPreset({
        ...PRESETS.quality,
        temperature: 0.7,
      }),
    ).toBeNull();

    expect(
      parseDisabledHosts('https://Example.COM/docs\nlocalhost:8080, example.com\n.sub.test.org/path'),
    ).toEqual(['example.com', 'localhost', 'sub.test.org']);
  });

  it('updateTabBadge handles active, paused, idle, null tabId, and missing action API safely', async () => {
    const textCalls: Array<{ tabId?: number; text: string | null }> = [];
    const bgCalls: Array<{ tabId?: number; color: unknown }> = [];
    const textColorCalls: Array<{ tabId?: number; color: unknown }> = [];

    vi.spyOn(fakeBrowser.action, 'setBadgeText').mockImplementation(async (details) => {
      textCalls.push({ tabId: details.tabId, text: details.text ?? null });
    });
    vi.spyOn(fakeBrowser.action, 'setBadgeBackgroundColor').mockImplementation(async (details) => {
      bgCalls.push({ tabId: details.tabId, color: details.color });
    });
    vi.spyOn(fakeBrowser.action, 'setBadgeTextColor').mockImplementation(async (details) => {
      textColorCalls.push({ tabId: details.tabId, color: details.color });
    });

    updateTabBadge(42, 'active');
    updateTabBadge(42, 'paused');
    updateTabBadge(42, 'idle');

    updateTabBadge(null, 'active');
    updateTabBadge(undefined, 'paused');

    expect(textCalls).toEqual([
      { tabId: 42, text: 'ON' },
      { tabId: 42, text: 'OFF' },
      { tabId: 42, text: '' },
    ]);
    expect(bgCalls[0]?.tabId).toBe(42);
    expect(String(bgCalls[0]?.color).toLowerCase()).toBe('#10b981');
    expect(bgCalls[1]?.tabId).toBe(42);
    expect(String(bgCalls[1]?.color).toLowerCase()).toBe('#64748b');
    expect(textColorCalls).toHaveLength(2);

    await withGlobals({ chrome: {}, browser: {} }, () => {
      expect(() => updateTabBadge(1, 'active')).not.toThrow();
    });
  });

  it('formatTooltipHtml escapes XSS payloads and formats bold, inline code, and numbered headings', () => {
    expect(escapeHtml(`<script>alert("xss")</script> & 'test'`)).toBe(
      '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt; &amp; &#39;test&#39;',
    );

    const payload = [
      '1. Maksud utama',
      'Penjelasan **penting** tentang `fetchData()` & <script>alert(1)</script> dengan `**not-bold**`.',
      '2. Istilah penting: **Token** dan `authHeader`',
    ].join('\n');

    const html = formatTooltipHtml(payload);
    expect(html.includes('<script>')).toBe(false);
    expect(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;')).toBe(true);
    expect(html.includes('<strong>penting</strong>')).toBe(true);
    expect(html.includes('<code>fetchData()</code>')).toBe(true);
    expect(html.includes('<code>**not-bold**</code>')).toBe(true);
    expect(html.includes('<strong>**not-bold**</strong>')).toBe(false);
    expect(html.includes('1. Maksud utama')).toBe(true);
    expect(html.includes('<strong>Token</strong>')).toBe(true);
    expect(html.includes('<code>authHeader</code>')).toBe(true);
  });

  it('tooltip host blocking helpers match exact hosts, subdomains, and blocked paths', () => {
    expect(isHostMatched('sub.example.com', ['example.com'])).toBe(true);
    expect(isHostMatched('notexample.com', ['example.com'])).toBe(false);
    expect(isAiChatBlocked('chatgpt.com', '/')).toBe(true);
    expect(isAiChatBlocked('huggingface.co', '/chat/settings')).toBe(true);
    expect(isAiChatBlocked('huggingface.co', '/models')).toBe(false);
  });

  it('showTranslationTooltip uses Shadow DOM, supports Copy/Close/Escape, and pause-on-hover', async () => {
    interface TimerRecord {
      id: number;
      fn: () => void;
      delay: number;
    }
    const timers: TimerRecord[] = [];
    const clearedTimers: number[] = [];
    const documentListeners = new Map<string, (event: unknown) => void>();
    let clipboardWritten: string | null = null;

    interface MockCopyButton {
      classList: {
        add: (c: string) => void;
        remove: (c: string) => void;
        contains: (c: string) => boolean;
      };
      innerHTML: string;
      addEventListener: (type: string, fn: () => unknown) => void;
      click: () => unknown;
    }

    interface MockCloseButton {
      addEventListener: (type: string, fn: () => unknown) => void;
      click: () => unknown;
    }

    interface MockCard {
      addEventListener: (type: string, fn: () => unknown) => void;
      dispatch: (type: string) => unknown;
    }

    interface MockShadowRoot {
      innerHTML: string;
      querySelector: (sel: string) => MockCard | null;
      getElementById: (id: string) => MockCopyButton | MockCloseButton | null;
    }

    const parseShadow = (html: string) => {
      const listeners = new Map<string, () => unknown>();
      const classes = new Set<string>();
      const copyBtn: MockCopyButton = {
        classList: {
          add(c: string) {
            classes.add(c);
          },
          remove(c: string) {
            classes.delete(c);
          },
          contains(c: string) {
            return classes.has(c);
          },
        },
        innerHTML: html.includes('Salin') ? 'Salin' : '',
        addEventListener(type: string, fn: () => unknown) {
          listeners.set(`copy:${type}`, fn);
        },
        click() {
          return listeners.get('copy:click')?.();
        },
      };
      const closeBtn: MockCloseButton = {
        addEventListener(type: string, fn: () => unknown) {
          listeners.set(`close:${type}`, fn);
        },
        click() {
          return listeners.get('close:click')?.();
        },
      };
      const card: MockCard = {
        addEventListener(type: string, fn: () => unknown) {
          listeners.set(`card:${type}`, fn);
        },
        dispatch(type: string) {
          return listeners.get(`card:${type}`)?.();
        },
      };
      return {
        _html: html,
        querySelector(sel: string) {
          if (sel === '.mars-card') return card;
          return null;
        },
        getElementById(id: string) {
          if (id === 'mars-tooltip-copy') return copyBtn;
          if (id === 'mars-tooltip-close') return closeBtn;
          return null;
        },
      };
    };

    interface MockHost {
      tagName: string;
      id: string;
      attributes: Record<string, string>;
      style: { cssText: string };
      shadowRoot: MockShadowRoot | null;
      removed: boolean;
      setAttribute: (k: string, v: string) => void;
      getAttribute: (k: string) => string | undefined;
      attachShadow: (opts: { mode: string }) => MockShadowRoot;
      remove: () => void;
    }

    const bodyChildren: MockHost[] = [];
    const createEl = (tag: string): MockHost => {
      const el: MockHost = {
        tagName: tag.toUpperCase(),
        id: '',
        attributes: {},
        style: { cssText: '' },
        shadowRoot: null,
        removed: false,
        setAttribute(k: string, v: string) {
          this.attributes[k] = v;
        },
        getAttribute(k: string) {
          return this.attributes[k];
        },
        attachShadow(opts: { mode: string }) {
          expect(opts.mode).toBe('open');
          let shadowObj: ReturnType<typeof parseShadow> | null = null;
          const proxy: MockShadowRoot = {
            set innerHTML(val: string) {
              shadowObj = parseShadow(val);
            },
            get innerHTML() {
              return shadowObj?._html || '';
            },
            querySelector(sel: string) {
              return shadowObj?.querySelector(sel) ?? null;
            },
            getElementById(id: string) {
              return shadowObj?.getElementById(id) ?? null;
            },
          };
          el.shadowRoot = proxy;
          return proxy;
        },
        remove() {
          this.removed = true;
        },
      };
      return el;
    };

    const body = {
      appendChild(child: MockHost) {
        bodyChildren.push(child);
        return child;
      },
    };

    await withGlobals(
      {
        document: {
          body,
          documentElement: body,
          createElement: createEl,
          addEventListener(type: string, fn: (event: unknown) => void) {
            documentListeners.set(type, fn);
          },
          removeEventListener(type: string, fn: (event: unknown) => void) {
            if (documentListeners.get(type) === fn) {
              documentListeners.delete(type);
            }
          },
        },
        navigator: {
          clipboard: {
            async writeText(value: string) {
              clipboardWritten = value;
            },
          },
        },
        setTimeout(fn: () => void, delay: number) {
          const id = timers.length + 1;
          timers.push({ id, fn, delay });
          return id;
        },
        clearTimeout(id: number) {
          clearedTimers.push(id);
        },
      },
      async () => {
        try {
          showTranslationTooltip('1. Maksud utama\n**Halo** `world`', 'explain');

          expect(bodyChildren).toHaveLength(1);
          const host = bodyChildren[0]!;
          expect(host.id).toBe('mars-translator-tooltip');
          expect(host.getAttribute('data-mars-ui')).toBe('true');
          expect(host.shadowRoot).toBeTruthy();
          expect(host.shadowRoot?.innerHTML.includes('<strong>Halo</strong>')).toBe(true);
          expect(host.shadowRoot?.innerHTML.includes('<code>world</code>')).toBe(true);

          const initialTimer = timers.find((t) => t.delay === 30000);
          expect(initialTimer).toBeTruthy();

          const card = host.shadowRoot?.querySelector('.mars-card')!;
          card.dispatch('mouseenter');
          expect(clearedTimers.includes(initialTimer!.id)).toBe(true);
          card.dispatch('mouseleave');
          expect(timers.some((t) => t.delay === 8000)).toBe(true);

          const copyBtn = host.shadowRoot?.getElementById('mars-tooltip-copy') as MockCopyButton;
          copyBtn.click();
          await Promise.resolve();
          await Promise.resolve();
          expect(clipboardWritten).toBe('1. Maksud utama\n**Halo** `world`');
          expect(copyBtn.innerHTML.includes('Tersalin ✓')).toBe(true);
          expect(copyBtn.classList.contains('is-copied')).toBe(true);

          const keydownFn = documentListeners.get('keydown');
          expect(typeof keydownFn).toBe('function');
          keydownFn?.({ key: 'Escape' });
          expect(host.removed).toBe(true);
          expect(documentListeners.has('keydown')).toBe(false);
        } finally {
          removeTooltip();
        }
      },
    );
  });

  it('showSubtitleStatus renders Shadow DOM toast with SVG icons and animated progress bar', async () => {
    const docRootChildren: Array<{
      attributes: Record<string, string>;
      shadowRoot: unknown;
    }> = [];
    let progressTrackDisplay = '';
    let progressBarWidth = '';
    let iconHtml = '';
    let labelText = '';

    await withGlobals(
      {
        document: {
          documentElement: {
            appendChild(node: { attributes: Record<string, string>; shadowRoot: unknown }) {
              docRootChildren.push(node);
              return node;
            },
          },
          createElement(tag: string) {
            return {
              tagName: tag.toUpperCase(),
              id: '',
              attributes: {} as Record<string, string>,
              style: { cssText: '' },
              shadowRoot: null as unknown,
              setAttribute(k: string, v: string) {
                this.attributes[k] = v;
              },
              getAttribute(k: string) {
                return this.attributes[k];
              },
              attachShadow(opts: { mode: string }) {
                expect(opts.mode).toBe('open');
                const pill = {
                  classList: {
                    _c: new Set<string>(),
                    add(c: string) {
                      this._c.add(c);
                    },
                    remove(c: string) {
                      this._c.delete(c);
                    },
                  },
                  addEventListener() {},
                };
                const iconEl = {
                  set innerHTML(v: string) {
                    iconHtml = v;
                  },
                  get innerHTML() {
                    return iconHtml;
                  },
                };
                const labelEl = {
                  set textContent(v: string) {
                    labelText = v;
                  },
                  get textContent() {
                    return labelText;
                  },
                };
                const trackEl = {
                  style: {
                    set display(v: string) {
                      progressTrackDisplay = v;
                    },
                    get display() {
                      return progressTrackDisplay;
                    },
                  },
                };
                const barEl = {
                  style: {
                    set width(v: string) {
                      progressBarWidth = v;
                    },
                    get width() {
                      return progressBarWidth;
                    },
                  },
                };
                let rawHtml = '';
                const shadow = {
                  set innerHTML(v: string) {
                    rawHtml = v;
                  },
                  get innerHTML() {
                    return rawHtml;
                  },
                  querySelector(sel: string) {
                    return sel === '.mars-toast' ? pill : null;
                  },
                  getElementById(id: string) {
                    if (id === 'mars-toast-icon') return iconEl;
                    if (id === 'mars-toast-label') return labelEl;
                    if (id === 'mars-toast-progress-track') return trackEl;
                    if (id === 'mars-toast-progress-bar') return barEl;
                    return null;
                  },
                };
                this.shadowRoot = shadow;
                return shadow;
              },
              remove() {},
            };
          },
        },
      },
      () => {
        try {
          showSubtitleStatus('Menerjemahkan Subtitle...', 45);
          const toastHost = docRootChildren.find(
            (n) => n.attributes?.['data-mars-ui'] === 'true',
          );
          expect(toastHost).toBeTruthy();
          expect(toastHost?.shadowRoot).toBeTruthy();
          expect(iconHtml.includes('<svg') && iconHtml.includes('mars-spin')).toBe(true);
          expect(labelText).toBe('Menerjemahkan Subtitle... (45%)');
          expect(progressTrackDisplay).toBe('block');
          expect(progressBarWidth).toBe('45%');

          showSubtitleStatus('Subtitle Diterjemahkan', 100, true, false);
          expect(iconHtml.includes('<svg') && iconHtml.includes('mars-success')).toBe(true);
          expect(progressBarWidth).toBe('100%');

          showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);
          expect(iconHtml.includes('<svg') && iconHtml.includes('mars-error')).toBe(true);
          expect(progressTrackDisplay).toBe('none');
        } finally {
          dismissSubtitleToast(true);
        }
      },
    );
  });

  it('subtitle_matcher filters out non-subtitle URLs and validates payloads', () => {
    expect(getSubtitleType('https://api.example.com/v1/profile.json')).toBeNull();
    expect(getSubtitleType('https://www.youtube.com/youtubei/v1/account?prettyPrint=false')).toBeNull();
    expect(getSubtitleType('https://www.youtube.com/api/access/status')).toBeNull();
    expect(getSubtitleType('https://www.youtube.com/success')).toBeNull();

    expect(getSubtitleType('https://www.youtube.com/api/timedtext?v=abc&lang=en')).toBe('youtube');
    expect(getSubtitleType('https://www.youtube.com/caption?id=1')).toBe('youtube');
    expect(getSubtitleType('https://cdn.example.com/subs/en.vtt?token=1')).toBe('vtt');
    expect(getSubtitleType('https://cdn.example.com/subs/en.srt')).toBe('vtt');
    expect(getSubtitleType('https://cdn.example.com/subtitle/123')).toBe('vtt');
    expect(getSubtitleType('https://cdn.example.com/caption_data?clip=1')).toBe('vtt');

    expect(isValidVttPayload('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello')).toBe(true);
    expect(isValidVttPayload('1\n00:00:01,000 --> 00:00:03,000\nHello')).toBe(true);
    expect(isValidVttPayload('<html><body>Not a subtitle</body></html>')).toBe(false);

    expect(isValidYouTubePayload('{"events":[{"segs":[{"utf8":"Hello"}]}]}')).toBe(true);
    expect(isValidYouTubePayload('{"status":"ok"}')).toBe(false);

    expect(resolveValidatedSubtitleFormat('youtube', '{"events":[]}')).toBe('youtube');
    expect(resolveValidatedSubtitleFormat('youtube', '{"ok":true}')).toBeNull();
    expect(resolveValidatedSubtitleFormat('vtt', '{"events":[]}')).toBe('youtube');
    expect(resolveValidatedSubtitleFormat('vtt', '{"ok":true}')).toBeNull();
    expect(resolveValidatedSubtitleFormat('vtt', 'WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHi')).toBe('vtt');
  });

  it('subtitle_translator authenticates window.postMessage bridge with per-session token', async () => {
    const windowListeners = new Map<string, (event: MessageEvent) => unknown>();
    const postedMessages: unknown[] = [];
    const translateBatchMock = vi.fn().mockResolvedValue({
      results: [{ id: 'vtt_0', translated_text: 'Halo dunia' }],
    });

    const mockWindow = {
      addEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        windowListeners.set(type, fn);
      },
      removeEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        if (windowListeners.get(type) === fn) {
          windowListeners.delete(type);
        }
      },
      postMessage(data: unknown) {
        postedMessages.push(data);
      },
    };

    const g = globalThis as Record<string, unknown>;
    const prevWindow = g.window;
    const prevLocation = g.location;

    let cleanup: (() => void) | null = null;
    try {
      Object.defineProperty(g, 'window', {
        value: mockWindow,
        writable: true,
        configurable: true,
      });
      Object.defineProperty(g, 'location', {
        value: { hostname: 'example.com' },
        writable: true,
        configurable: true,
      });

      const token = getSessionToken();
      expect(token.length).toBeGreaterThanOrEqual(16);

      cleanup = initSubtitleTranslator({
        apiClient: { translateBatch: translateBatchMock },
      });
      await fakeBrowser.runtime.onMessage.trigger(
        { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
        {},
        vi.fn(),
      );
      postedMessages.length = 0;

      const listener = windowListeners.get('message');
      expect(typeof listener).toBe('function');

      // Unauthenticated message (missing token) must be ignored
      await listener?.({
        source: mockWindow,
        data: {
          type: 'MARS_TRANSLATE_SUBTITLE',
          url: 'https://cdn.example.com/test.vtt',
          content: 'WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello world',
          subtitleType: 'vtt',
        },
      } as unknown as MessageEvent);

      // Wrong token must also be ignored
      await listener?.({
        source: mockWindow,
        data: {
          type: 'MARS_TRANSLATE_SUBTITLE',
          url: 'https://cdn.example.com/test.vtt',
          content: 'WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello world',
          subtitleType: 'vtt',
          token: 'forged-token',
        },
      } as unknown as MessageEvent);

      expect(translateBatchMock).not.toHaveBeenCalled();
      expect(postedMessages).toHaveLength(0);

      // Authenticated message with valid sessionToken must proceed and reply with token
      await listener?.({
        source: mockWindow,
        data: {
          type: 'MARS_TRANSLATE_SUBTITLE',
          url: 'https://cdn.example.com/test.vtt',
          content: 'WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello world',
          subtitleType: 'vtt',
          token,
        },
      } as unknown as MessageEvent);

      expect(translateBatchMock).toHaveBeenCalledTimes(1);
      expect(postedMessages).toContainEqual(
        expect.objectContaining({
          type: 'MARS_SUBTITLE_TRANSLATED',
          originalUrl: 'https://cdn.example.com/test.vtt',
          token,
        }),
      );

      clearSubtitleCache();
      expect(postedMessages).toContainEqual({
        type: 'MARS_CLEAR_SUBTITLE_CACHE',
        token,
      });
    } finally {
      cleanup?.();
      dismissSubtitleToast(true);
      if (prevWindow === undefined) delete g.window;
      else Object.defineProperty(g, 'window', { value: prevWindow, writable: true, configurable: true });
      if (prevLocation === undefined) delete g.location;
      else Object.defineProperty(g, 'location', { value: prevLocation, writable: true, configurable: true });
    }
  });

  it('showSubtitleStatus avoids replacing spinner iconEl.innerHTML on progress updates and updates on state change', async () => {
    let iconHtml = '';
    let iconSetCount = 0;
    let labelText = '';
    let progressBarWidth = '';
    let progressTrackDisplay = '';

    const createToastDocument = () => ({
      documentElement: {
        appendChild(node: unknown) {
          return node;
        },
      },
      createElement() {
        return {
          id: '',
          attributes: {} as Record<string, string>,
          style: { cssText: '' },
          shadowRoot: null as unknown,
          setAttribute(k: string, v: string) {
            this.attributes[k] = v;
          },
          getAttribute(k: string) {
            return this.attributes[k];
          },
          attachShadow() {
            const pill = {
              classList: {
                _c: new Set<string>(),
                add(c: string) {
                  this._c.add(c);
                },
                remove(c: string) {
                  this._c.delete(c);
                },
              },
              addEventListener() {},
            };
            const iconEl = {
              set innerHTML(v: string) {
                iconHtml = v;
                iconSetCount += 1;
              },
              get innerHTML() {
                return iconHtml;
              },
            };
            const labelEl = {
              set textContent(v: string) {
                labelText = v;
              },
              get textContent() {
                return labelText;
              },
            };
            const trackEl = {
              style: {
                set display(v: string) {
                  progressTrackDisplay = v;
                },
                get display() {
                  return progressTrackDisplay;
                },
              },
            };
            const barEl = {
              style: {
                set width(v: string) {
                  progressBarWidth = v;
                },
                get width() {
                  return progressBarWidth;
                },
              },
            };
            const shadow = {
              innerHTML: '',
              querySelector: (sel: string) => (sel === '.mars-toast' ? pill : null),
              getElementById: (id: string) => {
                if (id === 'mars-toast-icon') return iconEl;
                if (id === 'mars-toast-label') return labelEl;
                if (id === 'mars-toast-progress-track') return trackEl;
                if (id === 'mars-toast-progress-bar') return barEl;
                return null;
              },
            };
            this.shadowRoot = shadow;
            return shadow;
          },
          remove() {},
        };
      },
    });

    await withGlobals({ document: createToastDocument() }, () => {
      try {
        showSubtitleStatus('Menerjemahkan Subtitle...', 0);
        expect(iconSetCount).toBe(1);
        expect(iconHtml).toContain('mars-spin');

        showSubtitleStatus('Menerjemahkan Subtitle...', 35);
        showSubtitleStatus('Menerjemahkan Subtitle...', 70);
        expect(iconSetCount).toBe(1);
        expect(labelText).toBe('Menerjemahkan Subtitle... (70%)');
        expect(progressBarWidth).toBe('70%');

        showSubtitleStatus('Subtitle Diterjemahkan', 100, true, false);
        expect(iconSetCount).toBe(2);
        expect(iconHtml).toContain('mars-success');

        showSubtitleStatus('Server Backend Mati / Offline', null, false, true);
        expect(iconSetCount).toBe(3);
        expect(iconHtml).toContain('mars-error');

        dismissSubtitleToast(true);
        showSubtitleStatus('Menerjemahkan Subtitle...', 10);
        expect(iconSetCount).toBe(4);
        expect(iconHtml).toContain('mars-spin');
      } finally {
        dismissSubtitleToast(true);
      }
    });
  });

  it('translateSubtitleChunks offline abort marks aborted and skips success toast in messageListener', async () => {
    let iconHtml = '';
    let labelText = '';
    const windowListeners = new Map<string, (event: MessageEvent) => unknown>();
    const postedMessages: unknown[] = [];

    const mockWindow = {
      addEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        windowListeners.set(type, fn);
      },
      removeEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        if (windowListeners.get(type) === fn) {
          windowListeners.delete(type);
        }
      },
      postMessage(data: unknown) {
        postedMessages.push(data);
      },
    };

    const mockDocument = {
      getElementById: () => null,
      querySelectorAll: () => [],
      documentElement: {
        appendChild(node: unknown) {
          return node;
        },
      },
      createElement() {
        return {
          id: '',
          style: { cssText: '' },
          setAttribute() {},
          attachShadow() {
            const pill = {
              classList: { add() {}, remove() {} },
              addEventListener() {},
            };
            return {
              innerHTML: '',
              querySelector: (sel: string) => (sel === '.mars-toast' ? pill : null),
              getElementById: (id: string) => {
                if (id === 'mars-toast-icon') {
                  return {
                    set innerHTML(v: string) {
                      iconHtml = v;
                    },
                    get innerHTML() {
                      return iconHtml;
                    },
                  };
                }
                if (id === 'mars-toast-label') {
                  return {
                    set textContent(v: string) {
                      labelText = v;
                    },
                    get textContent() {
                      return labelText;
                    },
                  };
                }
                if (id === 'mars-toast-progress-track' || id === 'mars-toast-progress-bar') {
                  return { style: { display: '', width: '' } };
                }
                return null;
              },
            };
          },
          remove() {},
        };
      },
    };

    const items = Array.from({ length: 25 }, (_, idx) => ({
      id: `vtt_${idx}`,
      text: `Line ${idx}`,
    }));
    const vttPayload = [
      'WEBVTT',
      '',
      ...items.flatMap((item, idx) => [
        `00:00:${String(idx).padStart(2, '0')}.000 --> 00:00:${String(idx + 1).padStart(2, '0')}.000`,
        item.text,
        '',
      ]),
    ].join('\n');

    const failingApi = {
      translateBatch: vi.fn().mockRejectedValue(new Error('Network error')),
    };

    let cleanup: (() => void) | null = null;
    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: { hostname: 'example.com' },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        try {
          const resultMap = await translateSubtitleChunks(items, 'https://cdn.example.com/sub.vtt', {
            apiClient: failingApi,
          });
          expect(didLastTranslateAbort()).toBe(true);
          expect(failingApi.translateBatch).toHaveBeenCalledTimes(2);
          expect(resultMap.vtt_0).toBe('Line 0');
          expect(resultMap.vtt_24).toBe('Line 24');
          expect(iconHtml).toContain('mars-error');
          expect(labelText).toBe('Server Backend Mati / Offline');

          dismissSubtitleToast(true);
          iconHtml = '';
          labelText = '';

          cleanup = initSubtitleTranslator({ apiClient: failingApi });
          await fakeBrowser.runtime.onMessage.trigger(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          const listener = windowListeners.get('message');
          const token = getSessionToken();

          await listener?.({
            source: mockWindow,
            data: {
              type: 'MARS_TRANSLATE_SUBTITLE',
              url: 'https://cdn.example.com/offline.vtt',
              content: vttPayload,
              subtitleType: 'vtt',
              token,
            },
          } as unknown as MessageEvent);

          expect(didLastTranslateAbort()).toBe(true);
          expect(iconHtml).toContain('mars-error');
          expect(iconHtml).not.toContain('mars-success');
          expect(labelText).toBe('Server Backend Mati / Offline');

          const okApi = {
            translateBatch: vi.fn().mockResolvedValue({
              results: [{ id: 'vtt_0', translated_text: 'Baris 0' }],
            }),
          };
          const okMap = await translateSubtitleChunks(
            [{ id: 'vtt_0', text: 'Line 0' }],
            'https://cdn.example.com/ok.vtt',
            { apiClient: okApi },
          );
          expect(didLastTranslateAbort()).toBe(false);
          expect(okMap.vtt_0).toBe('Baris 0');
        } finally {
          cleanup?.();
          dismissSubtitleToast(true);
        }
      },
    );
  });

  it('restoreSubtitle marks tracks as restored so processTrackElement skips immediate re-translation', async () => {
    const attrs = new Map<string, string>([
      ['src', 'blob:translated'],
      ['data-mars-translated', 'true'],
      ['data-mars-original-src', 'https://cdn.example.com/en.vtt'],
      ['data-mars-blob-url', 'blob:translated'],
    ]);
    const attrOrder: string[] = [];
    const revokedUrls: string[] = [];

    const mockTrack = {
      kind: 'subtitles',
      setAttribute(name: string, value: string) {
        attrOrder.push(`${name}=${value}`);
        attrs.set(name, value);
      },
      getAttribute(name: string) {
        return attrs.get(name) ?? null;
      },
      hasAttribute(name: string) {
        return attrs.has(name);
      },
      removeAttribute(name: string) {
        attrs.delete(name);
      },
      closest() {
        return null;
      },
    } as unknown as HTMLTrackElement;

    const fetchMock = vi.fn();

    await withGlobals(
      {
        window: { postMessage: vi.fn() },
        document: {
          querySelectorAll: (sel: string) =>
            sel === 'track[data-mars-translated]' ? [mockTrack] : [],
        },
        fetch: fetchMock,
        URL: {
          ...URL,
          revokeObjectURL: (url: string) => revokedUrls.push(url),
        },
      },
      async () => {
        await restoreSubtitle();

        expect(attrs.get('src')).toBe('https://cdn.example.com/en.vtt');
        expect(attrs.get('data-mars-translated')).toBe('restored');
        expect(revokedUrls).toEqual(['blob:translated']);

        const restoredIdx = attrOrder.indexOf('data-mars-translated=restored');
        const srcIdx = attrOrder.indexOf('src=https://cdn.example.com/en.vtt');
        expect(restoredIdx).toBeGreaterThanOrEqual(0);
        expect(srcIdx).toBeGreaterThan(restoredIdx);

        await processTrackElement(mockTrack);
        expect(fetchMock).not.toHaveBeenCalled();
      },
    );
  });

  it('formatTooltipHtml does not split inline markdown tags on heading colons and isAiChatBlocked checks case & path boundary', () => {
    const boldColonHtml = formatTooltipHtml('1. **Key: Value**');
    expect(boldColonHtml).toContain('<strong>Key: Value</strong>');
    expect(boldColonHtml).not.toContain('<strong>Key:</span>');

    const codeUrlHtml = formatTooltipHtml('1. `http://example.com` adalah contoh URL');
    expect(codeUrlHtml).toContain('<code>http://example.com</code>');
    expect(codeUrlHtml).not.toContain('<code>http:</span>');

    expect(isAiChatBlocked('HUGGINGFACE.CO', '/chat')).toBe(true);
    expect(isAiChatBlocked('HUGGINGFACE.CO', '/chat/conversation')).toBe(true);
    expect(isAiChatBlocked('huggingface.co', '/chatbot')).toBe(false);
  });

  it('parseVTT normalizes CRLF and subtitle bridge handles cue translation and interceptor ready metadata', async () => {
    const crlfVtt = 'WEBVTT\r\n\r\n00:00:01.000 --> 00:00:03.000\r\nHello CRLF\r\nSecond line\r\n';
    const parsed = parseVTT(crlfVtt);
    expect(parsed.items).toEqual([
      { id: 'vtt_0', text: 'Hello CRLF\nSecond line', startMs: 1000, endMs: 3000 },
    ]);

    const windowListeners = new Map<string, (event: MessageEvent) => unknown>();
    const postedMessages: Array<Record<string, unknown>> = [];
    const translateBatchMock = vi.fn().mockResolvedValue({
      results: [{ id: 'cue_0', translated_text: 'Halo cue' }],
    });

    const mockWindow: Record<string, unknown> = {
      addEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        windowListeners.set(type, fn);
      },
      removeEventListener(type: string, fn: (event: MessageEvent) => unknown) {
        if (windowListeners.get(type) === fn) windowListeners.delete(type);
      },
      postMessage(data: Record<string, unknown>) {
        postedMessages.push(data);
      },
    };

    let cleanup: (() => void) | null = null;
    await withGlobals(
      {
        window: mockWindow,
        location: { hostname: 'www.youtube.com', href: 'https://www.youtube.com/watch?v=1' },
        document: {
          getElementById: () => null,
          querySelectorAll: () => [],
          documentElement: { appendChild: (n: unknown) => n },
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        try {
          cleanup = initSubtitleTranslator({
            apiClient: { translateBatch: translateBatchMock },
          });
          await fakeBrowser.runtime.onMessage.trigger(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          const listener = windowListeners.get('message');
          const token = getSessionToken();

          await listener?.({
            source: mockWindow,
            data: { type: 'MARS_INTERCEPTOR_READY', platform: 'youtube', token },
          } as unknown as MessageEvent);

          await listener?.({
            source: mockWindow,
            data: {
              type: 'MARS_TRANSLATE_SUBTITLE',
              url: 'addCue:Hello cue',
              content: 'Hello cue',
              subtitleType: 'cue',
              loadMethod: 'cue',
              token,
            },
          } as unknown as MessageEvent);

          expect(translateBatchMock).toHaveBeenCalledWith(
            [{ id: 'cue_0', text: 'Hello cue' }],
            'subtitle',
            expect.any(AbortSignal),
          );
          expect(postedMessages).toContainEqual(
            expect.objectContaining({
              type: 'MARS_SUBTITLE_TRANSLATED',
              originalUrl: 'addCue:Hello cue',
              translatedContent: 'Halo cue',
              aborted: false,
              token,
            }),
          );

          const info = scanVideoInfo();
          expect(info.interceptorPresent).toBe(true);
          expect(info.subtitleDetected).toBe(true);
          expect(info.subtitleLoadMethod).toBe('cue');
          expect(info.subtitleStatus).toBe('done');
        } finally {
          cleanup?.();
          dismissSubtitleToast(true);
        }
      },
    );
  });

  it('ActionPanel and VideoInfoCard render per-tab subtitle opt-in button and Mode Subtitle row', () => {
    const noop = () => {};

    const hiddenToggleHtml = renderToStaticMarkup(
      React.createElement(ActionPanel, {
        busyAction: null,
        activeTabHost: 'docs.example.com',
        isSitePaused: false,
        showSubtitleToggle: false,
        subtitleEnabled: false,
        showRestoreSubtitle: false,
        onTranslateVisible: noop,
        onRestoreOriginal: noop,
        onCheckSubtitle: noop,
        onToggleSubtitleTab: noop,
        onToggleSite: noop,
        onRestoreSubtitle: noop,
      }),
    );
    expect(hiddenToggleHtml).not.toContain('toggleSubtitleTabBtn');

    const offToggleHtml = renderToStaticMarkup(
      React.createElement(ActionPanel, {
        busyAction: null,
        activeTabHost: 'www.youtube.com',
        isSitePaused: false,
        showSubtitleToggle: true,
        subtitleEnabled: false,
        showRestoreSubtitle: false,
        onTranslateVisible: noop,
        onRestoreOriginal: noop,
        onCheckSubtitle: noop,
        onToggleSubtitleTab: noop,
        onToggleSite: noop,
        onRestoreSubtitle: noop,
      }),
    );
    expect(offToggleHtml).toContain('toggleSubtitleTabBtn');
    expect(offToggleHtml).toContain('Aktifkan Subtitle Tab Ini');

    const onToggleHtml = renderToStaticMarkup(
      React.createElement(ActionPanel, {
        busyAction: null,
        activeTabHost: 'www.youtube.com',
        isSitePaused: false,
        showSubtitleToggle: true,
        subtitleEnabled: true,
        showRestoreSubtitle: true,
        onTranslateVisible: noop,
        onRestoreOriginal: noop,
        onCheckSubtitle: noop,
        onToggleSubtitleTab: noop,
        onToggleSite: noop,
        onRestoreSubtitle: noop,
      }),
    );
    expect(onToggleHtml).toContain('Matikan Subtitle Tab Ini');

    const cardOffHtml = renderToStaticMarkup(
      React.createElement(VideoInfoCard, {
        info: {
          platform: 'youtube',
          videoCount: 1,
          detected: true,
          subtitleEnabled: false,
          subtitleFormat: 'youtube',
          subtitleLoadMethod: 'dom',
          subtitleStatus: 'cancelled',
        },
      }),
    );
    expect(cardOffHtml).toContain('Mode Subtitle');
    expect(cardOffHtml).toContain('Nonaktif (Manual)');
    expect(cardOffHtml).toContain('Dibatalkan');

    const cardOnHtml = renderToStaticMarkup(
      React.createElement(VideoInfoCard, {
        info: {
          platform: 'youtube',
          videoCount: 1,
          detected: true,
          subtitleEnabled: true,
          subtitleFormat: 'youtube',
          subtitleLoadMethod: 'xhr',
          subtitleStatus: 'done',
        },
      }),
    );
    expect(cardOnHtml).toContain('Aktif (Tab ini)');
  });

  it('useServerControl pauses 1s polling while startLocalServer is pending and resumes once starting resolves', async () => {
    vi.useFakeTimers();
    const stateSlots: unknown[] = [];
    const refSlots: Array<{ current: unknown }> = [];
    const callbackSlots: Array<{ fn: unknown; deps?: unknown[] }> = [];
    const effectSlots: Array<{ deps?: unknown[]; cleanup?: () => void }> = [];
    let stateIdx = 0;
    let refIdx = 0;
    let callbackIdx = 0;
    let effectIdx = 0;
    let dirty = true;

    const depsChanged = (prev: unknown[] | undefined, next: unknown[] | undefined): boolean => {
      if (!prev || !next || prev.length !== next.length) return true;
      return next.some((value, idx) => !Object.is(value, prev[idx]));
    };

    const pendingEffects: Array<{ slotIdx: number; fn: () => void | (() => void); deps?: unknown[] }> = [];

    const mockReact = {
      useState<T>(initial: T | (() => T)): [T, (next: T | ((prev: T) => T)) => void] {
        const idx = stateIdx++;
        if (!(idx in stateSlots)) {
          stateSlots[idx] = typeof initial === 'function' ? (initial as () => T)() : initial;
        }
        const setState = (next: T | ((prev: T) => T)) => {
          const prev = stateSlots[idx] as T;
          const resolved = typeof next === 'function' ? (next as (p: T) => T)(prev) : next;
          if (!Object.is(prev, resolved)) {
            stateSlots[idx] = resolved;
            dirty = true;
          }
        };
        return [stateSlots[idx] as T, setState];
      },
      useRef<T>(initial: T): { current: T } {
        const idx = refIdx++;
        if (!(idx in refSlots)) {
          refSlots[idx] = { current: initial };
        }
        return refSlots[idx] as { current: T };
      },
      useCallback<T extends (...args: never[]) => unknown>(fn: T, deps?: unknown[]): T {
        const idx = callbackIdx++;
        const prev = callbackSlots[idx];
        if (!prev || depsChanged(prev.deps, deps)) {
          const entry = { fn, deps };
          callbackSlots[idx] = entry;
          return entry.fn;
        }
        return prev.fn as T;
      },
      useEffect(fn: () => void | (() => void), deps?: unknown[]) {
        const idx = effectIdx++;
        const prev = effectSlots[idx];
        if (!prev || depsChanged(prev.deps, deps)) {
          pendingEffects.push({ slotIdx: idx, fn, deps });
        }
      },
    };

    let resolveStart!: (value: unknown) => void;
    const startDeferred = new Promise((resolve) => {
      resolveStart = resolve;
    });
    const getStatusMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 'stopped',
        phase: null,
        backend_pid: null,
        ollama_pid: null,
        message: 'Server tidak aktif.',
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 'running',
        phase: null,
        backend_pid: 1234,
        ollama_pid: 5678,
        message: 'Server aktif.',
      });
    const startLocalServerMock = vi.fn().mockReturnValue(startDeferred);
    const stopLocalServerMock = vi.fn();
    const fakeWin = {
      setInterval: globalThis.setInterval.bind(globalThis),
      clearInterval: globalThis.clearInterval.bind(globalThis),
    };

    try {
      vi.resetModules();
      vi.doMock('react', () => mockReact);
      vi.doMock('~/utils/api', () => ({
        api: {
          getServerControlStatus: getStatusMock,
          startLocalServer: startLocalServerMock,
          stopLocalServer: stopLocalServerMock,
        },
      }));

      await withGlobals({ window: fakeWin }, async () => {
        const { useServerControl } = await import('~/entrypoints/popup/hooks/useServerControl');
        const checkServerHealth = vi.fn().mockResolvedValue(undefined);
        const loadModels = vi.fn().mockResolvedValue(undefined);
        const loadStats = vi.fn().mockResolvedValue(undefined);
        const applyServerStoppedUi = vi.fn();
        const showResult = vi.fn();

        let hook!: ReturnType<typeof useServerControl>;
        const flush = async () => {
          for (let round = 0; round < 6; round += 1) {
            if (dirty) {
              dirty = false;
              stateIdx = 0;
              refIdx = 0;
              callbackIdx = 0;
              effectIdx = 0;
              pendingEffects.length = 0;
              hook = useServerControl({
                checkServerHealth,
                loadModels,
                loadStats,
                applyServerStoppedUi,
                showResult,
              });
              for (const eff of pendingEffects.splice(0)) {
                effectSlots[eff.slotIdx]?.cleanup?.();
                const cleanup = eff.fn();
                effectSlots[eff.slotIdx] = {
                  deps: eff.deps,
                  cleanup: typeof cleanup === 'function' ? cleanup : undefined,
                };
              }
            }
            await Promise.resolve();
            await Promise.resolve();
            if (!dirty) break;
          }
        };

        await flush();
        expect(getStatusMock).toHaveBeenCalledTimes(1);
        expect(hook.serverControl.status).toBe('stopped');

        const startPromise = hook.handleStartServer();
        await flush();
        expect(startLocalServerMock).toHaveBeenCalledTimes(1);
        expect(hook.serverControl.status).toBe('starting');
        expect(hook.serverControl.pendingAction).toBe('start');

        // Must NOT poll while startLocalServer() is still in flight.
        await vi.advanceTimersByTimeAsync(3500);
        await flush();
        expect(getStatusMock).toHaveBeenCalledTimes(1);

        // Once startLocalServer() resolves with 'starting', polling resumes.
        resolveStart({
          ok: true,
          status: 'starting',
          phase: 'loading_model',
          backend_pid: null,
          ollama_pid: null,
          message: 'Memuat model GPU...',
        });
        await startPromise;
        await flush();
        expect(hook.serverControl.pendingAction).toBeNull();
        expect(hook.serverControl.status).toBe('starting');

        await vi.advanceTimersByTimeAsync(1000);
        await flush();
        expect(getStatusMock).toHaveBeenCalledTimes(2);
        expect(hook.serverControl.status).toBe('running');

        // Cleanup effects (unmount).
        for (const slot of effectSlots) {
          slot?.cleanup?.();
        }
      });
    } finally {
      vi.doUnmock('react');
      vi.doUnmock('~/utils/api');
      vi.resetModules();
      vi.useRealTimers();
    }
  });
});
