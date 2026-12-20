import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  extractTimedtextVideoId,
  getSubtitleType,
  isIndonesianSubtitleUrl,
  isValidYouTubePayload,
  isValidYouTubeXmlPayload,
  resolveValidatedSubtitleFormat,
  stripYouTubeXssiPrefix,
} from '~/lib/content/subtitle_matcher';
import {
  INTERCEPTOR_ACK_ATTR,
  INTERCEPTOR_INIT_EVENT,
  INTERCEPTOR_INIT_TOKEN_ATTR,
  installSubtitleInterceptor,
  type MarsInterceptorWindow,
} from '~/lib/content/subtitle/interceptor_core';
import {
  createYouTubeCaptionObserver,
  detectYouTubeDomCaptions,
  didLastTranslateAbort,
  dismissSubtitleToast,
  extractYouTubeVideoId,
  getActiveVideoElement,
  getSessionToken,
  initSubtitleTranslator,
  orderItemsByPlaybackTime,
  parseVTT,
  parseYouTube,
  parseYouTubeXml,
  processTrackElement,
  reconstructYouTube,
  reconstructYouTubeXml,
  restoreSubtitle,
  scanVideoInfo,
  setupTrackInterceptor,
  translateSubtitleChunks,
} from '~/lib/content/subtitle_translator';
import type { TranslateStreamOptions } from '~/utils/types';
import { MESSAGE_TYPES } from '~/utils/message_types';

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

describe('YouTube subtitle detection, interception, and live DOM fallback', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    dismissSubtitleToast(true);
  });

  it('handles YouTube XSSI prefix, undefined utf8 segments, VTT, and srv3/srv1 XML formats', () => {
    const xssiJson3 = `)]}'\n{"events":[{"tStartMs":1000,"dDurationMs":3000,"segs":[{"utf8":"I designed","pPenId":2},{"utf8":" this robot arm","tOffsetMs":250},{"tOffsetMs":500}]}]}`;

    expect(getSubtitleType('/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3')).toBe('youtube');
    expect(stripYouTubeXssiPrefix(xssiJson3).startsWith('{')).toBe(true);
    expect(isValidYouTubePayload(xssiJson3)).toBe(true);
    expect(resolveValidatedSubtitleFormat('youtube', xssiJson3)).toBe('youtube');

    const parsedJson = parseYouTube(xssiJson3);
    expect(parsedJson.items).toEqual([
      { id: 'yt_0', text: 'I designed this robot arm', startMs: 1000, endMs: 4000 },
    ]);

    const reconstructedJson = JSON.parse(
      reconstructYouTube(parsedJson.data, { yt_0: 'Saya merancang lengan robot ini' }),
    ) as { events: Array<{ segs: Array<{ utf8: string; pPenId?: number; tOffsetMs?: number }> }> };
    expect(reconstructedJson.events[0]?.segs).toEqual([
      { utf8: 'Saya merancang lengan robot ini', pPenId: 2 },
    ]);

    // VTT returned from /api/timedtext (HH:MM:SS.mmm and MM:SS.mmm timestamps)
    const vttFromYt =
      'WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello YouTube\n\n01:02.500 --> 01:05.000\nSecond cue';
    expect(resolveValidatedSubtitleFormat('youtube', vttFromYt)).toBe('vtt');
    expect(parseVTT(vttFromYt).items).toEqual([
      { id: 'vtt_0', text: 'Hello YouTube', startMs: 1000, endMs: 3000 },
      { id: 'vtt_1', text: 'Second cue', startMs: 62500, endMs: 65000 },
    ]);

    // srv3 XML (<timedtext><p><s>...</s></p></timedtext>)
    const srv3Xml =
      '<?xml version="1.0" encoding="utf-8" ?><timedtext format="3"><body><p t="1000" d="2500"><s>I built </s><s t="200">a &amp; b</s></p><p t="4000" d="1000">Second &lt;cue&gt;</p></body></timedtext>';
    expect(isValidYouTubeXmlPayload(srv3Xml)).toBe(true);
    expect(resolveValidatedSubtitleFormat('youtube', srv3Xml)).toBe('youtube-xml');

    const parsedXml = parseYouTubeXml(srv3Xml);
    expect(parsedXml.items).toEqual([
      { id: 'ytx_0', text: 'I built a & b', startMs: 1000, endMs: 3500 },
      { id: 'ytx_1', text: 'Second <cue>', startMs: 4000, endMs: 5000 },
    ]);

    const reconstructedXml = reconstructYouTubeXml(parsedXml, {
      ytx_0: 'Saya membuat a & b',
      ytx_1: 'Baris <kedua>',
    });
    expect(reconstructedXml).toContain('<p t="1000" d="2500">Saya membuat a &amp; b</p>');
    expect(reconstructedXml).toContain('<p t="4000" d="1000">Baris &lt;kedua&gt;</p>');

    // srv1 XML (<transcript><text>...</text></transcript>)
    const srv1Xml = '<transcript><text start="1.2" dur="2.0">Hello &quot;world&quot;</text></transcript>';
    expect(isValidYouTubeXmlPayload(srv1Xml)).toBe(true);
    expect(parseYouTubeXml(srv1Xml).items).toEqual([
      { id: 'ytx_0', text: 'Hello "world"', startMs: 1200, endMs: 3200 },
    ]);
  });

  it('extracts YouTube video IDs across watch, shorts, embed, live, and youtu.be URLs', () => {
    expect(extractYouTubeVideoId('https://www.youtube.com/watch?v=70KUASCjjFY&t=12s')).toBe(
      '70KUASCjjFY',
    );
    expect(extractYouTubeVideoId('https://www.youtube.com/shorts/abc123XYZ')).toBe('abc123XYZ');
    expect(extractYouTubeVideoId('https://www.youtube.com/embed/emb999')).toBe('emb999');
    expect(extractYouTubeVideoId('https://www.youtube.com/live/live777')).toBe('live777');
    expect(extractYouTubeVideoId('https://youtu.be/shortId42')).toBe('shortId42');
    expect(extractYouTubeVideoId('https://example.com/watch?v=nope')).toBeNull();
  });

  it('MAIN-world interceptor handshakes synchronously and taps YouTube XHR/fetch non-blockingly via MARS_STREAM_SUBTITLE', async () => {
    vi.useFakeTimers();

    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];
    const fetchCalls: Array<{ url: string; init?: RequestInit }> = [];
    const origXhrSendCalls: unknown[] = [];

    const originalJsonBody = JSON.stringify({
      events: [{ tStartMs: 1000, dDurationMs: 2000, segs: [{ utf8: 'Hello YouTube XHR' }] }],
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
        for (const cb of Array.from(eventListeners.get(ev.type) ?? [])) {
          cb(ev);
        }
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
        return new Response(originalJsonBody, {
          status: 200,
          statusText: 'OK',
          headers: { 'content-type': 'application/json' },
        });
      }),
    } as unknown as MarsInterceptorWindow;

    class MockXMLHttpRequest {
      readyState = 0;
      status = 0;
      statusText = '';
      responseType: XMLHttpRequestResponseType = '';
      response: unknown = null;
      responseText = '';
      withCredentials = false;
      listeners = new Map<string, Set<() => void>>();

      addEventListener(type: string, cb: () => void) {
        if (!this.listeners.has(type)) this.listeners.set(type, new Set());
        this.listeners.get(type)!.add(cb);
      }
      removeEventListener(type: string, cb: () => void) {
        this.listeners.get(type)?.delete(cb);
      }
      open(_method: string, _url: string | URL) {
        this.readyState = 1;
      }
      setRequestHeader(_name: string, _value: string) {}
      send(body?: unknown) {
        origXhrSendCalls.push(body);
      }
      abort() {}
      triggerLoad() {
        this.readyState = 4;
        this.status = 200;
        for (const cb of Array.from(this.listeners.get('load') ?? [])) {
          cb();
        }
      }
    }

    const mockDocument = {
      currentScript: null,
      documentElement: {
        setAttribute(k: string, v: string) {
          rootAttrs.set(k, v);
        },
        getAttribute(k: string) {
          return rootAttrs.get(k) ?? null;
        },
        hasAttribute(k: string) {
          return rootAttrs.has(k);
        },
        removeAttribute(k: string) {
          rootAttrs.delete(k);
        },
      },
    };

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: { hostname: 'www.youtube.com', href: 'https://www.youtube.com/watch?v=70KUASCjjFY' },
        XMLHttpRequest: MockXMLHttpRequest,
      },
      async () => {
        installSubtitleInterceptor();

        // Simulate ISOLATED world synchronous handshake
        const token = 'test-session-token-123456';
        mockDocument.documentElement.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, token);
        mockWindow.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));

        expect(mockDocument.documentElement.getAttribute(INTERCEPTOR_ACK_ATTR)).toBe('1');
        expect(mockDocument.documentElement.hasAttribute(INTERCEPTOR_INIT_TOKEN_ATTR)).toBe(false);
        expect(postedMessages).toContainEqual({
          type: 'MARS_INTERCEPTOR_READY',
          platform: 'youtube',
          token,
        });

        // Second handshake attempt with forged token must be ignored
        mockDocument.documentElement.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, 'forged-token');
        mockWindow.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));

        // Default OFF: XHR passes through untouched without posting stream messages
        const defaultOffXhr = new MockXMLHttpRequest();
        defaultOffXhr.open(
          'GET',
          'https://www.youtube.com/api/timedtext?v=OTHER_OFF_VIDEO&lang=en&fmt=json3',
        );
        defaultOffXhr.send();
        defaultOffXhr.responseText = originalJsonBody;
        defaultOffXhr.triggerLoad();
        expect(origXhrSendCalls).toHaveLength(1);
        expect(fetchCalls).toHaveLength(0);
        expect(postedMessages.filter((m) => m.type === 'MARS_STREAM_SUBTITLE')).toHaveLength(0);
        origXhrSendCalls.length = 0;

        // Opt-in for this tab via authenticated MARS_SET_SUBTITLE_ENABLED
        mockWindow.postMessage(
          { type: 'MARS_SET_SUBTITLE_ENABLED', enabled: true, token },
          '*',
        );

        // 1. Non-blocking YouTube XHR (arraybuffer): calls originalXHRSend immediately, never blocks or hijacks properties
        const xhr = new MockXMLHttpRequest();
        xhr.open('GET', 'https://www.youtube.com/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3');
        xhr.withCredentials = true;
        xhr.responseType = 'arraybuffer';
        xhr.setRequestHeader('X-YouTube-Client-Name', '1');
        xhr.send();

        // Sent immediately without calling window.fetch
        expect(origXhrSendCalls).toHaveLength(1);
        expect(fetchCalls).toHaveLength(0);

        // When YouTube's XHR finishes loading, interceptor emits MARS_STREAM_SUBTITLE asynchronously
        xhr.response = new TextEncoder().encode(originalJsonBody).buffer;
        xhr.triggerLoad();
        await vi.advanceTimersByTimeAsync(10);

        const xhrStreamMsg = postedMessages.find(
          (m) => m.type === 'MARS_STREAM_SUBTITLE' && m.loadMethod === 'xhr',
        );
        expect(xhrStreamMsg).toMatchObject({
          type: 'MARS_STREAM_SUBTITLE',
          url: 'https://www.youtube.com/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3',
          content: originalJsonBody,
          subtitleType: 'youtube',
          loadMethod: 'xhr',
          videoId: '70KUASCjjFY',
          token,
        });
        expect(postedMessages.filter((m) => m.type === 'MARS_TRANSLATE_SUBTITLE')).toHaveLength(0);

        // Duplicate XHR for the same URL in same epoch does not re-post MARS_STREAM_SUBTITLE
        const dupXhr = new MockXMLHttpRequest();
        dupXhr.open('GET', 'https://www.youtube.com/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3');
        dupXhr.send();
        dupXhr.responseText = originalJsonBody;
        dupXhr.triggerLoad();
        await vi.advanceTimersByTimeAsync(10);
        expect(
          postedMessages.filter((m) => m.type === 'MARS_STREAM_SUBTITLE' && m.loadMethod === 'xhr'),
        ).toHaveLength(1);

        // 2. Non-blocking YouTube fetch: returns original Response immediately (0ms blocking) and posts MARS_STREAM_SUBTITLE
        const fetchRes = await mockWindow.fetch(
          '/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3&fetch=1',
        );
        // Body resolves immediately to original response without waiting for backend translation
        expect(await fetchRes.text()).toBe(originalJsonBody);
        await vi.advanceTimersByTimeAsync(10);

        const fetchStreamMsg = postedMessages.find(
          (m) => m.type === 'MARS_STREAM_SUBTITLE' && m.loadMethod === 'fetch',
        );
        expect(fetchStreamMsg).toMatchObject({
          type: 'MARS_STREAM_SUBTITLE',
          url: '/api/timedtext?v=70KUASCjjFY&lang=en&fmt=json3&fetch=1',
          content: originalJsonBody,
          subtitleType: 'youtube',
          loadMethod: 'fetch',
          videoId: '70KUASCjjFY',
          token,
        });
      },
    );
  });

  it('completes order-independent token handshake even when ISOLATED content script runs before MAIN-world interceptor', async () => {
    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];

    const mockWindow = {
      addEventListener(type: string, cb: (event: unknown) => void) {
        if (!eventListeners.has(type)) eventListeners.set(type, new Set());
        eventListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: (event: unknown) => void) {
        eventListeners.get(type)?.delete(cb);
      },
      dispatchEvent(ev: { type: string }) {
        for (const cb of Array.from(eventListeners.get(ev.type) ?? [])) {
          cb(ev);
        }
        return true;
      },
      postMessage(data: Record<string, unknown>) {
        postedMessages.push(data);
        for (const cb of Array.from(eventListeners.get('message') ?? [])) {
          cb({ source: mockWindow, data });
        }
      },
      fetch: vi.fn(),
    } as unknown as MarsInterceptorWindow;

    class DummyXHR {
      open() {}
      send() {}
      abort() {}
      setRequestHeader() {}
    }

    const mockDocument = {
      currentScript: null,
      getElementById: () => null,
      querySelector: () => null,
      querySelectorAll: () => [],
      documentElement: {
        setAttribute(k: string, v: string) {
          rootAttrs.set(k, v);
        },
        getAttribute(k: string) {
          return rootAttrs.get(k) ?? null;
        },
        hasAttribute(k: string) {
          return rootAttrs.has(k);
        },
        removeAttribute(k: string) {
          rootAttrs.delete(k);
        },
        appendChild: (n: unknown) => n,
      },
    };

    await withGlobals(
      {
        window: mockWindow,
        document: mockDocument,
        location: { hostname: 'www.youtube.com', href: 'https://www.youtube.com/watch?v=ORDER_TEST' },
        XMLHttpRequest: DummyXHR,
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      () => {
        // 1. ISOLATED world runs FIRST
        const cleanup = initSubtitleTranslator();
        try {
          expect(mockWindow._marsSubtitleInterceptorInjected).toBeUndefined();

          // 2. MAIN world runs SECOND synchronously at document_start
          installSubtitleInterceptor();

          expect(mockWindow._marsSubtitleInterceptorInjected).toBe(true);
          expect(postedMessages).toContainEqual({
            type: 'MARS_INTERCEPTOR_READY',
            platform: 'youtube',
            token: getSessionToken(),
          });
          expect(rootAttrs.has(INTERCEPTOR_INIT_TOKEN_ATTR)).toBe(false);
          expect(rootAttrs.has(INTERCEPTOR_ACK_ATTR)).toBe(false);
        } finally {
          cleanup();
        }
      },
    );
  });

  it('detects and translates live YouTube DOM captions (.ytp-caption-segment), respects network-translated guard, restores original text, and resets on SPA navigation', async () => {
    vi.useFakeTimers();

    const makeSegment = (initialText: string) => ({
      nodeType: 1,
      textContent: initialText,
      dataset: {} as Record<string, string>,
      parentElement: null as unknown,
      matches: (sel: string) => sel.includes('.ytp-caption-segment'),
      closest: (sel: string) => (sel.includes('.caption-window') ? {} : null),
      querySelector: () => null,
    });

    const seg1 = makeSegment('I designed and built this 3D printed robot arm');
    const segments = [seg1];
    let currentHref = 'https://www.youtube.com/watch?v=70KUASCjjFY';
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
        for (const cb of Array.from(windowListeners.get(ev.type) ?? [])) {
          cb(ev);
        }
        return true;
      },
      postMessage: vi.fn(),
    };

    const mockDocument = {
      getElementById: () => null,
      documentElement: {
        setAttribute() {},
        getAttribute: () => '1',
        removeAttribute() {},
        appendChild: (n: unknown) => n,
      },
      querySelector(sel: string) {
        if (sel.includes('.ytp-subtitles-button')) return {};
        if (sel.includes('.ytp-caption-window-container')) return {};
        return null;
      },
      querySelectorAll(sel: string) {
        if (sel === 'video') return [{}, {}];
        if (sel === 'track' || sel === 'track[data-mars-translated]') return [];
        if (sel.includes('.ytp-caption-segment')) {
          if (sel.includes('[data-mars-caption-orig]')) {
            return segments.filter((s) => Boolean(s.dataset.marsCaptionOrig));
          }
          return segments;
        }
        return [];
      },
    };

    const translateBatchMock = vi.fn(async (items: Array<{ id: string; text: string }>) => ({
      model: 'qwen3:4b',
      translation_profile: 'prof-yt',
      results: items.map((item) => ({
        id: item.id,
        translated_text: 'Saya merancang dan membuat lengan robot cetak 3D ini',
      })),
    }));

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
          apiClient: { translateBatch: translateBatchMock },
          isAutoTranslateAllowed: () => true,
        });

        try {
          // 1. Default OFF: CHECK_SUBTITLE_STATUS is read-only and does NOT translate DOM captions
          expect(detectYouTubeDomCaptions()).toEqual({
            active: true,
            visibleSegments: 1,
            ccButtonPressed: true,
          });

          const statusResponses: Array<Record<string, unknown>> = [];
          runtimeListener?.({ type: MESSAGE_TYPES.CHECK_SUBTITLE_STATUS }, {}, (res) => {
            statusResponses.push(res as Record<string, unknown>);
          });
          expect(statusResponses[0]).toMatchObject({
            platform: 'youtube',
            videoCount: 2,
            isVideoPage: true,
            subtitleEnabled: false,
            detected: true,
            subtitleDetected: true,
            subtitleFormat: 'youtube',
            subtitleLoadMethod: 'dom',
          });

          await vi.advanceTimersByTimeAsync(200);
          expect(translateBatchMock).not.toHaveBeenCalled();
          expect(seg1.textContent).toBe('I designed and built this 3D printed robot arm');

          // 2. Opt-in via SET_SUBTITLE_ENABLED immediately translates visible .ytp-caption-segment
          const enableResp: Array<Record<string, unknown>> = [];
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            (res) => {
              enableResp.push(res as Record<string, unknown>);
            },
          );
          expect(enableResp[0]).toMatchObject({
            ok: true,
            enabled: true,
            info: expect.objectContaining({ subtitleEnabled: true, isVideoPage: true }),
          });

          await vi.advanceTimersByTimeAsync(150);
          expect(translateBatchMock).toHaveBeenCalledTimes(1);
          expect(seg1.textContent).toBe('Saya merancang dan membuat lengan robot cetak 3D ini');
          expect(seg1.dataset.marsCaptionOrig).toBe(
            'I designed and built this 3D printed robot arm',
          );

          const afterInfo = scanVideoInfo();
          expect(afterInfo.subtitleDetected).toBe(true);
          expect(afterInfo.subtitleStatus).toBe('done');
          expect(afterInfo.subtitleLoadMethod).toBe('dom');

          // 3. Restore returns original English text and clears markers
          const restorePromise = restoreSubtitle();
          await vi.advanceTimersByTimeAsync(120);
          await restorePromise;
          expect(seg1.textContent).toBe('I designed and built this 3D printed robot arm');
          expect(seg1.dataset.marsCaptionOrig).toBeUndefined();

          // 4. Network-translated video guard prevents duplicate DOM translation
          const observer = createYouTubeCaptionObserver({
            callbacks: { apiClient: { translateBatch: translateBatchMock } },
            isNetworkTranslatedForVideo: (vid) => vid === '70KUASCjjFY',
          });
          observer.scanAndTranslate();
          await vi.advanceTimersByTimeAsync(150);
          expect(translateBatchMock).toHaveBeenCalledTimes(1);
          observer.dispose();

          // 5. SPA navigation (yt-navigate-finish to new video) resets per-video subtitle state
          const token = getSessionToken();
          const msgListeners = Array.from(windowListeners.get('message') ?? []);
          await msgListeners[0]?.({
            source: mockWindow,
            data: {
              type: 'MARS_STREAM_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=70KUASCjjFY&fmt=json3',
              content: JSON.stringify({
                events: [{ tStartMs: 1000, segs: [{ utf8: 'Original timedtext line' }] }],
              }),
              subtitleType: 'youtube',
              loadMethod: 'xhr',
              videoId: '70KUASCjjFY',
              token,
            },
          });
          expect((mockWindow.marsVideoInfo as Record<string, unknown>).subtitleLoadMethod).toBe('xhr');
          expect(mockWindow.marsNetworkTranslatedVideoId).toBeFalsy();

          currentHref = 'https://www.youtube.com/watch?v=NEXT_VIDEO_99';
          mockWindow.dispatchEvent(new Event('yt-navigate-finish'));
          expect(mockWindow.marsNetworkTranslatedVideoId).toBeNull();
          expect((mockWindow.marsVideoInfo as Record<string, unknown>).subtitleLoadMethod).toBeNull();
        } finally {
          cleanup();
        }
      },
    );
  });

  it('blocks YouTube homepage/sidebar hover previews and Indonesian timedtext URLs even when enabled', async () => {
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=id')).toBe(true);
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=id-ID')).toBe(true);
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=en&tlang=id')).toBe(true);
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=en&tlang=id-ID')).toBe(true);
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=id&tlang=en')).toBe(false);
    expect(isIndonesianSubtitleUrl('/api/timedtext?v=abc&lang=en')).toBe(false);
    expect(extractTimedtextVideoId('/api/timedtext?v=SIDEBAR_99&lang=en')).toBe('SIDEBAR_99');

    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];
    const origXhrSends: number[] = [];
    let currentHref = 'https://www.youtube.com/';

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
      fetch: vi.fn(async () =>
        new Response(JSON.stringify({ events: [{ segs: [{ utf8: 'Hover preview' }] }] }), {
          status: 200,
        }),
      ),
    } as unknown as MarsInterceptorWindow;

    class MockXHR {
      responseType = '';
      withCredentials = false;
      open() {}
      setRequestHeader() {}
      send() {
        origXhrSends.push(1);
      }
      abort() {}
      dispatchEvent() {
        return true;
      }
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
          get hostname() {
            return 'www.youtube.com';
          },
          get href() {
            return currentHref;
          },
        },
        XMLHttpRequest: MockXHR,
      },
      async () => {
        installSubtitleInterceptor();
        const token = 'policy-token-123456';
        mockDocument.documentElement.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, token);
        mockWindow.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));
        mockWindow.postMessage(
          { type: 'MARS_SET_SUBTITLE_ENABLED', enabled: true, token },
          '*',
        );

        // 1. Homepage hover preview blocked even when enabled
        const homeXhr = new MockXHR() as unknown as XMLHttpRequest;
        homeXhr.open('GET', '/api/timedtext?v=HOVER_1&lang=en&fmt=json3', true);
        homeXhr.send();
        expect(origXhrSends).toHaveLength(1);

        // 2. On watch page: sidebar preview (v=OTHER) and Indonesian (lang=id, tlang=id) pass through
        currentHref = 'https://www.youtube.com/watch?v=CURRENT_1';
        for (const blockedUrl of [
          '/api/timedtext?v=OTHER_2&lang=en&fmt=json3',
          '/api/timedtext?v=CURRENT_1&lang=id&fmt=json3',
          '/api/timedtext?v=CURRENT_1&lang=en&tlang=id&fmt=json3',
        ]) {
          const xhr = new MockXHR() as unknown as XMLHttpRequest;
          xhr.open('GET', blockedUrl, true);
          xhr.send();
        }
        expect(origXhrSends).toHaveLength(4);
        expect(
          postedMessages.filter((m) => m.type === 'MARS_TRANSLATE_SUBTITLE'),
        ).toHaveLength(0);
      },
    );
  });

  it('rejects SET_SUBTITLE_ENABLED on YouTube homepage, skips <track> when disabled, and aborts active translation on disable or nav to homepage', async () => {
    vi.useFakeTimers();

    // 1. setupTrackInterceptor does not fetch <track> when isSubtitleEnabled() is false
    const fetchSpy = vi.fn();
    await withGlobals(
      {
        fetch: fetchSpy,
        document: {
          documentElement: {},
          querySelectorAll: (sel: string) =>
            sel === 'track'
              ? [{ kind: 'subtitles', getAttribute: () => 'https://cdn.example.com/en.vtt' }]
              : [],
          getElementsByTagName: () => ({ length: 1 }),
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      () => {
        const obs = setupTrackInterceptor({}, () => false);
        expect(fetchSpy).not.toHaveBeenCalled();
        obs?.disconnect();
      },
    );

    // 2. translateSubtitleChunks stops cleanly on AbortSignal without showing offline error toast
    const abortController = new AbortController();
    const seenSignals: Array<AbortSignal | undefined> = [];
    const items = Array.from({ length: 25 }, (_, i) => ({ id: `c_${i}`, text: `Cue ${i}` }));
    const chunkApi = {
      translateBatch: vi.fn(
        async (
          chunk: Array<{ id: string; text: string }>,
          _mode?: string,
          signal?: AbortSignal,
        ) => {
          seenSignals.push(signal);
          abortController.abort();
          return {
            results: chunk.map((c) => ({ id: c.id, translated_text: `ID:${c.text}` })),
          };
        },
      ),
    };
    const abortedMap = await translateSubtitleChunks(
      items,
      'https://www.youtube.com/api/timedtext?v=ABORT_1',
      { apiClient: chunkApi },
      undefined,
      abortController.signal,
    );
    expect(didLastTranslateAbort()).toBe(true);
    expect(chunkApi.translateBatch).toHaveBeenCalledTimes(1);
    expect(seenSignals[0]?.aborted).toBe(true);
    expect(abortedMap.c_24).toBe('Cue 24');

    // 3. SET_SUBTITLE_ENABLED on homepage returns ok:false, and yt-navigate-finish to homepage aborts in-flight translation & syncs MAIN world false
    let currentHref = 'https://www.youtube.com/';
    const windowListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];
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
      postMessage(data: Record<string, unknown>) {
        postedMessages.push(data);
      },
    };

    let capturedSignal: AbortSignal | undefined;
    const hangingApi = {
      translateBatch: vi.fn(
        (_items: unknown, _mode?: string, signal?: AbortSignal) =>
          new Promise<never>((_resolve, reject) => {
            capturedSignal = signal;
            signal?.addEventListener('abort', () => {
              const err = new Error('Aborted');
              err.name = 'AbortError';
              reject(err);
            });
          }),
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
        location: {
          get hostname() {
            return 'www.youtube.com';
          },
          get href() {
            return currentHref;
          },
        },
        document: {
          getElementById: () => null,
          querySelector: () => null,
          querySelectorAll: () => [],
          documentElement: {
            setAttribute() {},
            getAttribute: () => '1',
            removeAttribute() {},
            appendChild: (n: unknown) => n,
          },
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const cleanup = initSubtitleTranslator({
          apiClient: hangingApi,
          isAutoTranslateAllowed: () => true,
        });
        try {
          const homeResp: Array<Record<string, unknown>> = [];
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            (res) => homeResp.push(res as Record<string, unknown>),
          );
          expect(homeResp[0]).toMatchObject({ ok: false, enabled: false });

          // Navigate to watch page and enable
          currentHref = 'https://www.youtube.com/watch?v=ACTIVE_VIDEO';
          mockWindow.dispatchEvent(new Event('yt-navigate-finish'));

          const watchResp: Array<Record<string, unknown>> = [];
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            (res) => watchResp.push(res as Record<string, unknown>),
          );
          expect(watchResp[0]).toMatchObject({ ok: true, enabled: true });

          // Start an in-flight timedtext translation
          const msgListener = Array.from(windowListeners.get('message') ?? [])[0];
          const inFlightPromise = msgListener?.({
            source: mockWindow,
            data: {
              type: 'MARS_TRANSLATE_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=ACTIVE_VIDEO&lang=en&fmt=json3',
              content: JSON.stringify({
                events: [{ segs: [{ utf8: 'Long video cue' }] }],
              }),
              subtitleType: 'youtube',
              loadMethod: 'xhr',
              token: getSessionToken(),
            },
          });

          await vi.advanceTimersByTimeAsync(10);
          expect(capturedSignal?.aborted).toBe(false);

          // Navigate back to homepage -> must abort in-flight request & sync MAIN world false
          currentHref = 'https://www.youtube.com/';
          mockWindow.dispatchEvent(new Event('yt-navigate-finish'));
          await inFlightPromise;

          expect(capturedSignal?.aborted).toBe(true);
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

  it('scopes YouTube caption MutationObserver to #movie_player instead of document.documentElement', async () => {
    const observedTargets: unknown[] = [];
    const playerEl = { id: 'movie_player', nodeType: 1 };

    await withGlobals(
      {
        window: { addEventListener() {}, removeEventListener() {} },
        document: {
          documentElement: { id: 'html' },
          body: { id: 'body' },
          querySelector: (sel: string) => (sel.includes('#movie_player') ? playerEl : null),
          querySelectorAll: () => [],
        },
        location: {
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=SCOPED_1',
        },
        MutationObserver: class {
          observe(target: unknown) {
            observedTargets.push(target);
          }
          disconnect() {}
        },
      },
      () => {
        const controller = createYouTubeCaptionObserver();
        expect(observedTargets).toEqual([playerEl]);
        controller.dispose();
      },
    );
  });

  it('clears MAIN-world passthrough on immediate disable -> re-enable and translates YouTube DOM captions even when page Auto-Translate is OFF', async () => {
    vi.useFakeTimers();

    const rootAttrs = new Map<string, string>();
    const eventListeners = new Map<string, Set<(event: unknown) => void>>();
    const postedMessages: Array<Record<string, unknown>> = [];

    const seg = {
      nodeType: 1,
      textContent: 'Manual opt-in works even when page auto-translate is off',
      dataset: {} as Record<string, string>,
      parentElement: null as unknown,
      matches: (sel: string) => sel.includes('.ytp-caption-segment'),
      closest: (sel: string) => (sel.includes('.caption-window') ? {} : null),
      querySelector: () => null,
    };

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
      fetch: vi.fn(async () =>
        new Response(
          JSON.stringify({ events: [{ tStartMs: 0, segs: [{ utf8: 'Re-enabled XHR line' }] }] }),
          { status: 200 },
        ),
      ),
    } as unknown as MarsInterceptorWindow & Record<string, unknown>;

    class MockXHR {
      status = 200;
      responseType = '';
      responseText = '';
      withCredentials = false;
      listeners = new Map<string, Set<() => void>>();
      addEventListener(type: string, cb: () => void) {
        if (!this.listeners.has(type)) this.listeners.set(type, new Set());
        this.listeners.get(type)!.add(cb);
      }
      removeEventListener(type: string, cb: () => void) {
        this.listeners.get(type)?.delete(cb);
      }
      open() {}
      setRequestHeader() {}
      send() {}
      abort() {}
      triggerLoad() {
        for (const cb of Array.from(this.listeners.get('load') ?? [])) cb();
      }
    }

    const mockDocument = {
      currentScript: null,
      getElementById: () => null,
      querySelector: (sel: string) => (sel.includes('.ytp-caption-window-container') ? {} : null),
      querySelectorAll: (sel: string) => {
        if (sel.includes('.ytp-caption-segment')) {
          if (sel.includes('[data-mars-caption-orig]')) {
            return seg.dataset.marsCaptionOrig ? [seg] : [];
          }
          return [seg];
        }
        return [];
      },
      documentElement: {
        setAttribute: (k: string, v: string) => rootAttrs.set(k, v),
        getAttribute: (k: string) => rootAttrs.get(k) ?? null,
        hasAttribute: (k: string) => rootAttrs.has(k),
        removeAttribute: (k: string) => rootAttrs.delete(k),
        appendChild: (n: unknown) => n,
      },
    };

    const translateBatchMock = vi.fn(async (items: Array<{ id: string; text: string }>) => ({
      model: 'qwen3:4b',
      translation_profile: 'prof-1',
      results: items.map((item) => ({
        id: item.id,
        translated_text: `ID:${item.text}`,
      })),
    }));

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
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=REENABLE_1',
        },
        XMLHttpRequest: MockXHR,
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        installSubtitleInterceptor();
        const cleanup = initSubtitleTranslator({
          apiClient: { translateBatch: translateBatchMock },
          isAutoTranslateAllowed: () => false,
        });

        try {
          // Disable (triggers 15s passthrough + 100ms async restoreSubtitle), then immediately re-enable within 20ms
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: false },
            {},
            vi.fn(),
          );
          await vi.advanceTimersByTimeAsync(20);

          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );

          // Wait past restoreSubtitle's 100ms delay + DOM caption debounce
          await vi.advanceTimersByTimeAsync(200);

          // Stale disable must NOT clobber re-enabled state or leave passthrough active
          expect(mockWindow._marsSubtitleTranslationEnabled).toBe(true);
          expect(mockWindow._marsSubtitlePassthrough).toBe(false);
          expect(mockWindow.marsSubtitleEnabled).toBe(true);
          expect(mockWindow.marsSubtitlePassthroughUntil).toBe(0);

          // Explicit opt-in MUST translate DOM captions even though isAutoTranslateAllowed() is false
          expect(seg.textContent).toBe(
            'ID:Manual opt-in works even when page auto-translate is off',
          );

          // And MAIN-world XHR non-blocking tap must work immediately (not blocked by 15s passthrough)
          const xhr = new MockXHR() as unknown as XMLHttpRequest & {
            responseText: string;
            triggerLoad: () => void;
          };
          xhr.open('GET', '/api/timedtext?v=REENABLE_1&lang=en&fmt=json3', true);
          xhr.send();
          xhr.responseText = JSON.stringify({
            events: [{ tStartMs: 0, segs: [{ utf8: 'Re-enabled XHR line' }] }],
          });
          xhr.triggerLoad();
          await vi.advanceTimersByTimeAsync(20);
          expect(postedMessages).toContainEqual(
            expect.objectContaining({
              type: 'MARS_STREAM_SUBTITLE',
              url: '/api/timedtext?v=REENABLE_1&lang=en&fmt=json3',
              loadMethod: 'xhr',
            }),
          );
        } finally {
          cleanup();
        }
      },
    );
  });

  it('orderItemsByPlaybackTime orders from currentTimeMs - 5000 forward then wraps earlier cues, and getActiveVideoElement prefers playing/largest video', async () => {
    const items = [
      { id: 'c0', text: 'Zero', startMs: 0 },
      { id: 'c1', text: 'Ten', startMs: 10000 },
      { id: 'c2', text: 'Twenty', startMs: 20000 },
      { id: 'c3', text: 'Thirty', startMs: 30000 },
      { id: 'c4', text: 'Forty', startMs: 40000 },
    ];

    // At 25000ms with default 5000ms lookbehind -> threshold = 20000ms
    const ordered = orderItemsByPlaybackTime(items, 25000);
    expect(ordered.map((it) => it.id)).toEqual(['c2', 'c3', 'c4', 'c0', 'c1']);

    // Items without startMs preserve natural order
    const untimed = [
      { id: 'u1', text: 'One' },
      { id: 'u2', text: 'Two' },
    ];
    expect(orderItemsByPlaybackTime(untimed, 25000).map((it) => it.id)).toEqual(['u1', 'u2']);

    // getActiveVideoElement prefers playing visible video
    const pausedVideo = {
      paused: true,
      ended: false,
      readyState: 4,
      currentTime: 0,
      duration: 100,
      getBoundingClientRect: () => ({ width: 800, height: 450 }),
    };
    const playingVideo = {
      paused: false,
      ended: false,
      readyState: 4,
      currentTime: 12,
      duration: 100,
      getBoundingClientRect: () => ({ width: 640, height: 360 }),
    };
    await withGlobals(
      {
        document: {
          querySelectorAll: (sel: string) =>
            sel === 'video' ? [pausedVideo, playingVideo] : [],
        },
      },
      () => {
        expect(getActiveVideoElement()).toBe(playingVideo);
      },
    );
  });

  it('translateSubtitleChunks streams via translateBatchStream (microBatchSize: 5), strips startMs, fires onItemTranslated before 100%, and updates visible .ytp-caption-segment immediately', async () => {
    const seg1 = {
      nodeType: 1,
      textContent: 'Hello\nworld',
      dataset: {} as Record<string, string>,
      matches: (sel: string) => sel.includes('.ytp-caption-segment'),
      closest: () => null,
    };

    const capturedPayloads: Array<Array<Record<string, unknown>>> = [];
    const capturedMicroBatchSizes: Array<number | undefined> = [];
    const eventsBeforeResolve: string[] = [];
    let releaseStream!: () => void;

    const streamingApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          capturedPayloads.push(items.map((it) => ({ ...it })));
          capturedMicroBatchSizes.push(options?.microBatchSize);

          options?.onProfile?.('prof-ws', 'qwen3:4b');
          // Emit ONLY first item before resolving batch_done!
          options?.onItem?.({
            id: items[0]!.id,
            translated_text: 'Halo dunia',
            model: 'qwen3:4b',
            translation_profile: 'prof-ws',
          });

          await new Promise<void>((resolve) => {
            releaseStream = resolve;
          });

          options?.onItem?.({
            id: items[1]!.id,
            translated_text: 'Baris kedua',
            model: 'qwen3:4b',
            translation_profile: 'prof-ws',
          });

          return {
            results: [
              { id: items[0]!.id, translated_text: 'Halo dunia' },
              { id: items[1]!.id, translated_text: 'Baris kedua' },
            ],
            model: 'qwen3:4b',
            translation_profile: 'prof-ws',
          };
        },
      ),
    };

    await withGlobals(
      {
        window: { addEventListener() {}, removeEventListener() {} },
        document: {
          documentElement: { appendChild: (n: unknown) => n },
          querySelector: () => null,
          querySelectorAll: (sel: string) =>
            sel.includes('.ytp-caption-segment') ? [seg1] : [],
        },
        location: {
          hostname: 'www.youtube.com',
          href: 'https://www.youtube.com/watch?v=STREAM_UI',
        },
        MutationObserver: class {
          observe() {}
          disconnect() {}
        },
      },
      async () => {
        const observer = createYouTubeCaptionObserver({
          callbacks: { apiClient: streamingApi },
        });
        try {
          const items = [
            { id: 'yt_0', text: 'Hello world', startMs: 1000 },
            { id: 'yt_1', text: 'Second line', startMs: 3000 },
          ];

          const streamPromise = translateSubtitleChunks(
            items,
            'https://www.youtube.com/api/timedtext?v=STREAM_UI',
            { apiClient: streamingApi },
            undefined,
            undefined,
            {
              microBatchSize: 5,
              onItemTranslated: (item, translatedText) => {
                eventsBeforeResolve.push(`${item.id}:${translatedText}`);
                observer.ingestStreamTranslation(item.text, translatedText);
              },
            },
          );

          // Before stream resolves (at 50%, NOT 100%), first item must ALREADY be applied!
          expect(eventsBeforeResolve).toEqual(['yt_0:Halo dunia']);
          expect(seg1.textContent).toBe('Halo dunia');
          expect(seg1.dataset.marsCaptionOrig).toBe('Hello\nworld');
          expect(seg1.dataset.marsCaptionTranslated).toBe('Halo dunia');
          expect(capturedMicroBatchSizes).toEqual([5]);
          // startMs must be stripped from backend payload
          expect(capturedPayloads[0]).toEqual([
            { id: 'yt_0', text: 'Hello world' },
            { id: 'yt_1', text: 'Second line' },
          ]);

          // Scanning again must NOT double-translate an already-translated segment
          observer.scanAndTranslate();
          expect(streamingApi.translateBatch).not.toHaveBeenCalled();

          releaseStream();
          const map = await streamPromise;
          expect(map).toEqual({ yt_0: 'Halo dunia', yt_1: 'Baris kedua' });
          expect(streamingApi.translateBatchStream).toHaveBeenCalledTimes(1);
        } finally {
          observer.dispose();
        }
      },
    );
  });

  it('processTrackElement mutates live VTTCue.text progressively on onItem and restoreSubtitle restores original cue text', async () => {
    const vttContent = [
      'WEBVTT',
      '',
      '00:00:01.000 --> 00:00:03.000',
      'First live cue',
      '',
      '00:00:04.000 --> 00:00:06.000',
      'Second live cue',
    ].join('\n');

    const cue1 = { startTime: 1, endTime: 3, text: 'First live cue' } as unknown as TextTrackCue & {
      text: string;
    };
    const cue2 = { startTime: 4, endTime: 6, text: 'Second live cue' } as unknown as TextTrackCue & {
      text: string;
    };
    const liveCues = [cue1, cue2] as unknown as TextTrackCueList;

    const attrs = new Map<string, string>([['src', 'https://cdn.example.com/en.vtt']]);
    const mockTrack = {
      kind: 'subtitles',
      track: { cues: liveCues },
      getAttribute: (k: string) => attrs.get(k) ?? null,
      setAttribute: (k: string, v: string) => {
        attrs.set(k, v);
      },
      hasAttribute: (k: string) => attrs.has(k),
      removeAttribute: (k: string) => {
        attrs.delete(k);
      },
      closest: () => null,
    } as unknown as HTMLTrackElement;

    let releaseSecond!: () => void;
    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        async (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          options?.onItem?.({ id: items[0]!.id, translated_text: 'Cue langsung pertama' });
          await new Promise<void>((resolve) => {
            releaseSecond = resolve;
          });
          options?.onItem?.({ id: items[1]!.id, translated_text: 'Cue langsung kedua' });
          return {
            results: [
              { id: items[0]!.id, translated_text: 'Cue langsung pertama' },
              { id: items[1]!.id, translated_text: 'Cue langsung kedua' },
            ],
          };
        },
      ),
    };

    await withGlobals(
      {
        window: { postMessage: vi.fn() },
        location: { hostname: 'vimeo.com', href: 'https://vimeo.com/12345' },
        fetch: vi.fn(async () => new Response(vttContent, { status: 200 })),
        document: {
          documentElement: { appendChild: (n: unknown) => n },
          querySelector: () => null,
          querySelectorAll: (sel: string) =>
            sel === 'track[data-mars-translated]' ? [mockTrack] : [],
        },
      },
      async () => {
        const procPromise = processTrackElement(mockTrack, { apiClient: streamApi });

        await vi.waitFor(() => expect(cue1.text).toBe('Cue langsung pertama'));
        // Cue 2 is still original while stream is mid-flight
        expect(cue2.text).toBe('Second live cue');

        releaseSecond();
        await procPromise;

        expect(cue2.text).toBe('Cue langsung kedua');
        expect(attrs.get('data-mars-translated')).toBe('true');
        // No Blob URL swap was needed because live cues were mutated in-place
        expect(attrs.get('src')).toBe('https://cdn.example.com/en.vtt');
        expect(attrs.has('data-mars-blob-url')).toBe(false);

        await restoreSubtitle();
        expect(cue1.text).toBe('First live cue');
        expect(cue2.text).toBe('Second live cue');
        expect(attrs.get('data-mars-translated')).toBe('restored');
      },
    );
  });

  it('seeked event aborts current wave, re-prioritizes only remaining untranslated cues, and disable/nav cleans up seeked listener and aborts stream', async () => {
    vi.useFakeTimers();

    const videoListeners = new Map<string, Set<() => void>>();
    const mockVideo = {
      currentTime: 0,
      paused: false,
      ended: false,
      readyState: 4,
      duration: 120,
      getBoundingClientRect: () => ({ width: 800, height: 450 }),
      addEventListener(type: string, cb: () => void) {
        if (!videoListeners.has(type)) videoListeners.set(type, new Set());
        videoListeners.get(type)!.add(cb);
      },
      removeEventListener(type: string, cb: () => void) {
        videoListeners.get(type)?.delete(cb);
      },
      triggerSeeked() {
        for (const cb of Array.from(videoListeners.get('seeked') ?? [])) cb();
      },
    };

    const seg = {
      nodeType: 1,
      textContent: 'Cue at sixty',
      dataset: {} as Record<string, string>,
      matches: (sel: string) => sel.includes('.ytp-caption-segment'),
      closest: () => null,
    };

    let currentHref = 'https://www.youtube.com/watch?v=SEEK_VID';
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

    const wavesSent: Array<string[]> = [];
    const waveSignals: Array<AbortSignal | undefined> = [];
    let waveCallIndex = 0;

    const streamApi = {
      translateBatch: vi.fn(),
      translateBatchStream: vi.fn(
        (items: Array<{ id: string; text: string }>, options?: TranslateStreamOptions) => {
          const callNo = ++waveCallIndex;
          wavesSent.push(items.map((it) => it.id));
          waveSignals.push(options?.signal);

          if (callNo === 1) {
            // Wave 1 translates only the first cue (yt_0) then hangs until aborted by seeked
            options?.onItem?.({ id: items[0]!.id, translated_text: 'Cue nol' });
            return new Promise<never>((_resolve, reject) => {
              options?.signal?.addEventListener('abort', () => {
                const err = new Error('Aborted');
                err.name = 'AbortError';
                reject(err);
              });
            });
          }

          if (callNo === 2) {
            // Wave 2 (after seek to 60s) translates yt_2 immediately, then hangs until disabled
            options?.onItem?.({ id: items[0]!.id, translated_text: 'Cue di detik enam puluh' });
            return new Promise<never>((_resolve, reject) => {
              options?.signal?.addEventListener('abort', () => {
                const err = new Error('Aborted');
                err.name = 'AbortError';
                reject(err);
              });
            });
          }

          if (callNo === 3) {
            return new Promise<never>((_resolve, reject) => {
              options?.signal?.addEventListener('abort', () => {
                const err = new Error('Aborted');
                err.name = 'AbortError';
                reject(err);
              });
            });
          }

          return Promise.resolve({ results: [] });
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
        location: {
          get hostname() {
            return 'www.youtube.com';
          },
          get href() {
            return currentHref;
          },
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
          querySelectorAll: (sel: string) => {
            if (sel === 'video') return [mockVideo];
            if (sel.includes('.ytp-caption-segment')) {
              if (sel.includes('[data-mars-caption-orig]')) {
                return seg.dataset.marsCaptionOrig ? [seg] : [];
              }
              return [seg];
            }
            return [];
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
          const streamRunPromise = msgListener?.({
            source: mockWindow,
            data: {
              type: 'MARS_STREAM_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=SEEK_VID&lang=en&fmt=json3',
              content: JSON.stringify({
                events: [
                  { tStartMs: 0, segs: [{ utf8: 'Cue zero' }] },
                  { tStartMs: 10000, segs: [{ utf8: 'Cue ten' }] },
                  { tStartMs: 60000, segs: [{ utf8: 'Cue at sixty' }] },
                  { tStartMs: 70000, segs: [{ utf8: 'Cue seventy' }] },
                ],
              }),
              subtitleType: 'youtube',
              loadMethod: 'xhr',
              videoId: 'SEEK_VID',
              token: getSessionToken(),
            },
          });

          await vi.advanceTimersByTimeAsync(10);
          expect(wavesSent).toEqual([['yt_0', 'yt_1', 'yt_2', 'yt_3']]);
          expect(videoListeners.get('seeked')?.size ?? 0).toBeGreaterThanOrEqual(1);

          // Seek to 60s -> must abort wave 1 and re-prioritize ONLY remaining [yt_2, yt_3, yt_1] (NOT yt_0!)
          mockVideo.currentTime = 60;
          mockVideo.triggerSeeked();
          await vi.advanceTimersByTimeAsync(200);

          expect(waveSignals[0]?.aborted).toBe(true);
          expect(wavesSent).toEqual([
            ['yt_0', 'yt_1', 'yt_2', 'yt_3'],
            ['yt_2', 'yt_3', 'yt_1'],
          ]);
          // Visible segment at 60s flipped immediately on wave 2's first item
          expect(seg.textContent).toBe('Cue di detik enam puluh');

          // Disable subtitle tab -> aborts wave 2, detaches seeked listener, restores caption
          const disableResp = vi.fn();
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: false },
            {},
            disableResp,
          );
          await vi.advanceTimersByTimeAsync(150);
          await streamRunPromise;

          expect(waveSignals[1]?.aborted).toBe(true);
          expect(videoListeners.get('seeked')?.size ?? 0).toBe(0);
          expect(seg.textContent).toBe('Cue at sixty');
          expect(disableResp).toHaveBeenCalledWith(
            expect.objectContaining({ ok: true, enabled: false }),
          );

          // Re-enable and start a new stream, then navigate away via yt-navigate-finish -> must abort & detach seeked
          runtimeListener?.(
            { type: MESSAGE_TYPES.SET_SUBTITLE_ENABLED, enabled: true },
            {},
            vi.fn(),
          );
          const streamRun2 = msgListener?.({
            source: mockWindow,
            data: {
              type: 'MARS_STREAM_SUBTITLE',
              url: 'https://www.youtube.com/api/timedtext?v=SEEK_VID&lang=en&fmt=json3&r=2',
              content: JSON.stringify({
                events: [{ tStartMs: 0, segs: [{ utf8: 'Before navigate' }] }],
              }),
              subtitleType: 'youtube',
              loadMethod: 'fetch',
              videoId: 'SEEK_VID',
              token: getSessionToken(),
            },
          });
          await vi.advanceTimersByTimeAsync(10);
          expect(videoListeners.get('seeked')?.size ?? 0).toBeGreaterThanOrEqual(1);

          currentHref = 'https://www.youtube.com/';
          mockWindow.dispatchEvent(new Event('yt-navigate-finish'));
          await streamRun2;

          expect(waveSignals[2]?.aborted).toBe(true);
          expect(videoListeners.get('seeked')?.size ?? 0).toBe(0);
        } finally {
          cleanup();
        }
      },
    );
  });
});
