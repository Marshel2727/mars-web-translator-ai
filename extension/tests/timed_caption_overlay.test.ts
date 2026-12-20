import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  createTimedCaptionOverlay,
  createYouTubeCaptionObserver,
  dismissSubtitleToast,
  getSessionToken,
  initSubtitleTranslator,
  parseVTT,
  parseYouTube,
  parseYouTubeXml,
  processTrackElement,
  restoreSubtitle,
  TIMED_OVERLAY_ACTIVE_CLASS,
  TIMED_OVERLAY_ID,
  TIMED_OVERLAY_STYLE_ID,
} from '~/lib/content/subtitle_translator';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { TranslateStreamOptions } from '~/utils/types';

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

interface MockDomElement {
  id: string;
  tagName: string;
  textContent: string;
  style: Record<string, string>;
  attrs: Map<string, string>;
  classes: Set<string>;
  children: MockDomElement[];
  parentElement: MockDomElement | null;
  classList: {
    add: (cls: string) => void;
    remove: (cls: string) => void;
    contains: (cls: string) => boolean;
  };
  setAttribute: (k: string, v: string) => void;
  getAttribute: (k: string) => string | null;
  removeAttribute: (k: string) => void;
  appendChild: (child: MockDomElement) => MockDomElement;
  attachShadow: (init: { mode: string }) => {
    innerHTML: string;
    getElementById: (id: string) => unknown;
    querySelector: (sel: string) => unknown;
  };
  remove: () => void;
}

function createMockElement(tagName: string, id = ''): MockDomElement {
  const classes = new Set<string>();
  const attrs = new Map<string, string>();
  const el: MockDomElement = {
    id,
    tagName: tagName.toUpperCase(),
    textContent: '',
    style: {},
    attrs,
    classes,
    children: [],
    parentElement: null,
    classList: {
      add: (cls: string) => {
        classes.add(cls);
      },
      remove: (cls: string) => {
        classes.delete(cls);
      },
      contains: (cls: string) => classes.has(cls),
    },
    setAttribute: (k: string, v: string) => {
      attrs.set(k, v);
    },
    getAttribute: (k: string) => attrs.get(k) ?? null,
    removeAttribute: (k: string) => {
      attrs.delete(k);
    },
    appendChild: (child: MockDomElement) => {
      child.parentElement = el;
      el.children.push(child);
      return child;
    },
    attachShadow: () => ({
      innerHTML: '',
      getElementById: () => null,
      querySelector: () => null,
    }),
    remove: () => {
      if (el.parentElement) {
        el.parentElement.children = el.parentElement.children.filter((c) => c !== el);
        el.parentElement = null;
      }
    },
  };
  return el;
}

function createMockYouTubeDom() {
  const head = createMockElement('head');
  const root = createMockElement('html');
  const player = createMockElement('div', 'movie_player');
  const ccButton = createMockElement('button');
  ccButton.setAttribute('aria-pressed', 'true');

  const videoListeners = new Map<string, Set<() => void>>();
  const video = {
    currentTime: 0,
    paused: false,
    ended: false,
    readyState: 4,
    duration: 120,
    parentElement: player,
    getBoundingClientRect: () => ({ width: 960, height: 540 }),
    addEventListener(type: string, cb: () => void) {
      if (!videoListeners.has(type)) videoListeners.set(type, new Set());
      videoListeners.get(type)!.add(cb);
    },
    removeEventListener(type: string, cb: () => void) {
      videoListeners.get(type)?.delete(cb);
    },
    emit(type: string) {
      for (const cb of Array.from(videoListeners.get(type) ?? [])) cb();
    },
  };

  const mockDocument = {
    head,
    documentElement: root,
    createElement(tag: string) {
      return createMockElement(tag);
    },
    getElementById(id: string) {
      if (id === 'movie_player') return player;
      const search = (parent: MockDomElement): MockDomElement | null => {
        for (const child of parent.children) {
          if (child.id === id) return child;
          const nested = search(child);
          if (nested) return nested;
        }
        return null;
      };
      return search(player) || search(head) || search(root);
    },
    querySelector(sel: string) {
      if (sel.includes('#movie_player')) return player;
      if (sel.includes('.ytp-subtitles-button')) return ccButton;
      return null;
    },
    querySelectorAll(sel: string) {
      if (sel === 'video') return [video];
      return [];
    },
  };

  return { head, root, player, ccButton, video, videoListeners, mockDocument };
}

describe('Timed Indonesian caption overlay for YouTube', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    dismissSubtitleToast(true);
  });

  it('extracts both startMs and endMs across parseYouTube, parseYouTubeXml (srv3 & srv1), and parseVTT', () => {
    const json3 = JSON.stringify({
      events: [
        { tStartMs: 1500, dDurationMs: 2800, segs: [{ utf8: 'First json3 cue' }] },
        { tStartMs: 5000, segs: [{ utf8: 'No duration cue' }] },
      ],
    });
    expect(parseYouTube(json3).items).toEqual([
      { id: 'yt_0', text: 'First json3 cue', startMs: 1500, endMs: 4300 },
      { id: 'yt_1', text: 'No duration cue', startMs: 5000 },
    ]);

    const srv3 =
      '<timedtext format="3"><body><p t="2000" d="3100">Srv3 line</p></body></timedtext>';
    expect(parseYouTubeXml(srv3).items).toEqual([
      { id: 'ytx_0', text: 'Srv3 line', startMs: 2000, endMs: 5100 },
    ]);

    const srv1 = '<transcript><text start="3.5" dur="1.75">Srv1 line</text></transcript>';
    expect(parseYouTubeXml(srv1).items).toEqual([
      { id: 'ytx_0', text: 'Srv1 line', startMs: 3500, endMs: 5250 },
    ]);

    const vtt = [
      'WEBVTT',
      '',
      '00:00:01.200 --> 00:00:04.700 align:start position:0%',
      'VTT line with settings',
      '',
      '01:02.000 --> 01:05.500',
      'Short MM:SS cue',
    ].join('\n');
    expect(parseVTT(vtt).items).toEqual([
      { id: 'vtt_0', text: 'VTT line with settings', startMs: 1200, endMs: 4700 },
      { id: 'vtt_1', text: 'Short MM:SS cue', startMs: 62000, endMs: 65500 },
    ]);
  });

  it('hides .ytp-caption-window-container via mars-yt-overlay-active, renders pure Indonesian at video.currentTime, handles seek to untranslated cue, and respects CC toggle', async () => {
    vi.useFakeTimers();
    const { head, player, ccButton, video, videoListeners, mockDocument } = createMockYouTubeDom();

    let ccMutationCallback: (() => void) | null = null;

    await withGlobals(
      {
        document: mockDocument,
        MutationObserver: class {
          constructor(cb: () => void) {
            ccMutationCallback = cb;
          }
          observe() {}
          disconnect() {}
        },
      },
      () => {
        const overlay = createTimedCaptionOverlay();
        try {
          overlay.setCues(
            [
              { id: 'yt_0', text: 'Line one English', startMs: 1000, endMs: 4500 },
              { id: 'yt_1', text: 'Line two English', startMs: 2500, endMs: 5500 },
              { id: 'yt_2', text: 'Far cue English', startMs: 30000, endMs: 34000 },
            ],
            'VID_OVERLAY',
          );
          overlay.setEnabled(true);

          // At t=1.5s, yt_0 is active but NOT yet translated -> native captions stay visible
          video.currentTime = 1.5;
          overlay.syncNow();
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
          expect(overlay.isHandlingCurrentPlayback()).toBe(false);

          // WebSocket delivers yt_0 mid-playback -> overlay activates IMMEDIATELY in 0ms!
          overlay.setTranslation('yt_0', 'Baris satu Indonesia');
          const overlayEl = mockDocument.getElementById(TIMED_OVERLAY_ID);
          expect(overlayEl).not.toBeNull();
          expect(head.children.some((c) => c.id === TIMED_OVERLAY_STYLE_ID)).toBe(true);
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);
          expect(overlayEl!.style.display).toBe('block');
          expect(overlayEl!.textContent).toBe('Baris satu Indonesia');
          expect(overlay.isHandlingCurrentPlayback()).toBe(true);

          // Rolling overlap at t=3.0s with both yt_0 and yt_1 translated -> clean 2-line Indonesian
          overlay.setTranslation('yt_1', 'Baris dua Indonesia');
          video.currentTime = 3.0;
          video.emit('timeupdate');
          expect(overlayEl!.textContent).toBe('Baris satu Indonesia\nBaris dua Indonesia');

          // Seek to untranslated yt_2 at t=31.0s -> temporarily restores native captions
          video.currentTime = 31.0;
          video.emit('seeked');
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
          expect(overlayEl!.style.display).toBe('none');

          // Once yt_2 arrives from WebSocket -> immediately flips back to pure Indonesian!
          overlay.setTranslation('yt_2', 'Baris jauh Indonesia');
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);
          expect(overlayEl!.style.display).toBe('block');
          expect(overlayEl!.textContent).toBe('Baris jauh Indonesia');

          // Turning YouTube CC OFF (aria-pressed="false") hides overlay and removes active class
          ccButton.setAttribute('aria-pressed', 'false');
          ccMutationCallback?.();
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
          expect(overlayEl!.style.display).toBe('none');
          expect(overlay.isHandlingCurrentPlayback()).toBe(false);

          // Turning CC back ON resumes Indonesian overlay immediately
          ccButton.setAttribute('aria-pressed', 'true');
          ccMutationCallback?.();
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);
          expect(overlayEl!.textContent).toBe('Baris jauh Indonesia');
        } finally {
          overlay.dispose();
        }

        // dispose() removes overlay, active class, style tag, and all video listeners
        expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
        expect(mockDocument.getElementById(TIMED_OVERLAY_ID)).toBeNull();
        expect(head.children.some((c) => c.id === TIMED_OVERLAY_STYLE_ID)).toBe(false);
        expect(videoListeners.get('timeupdate')?.size ?? 0).toBe(0);
      },
    );
  });

  it('prevents duplicate Ollama calls from YouTube DOM observer when shouldPauseForOverlay() is true', async () => {
    vi.useFakeTimers();

    const seg = {
      nodeType: 1,
      textContent: 'Word by word ASR update',
      dataset: {} as Record<string, string>,
      parentElement: null as unknown,
      matches: (sel: string) => sel.includes('.ytp-caption-segment'),
      closest: () => null,
    };

    const translateBatchStream = vi.fn();
    const translateBatch = vi.fn();
    let overlayHandling = true;

    await withGlobals(
      {
        window: { addEventListener() {}, removeEventListener() {} },
        location: {
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=_--8K1BW_O4',
        },
        document: {
          documentElement: {},
          querySelector: () => null,
          querySelectorAll: (sel: string) =>
            sel.includes('.ytp-caption-segment') ? [seg] : [],
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const observer = createYouTubeCaptionObserver({
          callbacks: { apiClient: { translateBatch, translateBatchStream } },
          shouldPauseForOverlay: () => overlayHandling,
        });
        try {
          observer.scanAndTranslate();
          await vi.advanceTimersByTimeAsync(200);
          expect(translateBatchStream).not.toHaveBeenCalled();
          expect(translateBatch).not.toHaveBeenCalled();

          // Once overlay stops handling, observer resumes fallback cleanly
          overlayHandling = false;
          translateBatchStream.mockResolvedValue({
            results: [{ id: 'ytdom_0', translated_text: 'Pembaruan ASR kata demi kata' }],
          });
          observer.scanAndTranslate();
          await vi.advanceTimersByTimeAsync(150);
          expect(translateBatchStream).toHaveBeenCalledTimes(1);
        } finally {
          observer.dispose();
        }
      },
    );
  });

  it('wires timed overlay into MARS_STREAM_SUBTITLE and clears overlay + timers on disable and yt-navigate-finish', async () => {
    vi.useFakeTimers();
    const { player, video, videoListeners, mockDocument } = createMockYouTubeDom();
    video.currentTime = 2.0;

    let currentHref = 'https://www.youtube.com/watch?v=_--8K1BW_O4';
    const windowListeners = new Map<string, Set<(event: unknown) => void>>();
    const mockWindow: Record<string, unknown> & {
      dispatchEvent: (ev: { type: string }) => boolean;
    } = {
      addEventListener(type: string, cb: (event: unknown) => void) {
        if (!windowListeners.has(type)) windowListeners.set(type, new Set());
        windowListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: (event: unknown) => void) {
        windowListeners.get(type)?.delete(cb);
      },
      dispatchEvent(ev: { type: string }) {
        for (const cb of Array.from(windowListeners.get(ev.type) ?? [])) cb(ev);
        return true;
      },
      postMessage: vi.fn(),
    };

    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          const results = items.map((it) => {
            const translated = `ID:${it.text}`;
            options?.onItem?.({ id: it.id, translated_text: translated });
            return { id: it.id, translated_text: translated };
          });
          return { results, model: 'qwen3:4b', translation_profile: 'prof-yt' };
        },
      ),
    };

    let runtimeListener:
      | ((msg: unknown, sender: unknown, sendResponse: (res: unknown) => void) => unknown)
      | undefined;
    vi.spyOn(fakeBrowser.runtime.onMessage, 'addListener').mockImplementation((fn) => {
      runtimeListener = fn as typeof runtimeListener;
    });

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: {
          get hostname() {
            return 'www.youtube.com';
          },
          get href() {
            return currentHref;
          },
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const cleanup = initSubtitleTranslator({
          apiClient: streamApi,
        });
        try {
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );

          const msgListener = Array.from(windowListeners.get('message') ?? [])[0];
          await msgListener?.({
            source: mockWindow,
            data: {
              type: 'MARS_STREAM_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=_--8K1BW_O4&lang=en&fmt=json3',
              content: JSON.stringify({
                events: [
                  { tStartMs: 1000, dDurationMs: 4000, segs: [{ utf8: 'Hello YouTube overlay' }] },
                ],
              }),
              subtitleType: 'youtube',
              loadMethod: 'xhr',
              videoId: '_--8K1BW_O4',
              token: getSessionToken(),
            },
          });

          const overlayEl = mockDocument.getElementById(TIMED_OVERLAY_ID);
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);
          expect(overlayEl?.textContent).toBe('ID:Hello YouTube overlay');

          // Disable subtitle -> clears overlay, removes active class, detaches video listeners
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: false },
            {},
            vi.fn(),
          );
          await vi.advanceTimersByTimeAsync(150);

          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
          expect(mockDocument.getElementById(TIMED_OVERLAY_ID)).toBeNull();
          expect(videoListeners.get('timeupdate')?.size ?? 0).toBe(0);

          // Re-enable, stream again, then yt-navigate-finish -> clears overlay & restores native captions
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          await msgListener?.({
            source: mockWindow,
            data: {
              type: 'MARS_STREAM_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=_--8K1BW_O4&lang=en&fmt=json3&n=2',
              content: JSON.stringify({
                events: [
                  { tStartMs: 1000, dDurationMs: 4000, segs: [{ utf8: 'Before nav overlay' }] },
                ],
              }),
              subtitleType: 'youtube',
              loadMethod: 'fetch',
              videoId: '_--8K1BW_O4',
              token: getSessionToken(),
            },
          });
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);

          currentHref = 'https://www.youtube.com/watch?v=NEXT_VID_2';
          mockWindow.dispatchEvent(new Event('yt-navigate-finish'));
          expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
          expect(mockDocument.getElementById(TIMED_OVERLAY_ID)).toBeNull();
          expect(videoListeners.get('timeupdate')?.size ?? 0).toBe(0);
        } finally {
          cleanup();
        }
      },
    );
  });

  it('RESTORE_SUBTITLE fully disables tab & syncs MAIN world false, restoreSubtitle honors shouldProceed guard, and processTrackElement exits on pre-aborted signal', async () => {
    vi.useFakeTimers();
    const { player, ccButton, mockDocument } = createMockYouTubeDom();

    // 1. Timed overlay observes CC button even when CC starts OFF
    let ccObserverCb: (() => void) | null = null;
    await withGlobals(
      {
        document: mockDocument,
        MutationObserver: class {
          constructor(cb: () => void) {
            ccObserverCb = cb;
          }
          observe() {}
          disconnect() {}
        },
      },
      () => {
        ccButton.setAttribute('aria-pressed', 'false');
        const overlay = createTimedCaptionOverlay();
        overlay.setCues([{ id: 'c0', text: 'Hi', startMs: 0, endMs: 5000 }], 'V_CC');
        overlay.setTranslation('c0', 'Hai');
        overlay.setEnabled(true);
        overlay.syncNow();
        expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(false);
        expect(ccObserverCb).not.toBeNull();

        ccButton.setAttribute('aria-pressed', 'true');
        ccObserverCb?.();
        expect(player.classList.contains(TIMED_OVERLAY_ACTIVE_CLASS)).toBe(true);
        overlay.dispose();
      },
    );

    // 2. processTrackElement returns immediately on pre-aborted AbortSignal without pausing video or fetching
    const fetchSpy = vi.fn();
    const videoPauseSpy = vi.fn();
    const aborted = new AbortController();
    aborted.abort();
    const trackAttrs = new Map<string, string>([['src', 'https://cdn.example.com/en.vtt']]);
    const mockTrack = {
      kind: 'subtitles',
      track: { cues: null },
      getAttribute: (k: string) => trackAttrs.get(k) ?? null,
      setAttribute: (k: string, v: string) => trackAttrs.set(k, v),
      hasAttribute: (k: string) => trackAttrs.has(k),
      removeAttribute: (k: string) => trackAttrs.delete(k),
      closest: () => ({ paused: false, pause: videoPauseSpy }),
    } as unknown as HTMLTrackElement;

    await withGlobals({ fetch: fetchSpy, location: { href: 'https://example.com' } }, async () => {
      await processTrackElement(mockTrack, {}, aborted.signal);
    });
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(videoPauseSpy).not.toHaveBeenCalled();
    expect(trackAttrs.has('data-mars-translated')).toBe(false);

    // 3. restoreSubtitle(shouldProceed) skips destructive DOM mutations if re-enabled within 100ms
    const cue = { startTime: 0, endTime: 2, text: 'Original' } as unknown as TextTrackCue & {
      text: string;
    };
    const postedRestore: Array<Record<string, unknown>> = [];
    await withGlobals(
      {
        window: { postMessage: (d: Record<string, unknown>) => postedRestore.push(d) },
        document: {
          querySelectorAll: (sel: string) =>
            sel === 'video' ? [{ textTracks: [{ cues: [cue] }] }] : [],
        },
      },
      async () => {
        const win = (globalThis as Record<string, unknown>).window as Record<string, unknown>;
        win.marsSubtitleDetected = true;
        const p = restoreSubtitle(() => false);
        await vi.advanceTimersByTimeAsync(120);
        await p;
        // Guard returned false -> did NOT wipe marsSubtitleDetected or set passthroughUntil
        expect(win.marsSubtitleDetected).toBe(true);
        expect(win.marsSubtitlePassthroughUntil).toBeUndefined();
      },
    );

    // 4. RESTORE_SUBTITLE runtime handler sets marsSubtitleEnabled=false and syncs MAIN world false
    const postedMessages: Array<Record<string, unknown>> = [];
    const windowListeners = new Map<string, Set<(event: unknown) => void>>();
    const mockWindow: Record<string, unknown> = {
      addEventListener(type: string, cb: (event: unknown) => void) {
        if (!windowListeners.has(type)) windowListeners.set(type, new Set());
        windowListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: (event: unknown) => void) {
        windowListeners.get(type)?.delete(cb);
      },
      dispatchEvent: () => true,
      postMessage(data: Record<string, unknown>) {
        postedMessages.push(data);
      },
    };
    let runtimeListener:
      | ((msg: unknown, sender: unknown, sendResponse: (res: unknown) => void) => unknown)
      | undefined;
    vi.spyOn(fakeBrowser.runtime.onMessage, 'addListener').mockImplementation((fn) => {
      runtimeListener = fn as typeof runtimeListener;
    });

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: { hostname: 'www.youtube.com', href: 'https://www.youtube.com/watch?v=RESTORE_1' },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const cleanup = initSubtitleTranslator();
        try {
          runtimeListener?.({ type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true }, {}, vi.fn());
          expect(mockWindow.marsSubtitleEnabled).toBe(true);

          const restoreResp = vi.fn();
          runtimeListener?.({ type: MESSAGE_TYPES.RESTORE_SUBTITLE }, {}, restoreResp);
          await vi.advanceTimersByTimeAsync(120);

          expect(restoreResp).toHaveBeenCalledWith({ ok: true });
          expect(mockWindow.marsSubtitleEnabled).toBe(false);
          expect(postedMessages).toContainEqual({
            type: 'MARS_SET_SUBTITLE_ENABLED',
            enabled: false,
            token: getSessionToken(),
          });
        } finally {
          cleanup();
        }
      },
    );
  });
});
