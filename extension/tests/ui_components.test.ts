import fs from 'node:fs';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { updateTabBadge } from '~/lib/background/worker_logic';
import {
  dismissSubtitleToast,
  showSubtitleStatus,
} from '~/lib/content/subtitle_translator';
import {
  escapeHtml,
  formatTooltipHtml,
  isAiChatBlocked,
  isHostMatched,
  removeTooltip,
  showTranslationTooltip,
} from '~/lib/content/tooltip';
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
});
