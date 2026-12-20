import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  INTERCEPTOR_INIT_EVENT,
  INTERCEPTOR_INIT_TOKEN_ATTR,
  installSubtitleInterceptor,
  type MarsInterceptorWindow,
} from '~/lib/content/subtitle/interceptor_core';
import {
  createGenericCaptionObserver,
  detectGenericDomCaptions,
  detectPlatformFromHost,
  dismissSubtitleToast,
  initSubtitleTranslator,
  isFrontendMastersHost,
  processTrackElement,
  restoreSubtitle,
  scanVideoInfo,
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

describe('Zero-refresh video subtitle activation across all players', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    dismissSubtitleToast(true);
  });

  it('recognizes master.dev and frontendmasters.com as Frontend Masters', () => {
    expect(isFrontendMastersHost('master.dev')).toBe(true);
    expect(isFrontendMastersHost('courses.master.dev')).toBe(true);
    expect(isFrontendMastersHost('frontendmasters.com')).toBe(true);
    expect(isFrontendMastersHost('www.frontendmasters.com')).toBe(true);
    expect(isFrontendMastersHost('notmaster.dev')).toBe(false);
    expect(detectPlatformFromHost('master.dev')).toBe('frontendmasters');
    expect(detectPlatformFromHost('sub.master.dev')).toBe('frontendmasters');
    expect(detectPlatformFromHost('frontendmasters.com')).toBe('frontendmasters');
  });

  it('replays passively observed YouTube /api/timedtext metadata on SET_SUBTITLE_ENABLED without refresh or CC toggle', async () => {
    vi.useFakeTimers();

    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];
    const fetchCalls: Array<{ url: string; init?: RequestInit }> = [];
    const origXhrSendCalls: number[] = [];

    const ytBody = JSON.stringify({
      events: [
        { tStartMs: 0, dDurationMs: 2000, segs: [{ utf8: 'Look-ahead cue one' }] },
        { tStartMs: 3000, dDurationMs: 2000, segs: [{ utf8: 'Look-ahead cue two' }] },
      ],
    });

    const mockWindow = {
      addEventListener(type: string, cb: (event: unknown) => void) {
        if (!eventListeners.has(type)) eventListeners.set(type, new Set());
        eventListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: (event: unknown) => void) {
        eventListeners.get(type)?.delete(cb);
      },
      dispatchEvent(ev: { type: string }) {
        for (const cb of Array.from(eventListeners.get(ev.type) ?? [])) cb(ev);
        return true;
      },
      postMessage(data: Record<string, unknown>) {
        postedMessages.push(data);
        for (const cb of Array.from(eventListeners.get('message') ?? [])) {
          cb({ source: mockWindow, data });
        }
      },
      fetch: vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        fetchCalls.push({ url, init });
        return new Response(ytBody, {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }),
    } as unknown as MarsInterceptorWindow;

    class MockXHR {
      status = 200;
      responseType = '';
      responseText = '';
      withCredentials = false;
      open() {}
      setRequestHeader() {}
      send() {
        origXhrSendCalls.push(1);
      }
      abort() {}
      addEventListener() {}
      removeEventListener() {}
    }

    const mockDocument = {
      currentScript: null,
      documentElement: {
        setAttribute: (k: string, v: string) => rootAttrs.set(k, v),
        getAttribute: (k: string) => rootAttrs.get(k) ?? null,
        hasAttribute: (k: string) => rootAttrs.has(k),
        removeAttribute: (k: string) => rootAttrs.delete(k),
      },
    };

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: {
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=REPLAY_VID_1',
        },
        XMLHttpRequest: MockXHR,
      },
      async () => {
        installSubtitleInterceptor();
        const token = 'passive-replay-token-123';
        mockDocument.documentElement.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, token);
        mockWindow.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));

        // 1. While OFF, YouTube loads /api/timedtext via XHR -> zero fetch replay, zero stream messages
        const xhr = new MockXHR() as unknown as XMLHttpRequest;
        xhr.open(
          'GET',
          'https://www.youtube.com/api/timedtext?v=REPLAY_VID_1&lang=en&fmt=json3',
          true,
        );
        xhr.withCredentials = true;
        xhr.setRequestHeader('X-YouTube-Client-Name', '1');
        xhr.send();

        // Sidebar hover preview (other video) and Indonesian URL must NOT override the active passive entry
        const hoverXhr = new MockXHR() as unknown as XMLHttpRequest;
        hoverXhr.open(
          'GET',
          'https://www.youtube.com/api/timedtext?v=SIDEBAR_HOVER&lang=en&fmt=json3',
          true,
        );
        hoverXhr.send();

        const idXhr = new MockXHR() as unknown as XMLHttpRequest;
        idXhr.open(
          'GET',
          'https://www.youtube.com/api/timedtext?v=REPLAY_VID_1&lang=id&fmt=json3',
          true,
        );
        idXhr.send();

        expect(origXhrSendCalls).toHaveLength(3);
        expect(fetchCalls).toHaveLength(0);
        expect(postedMessages.filter((m) => m.type === 'MARS_STREAM_SUBTITLE')).toHaveLength(0);

        // 2. User clicks "Aktifkan Subtitle Tab Ini" AFTER video already loaded -> instant passive replay!
        mockWindow.postMessage(
          { type: 'MARS_SET_SUBTITLE_ENABLED', enabled: true, token },
          '*',
        );
        await vi.advanceTimersByTimeAsync(20);

        expect(fetchCalls).toHaveLength(1);
        expect(fetchCalls[0]?.url).toBe(
          'https://www.youtube.com/api/timedtext?v=REPLAY_VID_1&lang=en&fmt=json3',
        );
        expect(fetchCalls[0]?.init?.credentials).toBe('include');
        expect(fetchCalls[0]?.init?.headers).toEqual({ 'X-YouTube-Client-Name': '1' });

        const streamMsgs = postedMessages.filter((m) => m.type === 'MARS_STREAM_SUBTITLE');
        expect(streamMsgs).toHaveLength(1);
        expect(streamMsgs[0]).toMatchObject({
          type: 'MARS_STREAM_SUBTITLE',
          url: 'https://www.youtube.com/api/timedtext?v=REPLAY_VID_1&lang=en&fmt=json3',
          content: ytBody,
          subtitleType: 'youtube',
          videoId: 'REPLAY_VID_1',
          token,
        });

        // Repeated enable in same epoch does not duplicate replay
        mockWindow.postMessage(
          { type: 'MARS_SET_SUBTITLE_ENABLED', enabled: true, token },
          '*',
        );
        await vi.advanceTimersByTimeAsync(20);
        expect(fetchCalls).toHaveLength(1);
      },
    );
  });

  it('translates programmatic video.textTracks (master.dev/HLS) without <track>, hits lookupLocalCache in 0ms, translates dynamic cuechange cues without duplicates, and restores on OFF', async () => {
    vi.useFakeTimers();

    const cueListeners = new Map<string, Set<() => void>>();
    const trackListListeners = new Map<string, Set<() => void>>();
    const videoListeners = new Map<string, Set<() => void>>();

    const cueCached = {
      startTime: 1,
      endTime: 3,
      text: "And we'll run that. OK, that looks good.",
    } as unknown as TextTrackCue & { text: string; startTime: number };
    const cueBackend = {
      startTime: 5,
      endTime: 8,
      text: 'Now let us inspect the agent state.',
    } as unknown as TextTrackCue & { text: string; startTime: number };

    const cuesArray: Array<TextTrackCue & { text: string; startTime: number }> = [
      cueCached,
      cueBackend,
    ];

    const mockTextTrack = {
      kind: 'subtitles',
      mode: 'showing',
      cues: cuesArray as unknown as TextTrackCueList,
      addEventListener(type: string, cb: () => void) {
        if (!cueListeners.has(type)) cueListeners.set(type, new Set());
        cueListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: () => void) {
        cueListeners.get(type)?.delete(cb);
      },
      triggerCueChange() {
        for (const cb of Array.from(cueListeners.get('cuechange') ?? [])) cb();
      },
    };

    const mockTextTracks = Object.assign([mockTextTrack], {
      addEventListener(type: string, cb: () => void) {
        if (!trackListListeners.has(type)) trackListListeners.set(type, new Set());
        trackListListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: () => void) {
        trackListListeners.get(type)?.delete(cb);
      },
    });

    const mockVideo = {
      currentTime: 0,
      paused: false,
      ended: false,
      readyState: 4,
      textTracks: mockTextTracks,
      parentElement: null,
      addEventListener(type: string, cb: () => void) {
        if (!videoListeners.has(type)) videoListeners.set(type, new Set());
        videoListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: () => void) {
        videoListeners.get(type)?.delete(cb);
      },
    };

    const localCache = new Map<string, string>([
      [
        "And we'll run that. OK, that looks good.",
        'Dan kita akan menjalankannya. Oke, itu terlihat bagus.',
      ],
    ]);

    const sentToBackend: string[][] = [];
    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          sentToBackend.push(items.map((it) => it.text));
          const results = items.map((it) => {
            const translated = `ID:${it.text}`;
            options?.onItem?.({ id: it.id, translated_text: translated });
            return { id: it.id, translated_text: translated };
          });
          return { results, model: 'qwen3:4b', translation_profile: 'prof-1' };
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
        window: {
          addEventListener() {},
          removeEventListener() {},
          dispatchEvent: () => true,
          postMessage: vi.fn(),
        },
        location: {
          hostname: 'master.dev',
          href: 'https://master.dev/courses/background-ai-agents/testing-hitl/',
        },
        document: {
          getElementById: () => null,
          documentElement: {
            setAttribute() {},
            getAttribute: () => '1',
            removeAttribute() {},
            appendChild: (n: unknown) => n,
          },
          querySelector: () => null,
          querySelectorAll: (sel: string) => (sel === 'video' ? [mockVideo] : []),
          getElementsByTagName: () => ({ length: 0 }),
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const cleanup = initSubtitleTranslator({
          apiClient: streamApi,
          lookupLocalCache: (text) => localCache.get(text) ?? null,
        });
        try {
          // 1. Before enabling, scanVideoInfo detects video.textTracks and master.dev platform
          const beforeInfo = scanVideoInfo();
          expect(beforeInfo.platform).toBe('frontendmasters');
          expect(beforeInfo.isVideoPage).toBe(true);
          expect(beforeInfo.subtitleDetected).toBe(true);
          expect(beforeInfo.subtitleLoadMethod).toBe('track');
          expect(streamApi.translateBatchStream).not.toHaveBeenCalled();

          // 2. Enable subtitle tab -> cached cue flips in 0ms; only uncached cue goes to WS
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          await vi.advanceTimersByTimeAsync(20);

          expect(cueCached.text).toBe(
            'Dan kita akan menjalankannya. Oke, itu terlihat bagus.',
          );
          expect(cueBackend.text).toBe('ID:Now let us inspect the agent state.');
          expect(sentToBackend).toEqual([['Now let us inspect the agent state.']]);
          expect(cueListeners.get('cuechange')?.size).toBe(1);

          // 3. HLS appends a dynamic cue and fires cuechange -> translates ONLY the new cue
          const cueDynamic = {
            startTime: 12,
            endTime: 15,
            text: 'Here comes the next HLS segment.',
          } as unknown as TextTrackCue & { text: string; startTime: number };
          cuesArray.push(cueDynamic);
          mockTextTrack.triggerCueChange();
          await vi.advanceTimersByTimeAsync(120);

          expect(cueDynamic.text).toBe('ID:Here comes the next HLS segment.');
          expect(sentToBackend).toEqual([
            ['Now let us inspect the agent state.'],
            ['Here comes the next HLS segment.'],
          ]);

          // 4. Disable subtitle tab -> restores ALL original cue.text and detaches listeners
          const disableResp = vi.fn();
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: false },
            {},
            disableResp,
          );
          await vi.advanceTimersByTimeAsync(150);

          expect(cueCached.text).toBe("And we'll run that. OK, that looks good.");
          expect(cueBackend.text).toBe('Now let us inspect the agent state.');
          expect(cueDynamic.text).toBe('Here comes the next HLS segment.');
          expect(cueListeners.get('cuechange')?.size ?? 0).toBe(0);
          expect(trackListListeners.get('addtrack')?.size ?? 0).toBe(0);
          expect(videoListeners.get('loadedmetadata')?.size ?? 0).toBe(0);
          expect(disableResp).toHaveBeenCalledWith(
            expect.objectContaining({ ok: true, enabled: false }),
          );

          // 5. Re-enable -> WeakSet was cleared so cues translate cleanly again
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          await vi.advanceTimersByTimeAsync(20);
          expect(cueCached.text).toBe(
            'Dan kita akan menjalankannya. Oke, itu terlihat bagus.',
          );
          expect(cueBackend.text).toBe('ID:Now let us inspect the agent state.');
        } finally {
          cleanup();
        }
      },
    );
  });

  it('processTrackElement translates live cues on cross-origin <track> without calling fetch(src) and restores cleanly', async () => {
    const cue1 = {
      startTime: 1,
      endTime: 3,
      text: 'Cross-origin cue one',
    } as unknown as TextTrackCue & { text: string; startTime: number };
    const cue2 = {
      startTime: 4,
      endTime: 6,
      text: 'Cross-origin cue two',
    } as unknown as TextTrackCue & { text: string; startTime: number };

    const attrs = new Map<string, string>([
      ['src', 'https://other-cdn.example.com/captions/en.vtt'],
    ]);
    const mockTrack = {
      kind: 'subtitles',
      track: { cues: [cue1, cue2] as unknown as TextTrackCueList },
      getAttribute: (k: string) => attrs.get(k) ?? null,
      setAttribute: (k: string, v: string) => attrs.set(k, v),
      hasAttribute: (k: string) => attrs.has(k),
      removeAttribute: (k: string) => attrs.delete(k),
      closest: () => null,
    } as unknown as HTMLTrackElement;

    const fetchSpy = vi.fn(() => {
      throw new Error('CORS blocked fetch should never be called when live cues exist!');
    });

    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          const results = items.map((it) => {
            const translated = `ID:${it.text}`;
            options?.onItem?.({ id: it.id, translated_text: translated });
            return { id: it.id, translated_text: translated };
          });
          return { results };
        },
      ),
    };

    await withGlobals(
      {
        window: { postMessage: vi.fn() },
        location: { hostname: 'coursera.org', href: 'https://www.coursera.org/learn/ai' },
        fetch: fetchSpy,
        document: {
          documentElement: { appendChild: (n: unknown) => n },
          querySelector: () => null,
          querySelectorAll: (sel: string) =>
            sel === 'track[data-mars-translated]' ? [mockTrack] : [],
        },
      },
      async () => {
        await processTrackElement(mockTrack, { apiClient: streamApi });

        expect(fetchSpy).not.toHaveBeenCalled();
        expect(cue1.text).toBe('ID:Cross-origin cue one');
        expect(cue2.text).toBe('ID:Cross-origin cue two');
        expect(attrs.get('data-mars-translated')).toBe('true');

        await restoreSubtitle();
        expect(cue1.text).toBe('Cross-origin cue one');
        expect(cue2.text).toBe('Cross-origin cue two');
        expect(attrs.get('data-mars-translated')).toBe('restored');
      },
    );
  });

  it('createGenericCaptionObserver attaches zero observers when OFF, translates custom overlays on ON, detects via scanVideoInfo, and restores on OFF', async () => {
    vi.useFakeTimers();

    const observedTargets: unknown[] = [];
    let disconnectedCount = 0;

    const vjsLeaf = {
      tagName: 'DIV',
      textContent: 'Welcome to Video.js captions',
      children: [],
      dataset: {} as Record<string, string>,
      matches: () => false,
    };
    const vjsContainer = {
      tagName: 'DIV',
      textContent: 'Welcome to Video.js captions',
      children: [vjsLeaf],
      parentElement: { id: 'player-wrap' },
      matches: (sel: string) => sel.includes('.vjs-text-track-display'),
    };
    const udemyCue = {
      tagName: 'SPAN',
      textContent: 'Cached Udemy line',
      children: [],
      dataset: {} as Record<string, string>,
      parentElement: { id: 'udemy-player' },
      matches: (sel: string) => sel.includes('[data-purpose="captions-cue-text"]'),
    };

    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          const results = items.map((it) => {
            const translated = 'Selamat datang di teks Video.js';
            options?.onItem?.({ id: it.id, translated_text: translated });
            return { id: it.id, translated_text: translated };
          });
          return { results, model: 'qwen3:4b', translation_profile: 'prof-gen' };
        },
      ),
    };

    let enabledFlag = false;

    await withGlobals(
      {
        window: { addEventListener() {}, removeEventListener() {} },
        location: { hostname: 'www.udemy.com', href: 'https://www.udemy.com/course/ai/' },
        document: {
          documentElement: { id: 'html' },
          body: { id: 'body' },
          querySelector: (sel: string) => {
            if (sel.includes('.vjs-text-track-display')) return vjsContainer;
            return null;
          },
          querySelectorAll: (sel: string) => {
            if (sel.includes('.vjs-text-track-display')) return [vjsContainer, udemyCue];
            if (sel === '[data-mars-generic-caption="1"]') {
              return [vjsLeaf, udemyCue].filter((el) => el.dataset.marsGenericCaption === '1');
            }
            return [];
          },
        },
        MutationObserver: class {
          observe(target: unknown) {
            observedTargets.push(target);
          }
          disconnect() {
            disconnectedCount += 1;
          }
        },
      },
      async () => {
        // 1. detectGenericDomCaptions & scanVideoInfo detect custom overlays before enabling
        expect(detectGenericDomCaptions()).toEqual({ active: true, visibleSegments: 2 });
        const info = scanVideoInfo();
        expect(info.subtitleDetected).toBe(true);
        expect(info.isVideoPage).toBe(true);
        expect(info.subtitleLoadMethod).toBe('dom');

        // 2. Strictly gated: constructing observer while OFF attaches ZERO MutationObservers
        const observer = createGenericCaptionObserver({
          callbacks: {
            apiClient: streamApi,
            lookupLocalCache: (text) =>
              text === 'Cached Udemy line' ? 'Baris Udemy dari cache' : null,
          },
          isSubtitleEnabled: () => enabledFlag,
        });
        expect(observedTargets).toHaveLength(0);
        expect(streamApi.translateBatchStream).not.toHaveBeenCalled();

        // 3. Enable -> observes scoped player container, hits local cache in 0ms, streams uncached via WS
        enabledFlag = true;
        observer.setEnabled(true);
        expect(observedTargets).toEqual([vjsContainer.parentElement]);
        expect(udemyCue.textContent).toBe('Baris Udemy dari cache');

        await vi.advanceTimersByTimeAsync(120);
        expect(streamApi.translateBatchStream).toHaveBeenCalledTimes(1);
        expect(vjsLeaf.textContent).toBe('Selamat datang di teks Video.js');
        expect(vjsLeaf.dataset.marsCaptionOrig).toBe('Welcome to Video.js captions');

        // 4. Disable -> disconnects observer and restores all original caption text
        enabledFlag = false;
        observer.setEnabled(false);
        expect(disconnectedCount).toBeGreaterThanOrEqual(1);
        expect(vjsLeaf.textContent).toBe('Welcome to Video.js captions');
        expect(udemyCue.textContent).toBe('Cached Udemy line');
        expect(vjsLeaf.dataset.marsCaptionOrig).toBeUndefined();

        observer.dispose();
      },
    );
  });

  it('preserves Request.credentials and Request.headers during passive YouTube fetch(new Request(...)) replay', async () => {
    vi.useFakeTimers();

    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const fetchCalls: Array<{ input: unknown; init?: RequestInit }> = [];
    const ytBody = JSON.stringify({
      events: [{ tStartMs: 0, dDurationMs: 2000, segs: [{ utf8: 'Request obj cue' }] }],
    });

    const mockWindow = {
      addEventListener(type: string, cb: (event: unknown) => void) {
        if (!eventListeners.has(type)) eventListeners.set(type, new Set());
        eventListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: (event: unknown) => void) {
        eventListeners.get(type)?.delete(cb);
      },
      dispatchEvent(ev: { type: string }) {
        for (const cb of Array.from(eventListeners.get(ev.type) ?? [])) cb(ev);
        return true;
      },
      postMessage(data: Record<string, unknown>) {
        for (const cb of Array.from(eventListeners.get('message') ?? [])) {
          cb({ source: mockWindow, data });
        }
      },
      fetch: vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        fetchCalls.push({ input, init });
        return new Response(ytBody, { status: 200 });
      }),
    } as unknown as MarsInterceptorWindow;

    class MockXHR {
      open() {}
      setRequestHeader() {}
      send() {}
      abort() {}
      addEventListener() {}
      removeEventListener() {}
    }

    const mockDocument = {
      currentScript: null,
      documentElement: {
        setAttribute: (k: string, v: string) => rootAttrs.set(k, v),
        getAttribute: (k: string) => rootAttrs.get(k) ?? null,
        hasAttribute: (k: string) => rootAttrs.has(k),
        removeAttribute: (k: string) => rootAttrs.delete(k),
      },
    };

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: {
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=REQ_OBJ_1',
        },
        XMLHttpRequest: MockXHR,
      },
      async () => {
        installSubtitleInterceptor();
        const token = 'req-obj-token-123';
        mockDocument.documentElement.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, token);
        mockWindow.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));

        const req = new Request(
          'https://www.youtube.com/api/timedtext?v=REQ_OBJ_1&lang=en&fmt=json3',
          {
            credentials: 'include',
            headers: { 'X-YouTube-Client-Name': '1' },
          },
        );
        await mockWindow.fetch(req);
        expect(fetchCalls).toHaveLength(1);

        mockWindow.postMessage(
          { type: 'MARS_SET_SUBTITLE_ENABLED', enabled: true, token },
          '*',
        );
        await vi.advanceTimersByTimeAsync(20);

        expect(fetchCalls).toHaveLength(2);
        expect(fetchCalls[1]?.init?.credentials).toBe('include');
        expect(fetchCalls[1]?.init?.headers).toEqual({ 'x-youtube-client-name': '1' });
      },
    );
  });
});
