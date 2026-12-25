import {
  extractTimedtextVideoId,
  extractYouTubeVideoId,
  getSubtitleType,
  isIndonesianSubtitleUrl,
  resolveValidatedSubtitleFormat,
  stripYouTubeXssiPrefix,
  type SubtitleFormatType,
} from '~/lib/content/subtitle_matcher';

export const INTERCEPTOR_INIT_EVENT = 'mars-interceptor-init';
export const INTERCEPTOR_REQUEST_EVENT = 'mars-interceptor-request-token';
export const INTERCEPTOR_INIT_TOKEN_ATTR = 'data-mars-init-token';
export const INTERCEPTOR_ACK_ATTR = 'data-mars-interceptor-ack';

interface MarsVideoInfoState {
  platform?: string;
  subtitleDetected?: boolean;
  subtitleFormat?: string;
  subtitleLoadMethod?: string;
}

export interface MarsInterceptorWindow extends Window {
  _marsSubtitleInterceptorInjected?: boolean;
  _marsSubtitleTranslationEnabled?: boolean;
  _marsSubtitlePassthrough?: boolean;
  marsVideoInfo?: MarsVideoInfoState;
  marsRestoreSubtitle?: () => void;
}

interface MarsXMLHttpRequest extends XMLHttpRequest {
  _marsMethod?: string;
  _marsUrl?: string;
  _marsAsync?: boolean;
  _marsHeaders?: Record<string, string>;
  _marsSubtitleType?: SubtitleFormatType | null;
  _marsPatched?: boolean;
  _marsHeadersPatched?: boolean;
  _marsAborted?: boolean;
  _marsLoadListener?: () => void;
}

type InterceptedSubtitleType = SubtitleFormatType | 'cue' | 'cue-batch';

interface PendingTranslationEntry {
  resolve: (result: { text: string; cacheable: boolean }) => void;
  originalText: string;
  timerId: ReturnType<typeof setTimeout>;
  resetTimer: () => void;
}

interface QueuedEarlyRequest {
  url: string;
  content: string;
  subtitleType: InterceptedSubtitleType;
  loadMethod: 'fetch' | 'xhr' | 'cue';
}

interface PassiveTimedtextEntry {
  url: string;
  subtitleTypeByUrl: SubtitleFormatType;
  videoId: string;
  credentials: RequestCredentials;
  headers?: Record<string, string>;
}

const MAX_PASSIVE_TIMEDTEXT_ENTRIES = 5;

type MarsTextTrackCueWithState = TextTrackCue & {
  _marsTranslated?: boolean;
};

const MAX_CACHE_SIZE = 200;
const ADD_CUE_DEBOUNCE_MS = 80;
const INACTIVITY_TIMEOUT_BASE_MS = 25000;
const INACTIVITY_TIMEOUT_PER_CHAR_MS = 25;
const INACTIVITY_TIMEOUT_MAX_MS = 45000;

interface PendingAddCueEntry {
  cue: MarsTextTrackCueWithState & { text?: string };
  originalText: string;
  startEpoch: number;
}

interface MarsSubtitleMetrics {
  addCueCount: number;
  addCueFlushedBatches: number;
  addCueCacheHits: number;
  addCueDedupSaved: number;
  ttfcMs: number | null;
  lastSeekToCaptionMs: number | null;
  seekAborts: number;
  seekAbortsSkipped: number;
  dedupSaved: number;
  cacheHits: number;
}

function getSubtitleMetrics(): MarsSubtitleMetrics {
  const g = globalThis as typeof globalThis & { __marsSubtitleMetrics?: MarsSubtitleMetrics };
  if (!g.__marsSubtitleMetrics) {
    g.__marsSubtitleMetrics = {
      addCueCount: 0,
      addCueFlushedBatches: 0,
      addCueCacheHits: 0,
      addCueDedupSaved: 0,
      ttfcMs: null,
      lastSeekToCaptionMs: null,
      seekAborts: 0,
      seekAbortsSkipped: 0,
      dedupSaved: 0,
      cacheHits: 0,
    };
  }
  return g.__marsSubtitleMetrics;
}

const OVERRIDDEN_XHR_PROPS = [
  'readyState',
  'status',
  'statusText',
  'responseText',
  'response',
  'responseXML',
  'responseType',
  'responseURL',
  'getResponseHeader',
  'getAllResponseHeaders',
] as const;

const SUPPORTED_XHR_RESPONSE_TYPES = new Set([
  '',
  'text',
  'json',
  'arraybuffer',
  'blob',
  'document',
]);

function extractFetchUrl(resource: unknown): string {
  if (typeof resource === 'string') return resource;
  if (typeof Request !== 'undefined' && resource instanceof Request) return resource.url;
  if (typeof URL !== 'undefined' && resource instanceof URL) return resource.toString();
  if (
    resource &&
    typeof resource === 'object' &&
    'url' in resource &&
    typeof (resource as { url?: unknown }).url === 'string'
  ) {
    return (resource as { url: string }).url;
  }
  return '';
}

function extractFetchRequestMeta(
  resource: unknown,
  init: RequestInit | undefined,
): { credentials: RequestCredentials; headers?: Record<string, string> } {
  const reqObj =
    typeof Request !== 'undefined' && resource instanceof Request ? resource : null;
  const credentials: RequestCredentials =
    init?.credentials ?? reqObj?.credentials ?? 'same-origin';
  let headers: Record<string, string> | undefined;
  const rawHeaders = init?.headers ?? reqObj?.headers;
  if (rawHeaders && typeof Headers !== 'undefined') {
    try {
      const h = new Headers(rawHeaders);
      const collected: Record<string, string> = {};
      h.forEach((value, name) => {
        collected[name] = value;
      });
      if (Object.keys(collected).length > 0) {
        headers = collected;
      }
    } catch {
      // Ignore malformed headers in mock environments.
    }
  }
  return { credentials, headers };
}

function getContentTypeForSubtitle(subtitleType: SubtitleFormatType): string {
  if (subtitleType === 'youtube') return 'application/json; charset=utf-8';
  if (subtitleType === 'youtube-xml') return 'text/xml; charset=utf-8';
  return 'text/vtt; charset=utf-8';
}

function detectPlatform(): string {
  const host = (typeof location !== 'undefined' ? location.hostname : '').toLowerCase();
  if (host.includes('youtube.com') || host.includes('youtu.be')) return 'youtube';
  if (host.includes('vimeo.com')) return 'vimeo';
  if (host.includes('frontendmasters.com') || host === 'master.dev' || host.endsWith('.master.dev')) {
    return 'frontendmasters';
  }
  if (host.includes('udemy.com')) return 'udemy';
  if (host.includes('coursera.org')) return 'coursera';
  if (host.includes('netflix.com')) return 'netflix';
  return 'generic';
}

/**
 * Installs MAIN-world fetch, XMLHttpRequest, and TextTrack.addCue interceptors
 * for video subtitle translation. Idempotent per window.
 */
export function installSubtitleInterceptor(): void {
  const win = window as MarsInterceptorWindow;
  if (win._marsSubtitleInterceptorInjected) return;
  win._marsSubtitleInterceptorInjected = true;
  win._marsSubtitleTranslationEnabled = false;

  const currentScript =
    typeof document !== 'undefined'
      ? (document.currentScript as HTMLScriptElement | null)
      : null;
  let sessionToken = currentScript?.dataset?.marsToken || '';
  if (currentScript?.dataset) {
    delete currentScript.dataset.marsToken;
  }

  console.log('[Mars Translator] Subtitle Interceptor diaktifkan di Main World.');

  const originalFetch = window.fetch;
  const originalXHROpen = XMLHttpRequest.prototype.open;
  const originalXHRSend = XMLHttpRequest.prototype.send;
  const originalXHRAbort = XMLHttpRequest.prototype.abort;
  const originalXHRSetRequestHeader = XMLHttpRequest.prototype.setRequestHeader;

  const pendingTranslations = new Map<string, PendingTranslationEntry>();
  const translationCache = new Map<string, string>();
  const translationInFlight = new Map<string, Promise<string>>();
  const streamedUrls = new Set<string>();
  const replayInFlightUrls = new Set<string>();
  const passiveTimedtextBuffer: PassiveTimedtextEntry[] = [];
  const queuedEarlyRequests: QueuedEarlyRequest[] = [];
  const pendingAddCues: PendingAddCueEntry[] = [];
  let addCueDebounceTimer: ReturnType<typeof setTimeout> | null = null;
  let addCueBatchSeq = 0;
  let cacheEpoch = 0;
  let passthroughTimer: ReturnType<typeof setTimeout> | null = null;

  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsVideoInfo.platform = detectPlatform();

  function postReadyAndFlush(): void {
    if (!sessionToken) return;
    window.postMessage(
      {
        type: 'MARS_INTERCEPTOR_READY',
        platform: win.marsVideoInfo?.platform || detectPlatform(),
        token: sessionToken,
      },
      '*',
    );
    while (queuedEarlyRequests.length > 0) {
      const req = queuedEarlyRequests.shift()!;
      if (!pendingTranslations.has(req.url)) continue;
      window.postMessage(
        {
          type: 'MARS_TRANSLATE_SUBTITLE',
          url: req.url,
          content: req.content,
          subtitleType: req.subtitleType,
          loadMethod: req.loadMethod,
          token: sessionToken,
        },
        '*',
      );
    }
  }

  if (sessionToken) {
    postReadyAndFlush();
  } else {
    const onInitHandshake = (): void => {
      if (sessionToken) return;
      const root = typeof document !== 'undefined' ? document.documentElement : null;
      const attrToken = root?.getAttribute(INTERCEPTOR_INIT_TOKEN_ATTR) || '';
      if (root?.hasAttribute(INTERCEPTOR_INIT_TOKEN_ATTR)) {
        root.removeAttribute(INTERCEPTOR_INIT_TOKEN_ATTR);
      }
      if (!attrToken) return;
      sessionToken = attrToken;
      window.removeEventListener(INTERCEPTOR_INIT_EVENT, onInitHandshake);
      root?.setAttribute(INTERCEPTOR_ACK_ATTR, '1');
      postReadyAndFlush();
    };
    window.addEventListener(INTERCEPTOR_INIT_EVENT, onInitHandshake);
    if (typeof window.dispatchEvent === 'function' && typeof Event === 'function') {
      window.dispatchEvent(new Event(INTERCEPTOR_REQUEST_EVENT));
    }
  }

  function clearPendingAndCache(): void {
    cacheEpoch += 1;
    queuedEarlyRequests.length = 0;
    pendingAddCues.length = 0;
    if (addCueDebounceTimer) {
      clearTimeout(addCueDebounceTimer);
      addCueDebounceTimer = null;
    }
    streamedUrls.clear();
    replayInFlightUrls.clear();
    const pendingEntries = Array.from(pendingTranslations.values());
    pendingTranslations.clear();
    translationInFlight.clear();
    translationCache.clear();
    for (const entry of pendingEntries) {
      clearTimeout(entry.timerId);
      entry.resolve({ text: entry.originalText, cacheable: false });
    }
  }

  function enablePassthrough(durationMs: number): void {
    win._marsSubtitlePassthrough = true;
    if (passthroughTimer) {
      clearTimeout(passthroughTimer);
    }
    passthroughTimer = setTimeout(() => {
      win._marsSubtitlePassthrough = false;
      passthroughTimer = null;
    }, durationMs);
  }

  function shouldInterceptSubtitleUrl(url: string): boolean {
    if (!win._marsSubtitleTranslationEnabled || win._marsSubtitlePassthrough) {
      return false;
    }
    if (isIndonesianSubtitleUrl(url)) {
      return false;
    }
    if (detectPlatform() === 'youtube') {
      const activeVideoId = extractYouTubeVideoId(
        typeof location !== 'undefined' ? location.href : '',
      );
      if (!activeVideoId) {
        return false;
      }
      const reqVideoId = extractTimedtextVideoId(url);
      if (reqVideoId && reqVideoId !== activeVideoId) {
        return false;
      }
    }
    return true;
  }

  window.addEventListener('message', (event: MessageEvent) => {
    if (event.source !== window || !event.data) return;
    if (!sessionToken || event.data.token !== sessionToken) return;

    if (event.data.type === 'MARS_SET_SUBTITLE_ENABLED') {
      const nextEnabled = Boolean(event.data.enabled);
      win._marsSubtitleTranslationEnabled = nextEnabled;
      if (nextEnabled) {
        win._marsSubtitlePassthrough = false;
        if (passthroughTimer) {
          clearTimeout(passthroughTimer);
          passthroughTimer = null;
        }
        replayPassiveYouTubeTimedtext();
      } else {
        clearPendingAndCache();
      }
      return;
    }

    if (event.data.type === 'MARS_SUBTITLE_PROGRESS') {
      const { originalUrl } = event.data as { originalUrl?: string };
      if (originalUrl && pendingTranslations.has(originalUrl)) {
        pendingTranslations.get(originalUrl)?.resetTimer();
      }
      return;
    }

    if (event.data.type === 'MARS_SUBTITLE_TRANSLATED') {
      const { originalUrl, translatedContent, aborted } = event.data as {
        originalUrl?: string;
        translatedContent?: string;
        aborted?: boolean;
      };
      if (originalUrl && pendingTranslations.has(originalUrl)) {
        const entry = pendingTranslations.get(originalUrl)!;
        pendingTranslations.delete(originalUrl);
        clearTimeout(entry.timerId);
        const text =
          typeof translatedContent === 'string' && translatedContent.length > 0
            ? translatedContent
            : entry.originalText;
        entry.resolve({
          text,
          cacheable: !aborted && typeof translatedContent === 'string' && translatedContent.length > 0,
        });
      }
      return;
    }

    if (event.data.type === 'MARS_CLEAR_SUBTITLE_CACHE') {
      clearPendingAndCache();
      window.postMessage({ type: 'MARS_CACHE_CLEARED', token: sessionToken }, '*');
      return;
    }

    if (event.data.type === 'MARS_ENABLE_PASSTHROUGH') {
      const duration = Number.parseInt(String(event.data?.duration ?? ''), 10) || 10000;
      enablePassthrough(duration);
    }
  });

  function getCache(key: string): string | undefined {
    const val = translationCache.get(key);
    if (val !== undefined) {
      translationCache.delete(key);
      translationCache.set(key, val);
    }
    return val;
  }

  function setCache(url: string, content: string): void {
    if (translationCache.has(url)) {
      translationCache.delete(url);
    }
    while (translationCache.size >= MAX_CACHE_SIZE) {
      const firstKey = translationCache.keys().next().value;
      if (firstKey === undefined) break;
      translationCache.delete(firstKey);
    }
    translationCache.set(url, content);
  }

  function getInactivityTimeout(textLength: number): number {
    return Math.min(
      Math.max(INACTIVITY_TIMEOUT_BASE_MS, textLength * INACTIVITY_TIMEOUT_PER_CHAR_MS),
      INACTIVITY_TIMEOUT_MAX_MS,
    );
  }

  function getOrStartTranslation(
    url: string,
    originalText: string,
    subtitleType: InterceptedSubtitleType,
    loadMethod: 'fetch' | 'xhr' | 'cue' = 'fetch',
  ): Promise<string> {
    const cached = getCache(url);
    if (cached !== undefined) {
      return Promise.resolve(cached);
    }

    const inFlight = translationInFlight.get(url);
    if (inFlight) {
      return inFlight;
    }

    const startEpoch = cacheEpoch;
    const translationPromise = new Promise<{ text: string; cacheable: boolean }>((resolve) => {
      const timeoutMs = getInactivityTimeout(originalText.length);
      const entry: PendingTranslationEntry = {
        resolve,
        originalText,
        timerId: setTimeout(() => {}, 0),
        resetTimer: () => {
          clearTimeout(entry.timerId);
          entry.timerId = setTimeout(() => {
            if (pendingTranslations.has(url)) {
              console.warn(`[Mars Translator] Translation timeout (${timeoutMs}ms) for: ${url}`);
              pendingTranslations.delete(url);
              resolve({ text: originalText, cacheable: false });
            }
          }, timeoutMs);
        },
      };
      clearTimeout(entry.timerId);
      entry.resetTimer();

      pendingTranslations.set(url, entry);
      if (sessionToken) {
        window.postMessage(
          {
            type: 'MARS_TRANSLATE_SUBTITLE',
            url,
            content: originalText,
            subtitleType,
            loadMethod,
            token: sessionToken,
          },
          '*',
        );
      } else {
        queuedEarlyRequests.push({
          url,
          content: originalText,
          subtitleType,
          loadMethod,
        });
      }
    }).then((result) => {
      if (result.cacheable && startEpoch === cacheEpoch) {
        setCache(url, result.text);
      }
      if (translationInFlight.get(url) === translationPromise) {
        translationInFlight.delete(url);
      }
      return result.text;
    });

    translationInFlight.set(url, translationPromise);
    return translationPromise;
  }

  function isYouTubeTimedtextRequest(
    url: string,
    subtitleTypeByUrl: SubtitleFormatType | null,
  ): boolean {
    if (detectPlatform() !== 'youtube') return false;
    return (
      subtitleTypeByUrl === 'youtube' ||
      subtitleTypeByUrl === 'youtube-xml' ||
      url.toLowerCase().includes('/api/timedtext')
    );
  }

  function recordPassiveYouTubeTimedtext(
    url: string,
    subtitleTypeByUrl: SubtitleFormatType,
    credentials: RequestCredentials,
    headers?: Record<string, string>,
  ): void {
    if (!url || !isYouTubeTimedtextRequest(url, subtitleTypeByUrl)) return;
    if (isIndonesianSubtitleUrl(url)) return;

    const activeVideoId = extractYouTubeVideoId(
      typeof location !== 'undefined' ? location.href : '',
    );
    const reqVideoId = extractTimedtextVideoId(url);
    const videoId = reqVideoId || activeVideoId;
    if (!videoId) return;
    // Ignore hover-preview URLs belonging to a different video than the current watch page.
    if (activeVideoId && reqVideoId && reqVideoId !== activeVideoId) return;

    const existingIdx = passiveTimedtextBuffer.findIndex((entry) => entry.url === url);
    if (existingIdx !== -1) {
      passiveTimedtextBuffer.splice(existingIdx, 1);
    }
    passiveTimedtextBuffer.push({
      url,
      subtitleTypeByUrl,
      videoId,
      credentials,
      headers: headers && Object.keys(headers).length > 0 ? { ...headers } : undefined,
    });
    while (passiveTimedtextBuffer.length > MAX_PASSIVE_TIMEDTEXT_ENTRIES) {
      passiveTimedtextBuffer.shift();
    }
  }

  function replayPassiveYouTubeTimedtext(): void {
    if (
      detectPlatform() !== 'youtube' ||
      !win._marsSubtitleTranslationEnabled ||
      win._marsSubtitlePassthrough ||
      typeof originalFetch !== 'function'
    ) {
      return;
    }

    const activeVideoId = extractYouTubeVideoId(
      typeof location !== 'undefined' ? location.href : '',
    );
    if (!activeVideoId) return;

    let candidate: PassiveTimedtextEntry | null = null;
    for (let i = passiveTimedtextBuffer.length - 1; i >= 0; i -= 1) {
      const entry = passiveTimedtextBuffer[i]!;
      if (
        entry.videoId === activeVideoId &&
        !isIndonesianSubtitleUrl(entry.url) &&
        !streamedUrls.has(entry.url) &&
        !replayInFlightUrls.has(entry.url)
      ) {
        candidate = entry;
        break;
      }
    }

    if (!candidate) return;

    const startEpoch = cacheEpoch;
    const entry = candidate;
    replayInFlightUrls.add(entry.url);

    const fetchInit: RequestInit = {
      method: 'GET',
      credentials: entry.credentials,
    };
    if (entry.headers) {
      fetchInit.headers = entry.headers;
    }

    void originalFetch
      .call(window, entry.url, fetchInit)
      .then(async (response) => {
        if (
          !response.ok ||
          startEpoch !== cacheEpoch ||
          !win._marsSubtitleTranslationEnabled ||
          win._marsSubtitlePassthrough ||
          streamedUrls.has(entry.url)
        ) {
          return;
        }
        const originalText = await response.text();
        emitYouTubeStreamSubtitle(
          entry.url,
          originalText,
          entry.subtitleTypeByUrl,
          'fetch',
          startEpoch,
        );
      })
      .catch((err) => {
        console.warn('[Mars Translator] Gagal replay passive timedtext YouTube:', err);
      })
      .finally(() => {
        replayInFlightUrls.delete(entry.url);
      });
  }

  function markStreamedUrl(url: string): void {
    if (streamedUrls.size >= MAX_CACHE_SIZE) {
      const oldest = streamedUrls.values().next().value;
      if (oldest !== undefined) {
        streamedUrls.delete(oldest);
      }
    }
    streamedUrls.add(url);
  }

  function emitYouTubeStreamSubtitle(
    url: string,
    originalText: string,
    subtitleTypeByUrl: SubtitleFormatType,
    loadMethod: 'fetch' | 'xhr',
    startEpoch: number,
  ): void {
    if (
      startEpoch !== cacheEpoch ||
      !win._marsSubtitleTranslationEnabled ||
      win._marsSubtitlePassthrough ||
      streamedUrls.has(url) ||
      isIndonesianSubtitleUrl(url)
    ) {
      return;
    }

    const activeVideoId = extractYouTubeVideoId(
      typeof location !== 'undefined' ? location.href : '',
    );
    if (!activeVideoId) return;

    const reqVideoId = extractTimedtextVideoId(url);
    if (reqVideoId && reqVideoId !== activeVideoId) return;

    const subtitleType = resolveValidatedSubtitleFormat(subtitleTypeByUrl, originalText);
    if (!subtitleType) return;

    markStreamedUrl(url);

    win.marsVideoInfo = win.marsVideoInfo || {};
    win.marsVideoInfo.subtitleDetected = true;
    win.marsVideoInfo.subtitleFormat = subtitleType;
    win.marsVideoInfo.subtitleLoadMethod = loadMethod;

    if (!sessionToken) return;
    window.postMessage(
      {
        type: 'MARS_STREAM_SUBTITLE',
        url,
        content: originalText,
        subtitleType,
        loadMethod,
        videoId: activeVideoId,
        token: sessionToken,
      },
      '*',
    );
  }

  async function extractXhrResponseText(xhr: XMLHttpRequest): Promise<string | null> {
    if (typeof xhr.status === 'number' && xhr.status > 0 && (xhr.status < 200 || xhr.status >= 300)) {
      return null;
    }
    const respType = xhr.responseType || '';
    if (respType === '' || respType === 'text') {
      if (typeof xhr.responseText === 'string') return xhr.responseText;
      if (typeof xhr.response === 'string') return xhr.response;
      return null;
    }
    if (respType === 'json') {
      if (xhr.response && typeof xhr.response === 'object') {
        try {
          return JSON.stringify(xhr.response);
        } catch {
          return null;
        }
      }
      return typeof xhr.response === 'string' ? xhr.response : null;
    }
    if (respType === 'arraybuffer') {
      if (xhr.response instanceof ArrayBuffer) {
        return new TextDecoder().decode(xhr.response);
      }
      if (ArrayBuffer.isView(xhr.response)) {
        return new TextDecoder().decode(xhr.response);
      }
      return null;
    }
    if (respType === 'blob') {
      const blob = xhr.response as Blob | null;
      if (blob && typeof blob.text === 'function') {
        return blob.text();
      }
      return null;
    }
    if (respType === 'document') {
      const doc = (xhr.responseXML || xhr.response) as Document | null;
      if (!doc) return null;
      if (typeof XMLSerializer === 'function') {
        try {
          return new XMLSerializer().serializeToString(doc);
        } catch {
          // Fallback below
        }
      }
      const rootHtml = (doc as unknown as { documentElement?: { outerHTML?: string } })
        .documentElement?.outerHTML;
      return typeof rootHtml === 'string' ? rootHtml : null;
    }
    return null;
  }

  window.fetch = function (...args: Parameters<typeof fetch>): Promise<Response> {
    if (!win._marsSubtitleTranslationEnabled || win._marsSubtitlePassthrough) {
      const passiveUrl = extractFetchUrl(args[0]);
      const passiveType = getSubtitleType(passiveUrl);
      if (passiveType && isYouTubeTimedtextRequest(passiveUrl, passiveType)) {
        const meta = extractFetchRequestMeta(args[0], args[1] as RequestInit | undefined);
        recordPassiveYouTubeTimedtext(passiveUrl, passiveType, meta.credentials, meta.headers);
      }
      return originalFetch.apply(window, args);
    }

    const url = extractFetchUrl(args[0]);
    const subtitleTypeByUrl = getSubtitleType(url);
    if (!subtitleTypeByUrl || !shouldInterceptSubtitleUrl(url)) {
      return originalFetch.apply(window, args);
    }

    if (isYouTubeTimedtextRequest(url, subtitleTypeByUrl)) {
      const meta = extractFetchRequestMeta(args[0], args[1] as RequestInit | undefined);
      recordPassiveYouTubeTimedtext(url, subtitleTypeByUrl, meta.credentials, meta.headers);
      const startEpoch = cacheEpoch;
      return originalFetch.apply(window, args).then((response) => {
        if (!response.ok || startEpoch !== cacheEpoch || streamedUrls.has(url)) {
          return response;
        }
        try {
          const clonedResponse = response.clone();
          void clonedResponse
            .text()
            .then((originalText) => {
              emitYouTubeStreamSubtitle(
                url,
                originalText,
                subtitleTypeByUrl,
                'fetch',
                startEpoch,
              );
            })
            .catch((err) => {
              console.warn('[Mars Translator] Gagal baca clone subtitle YouTube:', err);
            });
        } catch (err) {
          console.warn('[Mars Translator] Gagal clone response subtitle YouTube:', err);
        }
        // Return original response immediately (0ms blocking for YouTube player).
        return response;
      });
    }

    return originalFetch.apply(window, args).then(async (response) => {
      if (!response.ok) {
        console.warn(
          `[Mars Translator] Fetch subtitle gagal (HTTP ${response.status}), pass through: ${url}`,
        );
        return response;
      }

      const clonedResponse = response.clone();
      let originalText: string;
      try {
        originalText = await clonedResponse.text();
      } catch (err) {
        console.warn('[Mars Translator] Gagal baca body subtitle, pass through:', err);
        return response;
      }

      const subtitleType = resolveValidatedSubtitleFormat(subtitleTypeByUrl, originalText);
      if (!subtitleType) {
        return response;
      }

      win.marsVideoInfo = win.marsVideoInfo || {};
      win.marsVideoInfo.subtitleDetected = true;
      win.marsVideoInfo.subtitleFormat = subtitleType;
      win.marsVideoInfo.subtitleLoadMethod = 'fetch';

      const stream = new ReadableStream<Uint8Array>({
        async start(controller) {
          try {
            const translatedText = await getOrStartTranslation(
              url,
              originalText,
              subtitleType,
              'fetch',
            );
            controller.enqueue(new TextEncoder().encode(translatedText));
            controller.close();
          } catch (err) {
            console.error('[Mars Translator] Fetch stream gagal:', err);
            controller.enqueue(new TextEncoder().encode(originalText));
            controller.close();
          }
        },
      });

      const translatedHeaders = new Headers(response.headers);
      translatedHeaders.delete('content-length');
      translatedHeaders.delete('content-encoding');

      return new Response(stream, {
        status: response.status,
        statusText: response.statusText,
        headers: translatedHeaders,
      });
    });
  };

  XMLHttpRequest.prototype.open = function (
    this: MarsXMLHttpRequest,
    method: string,
    url: string | URL,
    async: boolean = true,
    username?: string | null,
    password?: string | null,
  ): void {
    if (this._marsLoadListener) {
      this.removeEventListener?.('load', this._marsLoadListener);
      this._marsLoadListener = undefined;
    }
    if (this._marsPatched) {
      for (const prop of OVERRIDDEN_XHR_PROPS) {
        if (Object.prototype.hasOwnProperty.call(this, prop)) {
          delete (this as unknown as Record<string, unknown>)[prop];
        }
      }
      this._marsPatched = false;
      this._marsHeadersPatched = false;
    }
    this._marsAborted = false;
    const urlStr = typeof url === 'string' ? url : url ? url.toString() : '';
    const subtitleType = getSubtitleType(urlStr);
    this._marsSubtitleType = subtitleType;
    if (subtitleType) {
      this._marsMethod = method;
      this._marsUrl = urlStr;
      this._marsAsync = async !== false;
      this._marsHeaders = {};
    } else {
      this._marsHeaders = undefined;
    }
    if (username !== undefined || password !== undefined) {
      originalXHROpen.call(this, method, url, async !== false, username ?? null, password ?? null);
    } else {
      originalXHROpen.call(this, method, url, async !== false);
    }
  };

  XMLHttpRequest.prototype.abort = function (this: MarsXMLHttpRequest): void {
    if (this._marsLoadListener) {
      this.removeEventListener?.('load', this._marsLoadListener);
      this._marsLoadListener = undefined;
    }
    if (this._marsSubtitleType) {
      this._marsAborted = true;
    }
    originalXHRAbort.call(this);
  };

  XMLHttpRequest.prototype.setRequestHeader = function (
    this: MarsXMLHttpRequest,
    name: string,
    value: string,
  ): void {
    if (this._marsSubtitleType) {
      this._marsHeaders = this._marsHeaders || {};
      const existingValue = this._marsHeaders[name];
      this._marsHeaders[name] = existingValue ? `${existingValue}, ${value}` : value;
    }
    originalXHRSetRequestHeader.call(this, name, value);
  };

  XMLHttpRequest.prototype.send = function (
    this: MarsXMLHttpRequest,
    body?: Document | XMLHttpRequestBodyInit | null,
  ): void {
    const subtitleTypeByUrl = this._marsSubtitleType;
    if (
      !subtitleTypeByUrl ||
      !win._marsSubtitleTranslationEnabled ||
      win._marsSubtitlePassthrough
    ) {
      if (subtitleTypeByUrl && this._marsUrl && isYouTubeTimedtextRequest(this._marsUrl, subtitleTypeByUrl)) {
        const credentials: RequestCredentials = this.withCredentials ? 'include' : 'same-origin';
        recordPassiveYouTubeTimedtext(this._marsUrl, subtitleTypeByUrl, credentials, this._marsHeaders);
      }
      originalXHRSend.call(this, body);
      return;
    }

    const url = this._marsUrl || '';
    if (!shouldInterceptSubtitleUrl(url)) {
      originalXHRSend.call(this, body);
      return;
    }

    const xhr = this;
    const method = String(xhr._marsMethod || 'GET').toUpperCase();
    const requestedResponseType = xhr.responseType || '';

    // Non-blocking tap for YouTube /api/timedtext: never block or override XHR properties.
    if (isYouTubeTimedtextRequest(url, subtitleTypeByUrl)) {
      const credentials: RequestCredentials = xhr.withCredentials ? 'include' : 'same-origin';
      recordPassiveYouTubeTimedtext(url, subtitleTypeByUrl, credentials, xhr._marsHeaders);
      const startEpoch = cacheEpoch;
      if (
        !streamedUrls.has(url) &&
        typeof xhr.addEventListener === 'function' &&
        SUPPORTED_XHR_RESPONSE_TYPES.has(requestedResponseType)
      ) {
        if (xhr._marsLoadListener) {
          xhr.removeEventListener?.('load', xhr._marsLoadListener);
          xhr._marsLoadListener = undefined;
        }
        const onLoad = (): void => {
          xhr.removeEventListener?.('load', onLoad);
          if (xhr._marsLoadListener === onLoad) {
            xhr._marsLoadListener = undefined;
          }
          if (xhr._marsAborted || startEpoch !== cacheEpoch || streamedUrls.has(url)) {
            return;
          }
          void extractXhrResponseText(xhr)
            .then((originalText) => {
              if (!originalText || xhr._marsAborted) return;
              emitYouTubeStreamSubtitle(url, originalText, subtitleTypeByUrl, 'xhr', startEpoch);
            })
            .catch((err) => {
              console.warn('[Mars Translator] Gagal ekstrak XHR subtitle YouTube:', err);
            });
        };
        xhr._marsLoadListener = onLoad;
        xhr.addEventListener('load', onLoad);
      }
      originalXHRSend.call(this, body);
      return;
    }

    // Hanya lewati request sinkron, non-GET, atau responseType yang tidak didukung.
    if (
      xhr._marsAsync === false ||
      method !== 'GET' ||
      !SUPPORTED_XHR_RESPONSE_TYPES.has(requestedResponseType)
    ) {
      console.debug(
        '[Mars Translator] XHR subtitle dilewatkan agar request asli tetap utuh:',
        url,
      );
      originalXHRSend.call(this, body);
      return;
    }

    const forwardedHeaders =
      xhr._marsHeaders && Object.keys(xhr._marsHeaders).length > 0
        ? { ...xhr._marsHeaders }
        : undefined;
    const credentialsMode: RequestCredentials = xhr.withCredentials ? 'include' : 'same-origin';

    void (async () => {
      try {
        const fetchInit: RequestInit = {
          method,
          credentials: credentialsMode,
        };
        if (forwardedHeaders) {
          fetchInit.headers = forwardedHeaders;
        }

        const response = await originalFetch.call(window, url, fetchInit);
        if (xhr._marsAborted) return;
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const originalText = await response.text();
        if (xhr._marsAborted) return;

        const subtitleType = resolveValidatedSubtitleFormat(subtitleTypeByUrl, originalText);
        if (!subtitleType) {
          originalXHRSend.call(xhr, body);
          return;
        }

        win.marsVideoInfo = win.marsVideoInfo || {};
        win.marsVideoInfo.subtitleDetected = true;
        win.marsVideoInfo.subtitleFormat = subtitleType;
        win.marsVideoInfo.subtitleLoadMethod = 'xhr';

        const translatedText = await getOrStartTranslation(url, originalText, subtitleType, 'xhr');
        if (xhr._marsAborted) return;

        const subFormat = getContentTypeForSubtitle(subtitleType);
        let responseValue: unknown = translatedText;
        let parsedDocument: Document | null = null;
        if (requestedResponseType === 'json') {
          responseValue = JSON.parse(stripYouTubeXssiPrefix(translatedText));
        } else if (requestedResponseType === 'arraybuffer') {
          responseValue = new TextEncoder().encode(translatedText).buffer;
        } else if (requestedResponseType === 'blob') {
          responseValue = new Blob([translatedText], { type: subFormat });
        } else if (requestedResponseType === 'document') {
          parsedDocument = new DOMParser().parseFromString(translatedText, 'text/xml');
          responseValue = parsedDocument;
        }

        xhr._marsPatched = true;
        Object.defineProperty(xhr, 'readyState', { get: () => 4, configurable: true });
        Object.defineProperty(xhr, 'status', { get: () => response.status, configurable: true });
        Object.defineProperty(xhr, 'statusText', {
          get: () => response.statusText,
          configurable: true,
        });
        if (requestedResponseType === '' || requestedResponseType === 'text') {
          Object.defineProperty(xhr, 'responseText', {
            get: () => translatedText,
            configurable: true,
          });
        }
        if (requestedResponseType === 'document' && parsedDocument) {
          Object.defineProperty(xhr, 'responseXML', {
            get: () => parsedDocument,
            configurable: true,
          });
        }
        Object.defineProperty(xhr, 'response', { get: () => responseValue, configurable: true });
        Object.defineProperty(xhr, 'responseType', {
          get: () => requestedResponseType,
          configurable: true,
        });
        Object.defineProperty(xhr, 'responseURL', {
          get: () => response.url || url,
          configurable: true,
        });

        if (!xhr._marsHeadersPatched) {
          xhr.getResponseHeader = function (name: string): string | null {
            if (name && name.toLowerCase() === 'content-type') return subFormat;
            if (
              name &&
              ['content-length', 'content-encoding'].includes(name.toLowerCase())
            ) {
              return null;
            }
            return response.headers.get(name);
          };
          xhr.getAllResponseHeaders = function (): string {
            const headerLines: string[] = [];
            response.headers.forEach((value, name) => {
              if (
                ['content-type', 'content-length', 'content-encoding'].includes(
                  name.toLowerCase(),
                )
              ) {
                return;
              }
              headerLines.push(`${name}: ${value}`);
            });
            headerLines.push(`content-type: ${subFormat}`);
            return `${headerLines.join('\r\n')}\r\n`;
          };
          xhr._marsHeadersPatched = true;
        }

        const ProgressEventCtor =
          typeof ProgressEvent === 'function' ? ProgressEvent : Event;
        xhr.dispatchEvent(new Event('readystatechange'));
        xhr.dispatchEvent(new ProgressEventCtor('load'));
        xhr.dispatchEvent(new ProgressEventCtor('loadend'));
      } catch (err) {
        if (xhr._marsAborted) return;
        console.warn('[Mars Translator] XHR takeover gagal, fallback ke XHR asli:', err);
        originalXHRSend.call(xhr, body);
      }
    })();
  };

  if (typeof window.TextTrack !== 'undefined' && window.TextTrack.prototype.addCue) {
    const originalAddCue = window.TextTrack.prototype.addCue;

    const flushPendingAddCues = (): void => {
      addCueDebounceTimer = null;
      if (pendingAddCues.length === 0) return;

      const batch = pendingAddCues.splice(0, pendingAddCues.length);
      if (!win._marsSubtitleTranslationEnabled || win._marsSubtitlePassthrough) return;

      const activeBatch = batch.filter((entry) => entry.startEpoch === cacheEpoch);
      if (activeBatch.length === 0) return;

      const metrics = getSubtitleMetrics();
      const cuesById = new Map<string, PendingAddCueEntry[]>();
      const idByText = new Map<string, string>();
      const uniqueItems: Array<{ id: string; text: string }> = [];

      for (const entry of activeBatch) {
        const cacheKey = `addCue:${entry.originalText}`;
        const cached = getCache(cacheKey);
        if (cached !== undefined) {
          metrics.addCueCacheHits += 1;
          entry.cue.text = cached;
          continue;
        }

        let itemId = idByText.get(entry.originalText);
        if (!itemId) {
          itemId = `ac_${uniqueItems.length}`;
          idByText.set(entry.originalText, itemId);
          uniqueItems.push({ id: itemId, text: entry.originalText });
          cuesById.set(itemId, [entry]);
        } else {
          metrics.addCueDedupSaved += 1;
          cuesById.get(itemId)!.push(entry);
        }
      }

      if (uniqueItems.length === 0) return;
      metrics.addCueFlushedBatches += 1;

      const batchEpoch = cacheEpoch;
      const batchKey = `addCueBatch:${++addCueBatchSeq}`;
      const payload = JSON.stringify(uniqueItems);

      getOrStartTranslation(batchKey, payload, 'cue-batch', 'cue')
        .then((translatedPayload) => {
          if (
            batchEpoch !== cacheEpoch ||
            !win._marsSubtitleTranslationEnabled ||
            win._marsSubtitlePassthrough
          ) {
            return;
          }
          let translatedMap: Record<string, string> | null = null;
          try {
            const parsed = JSON.parse(translatedPayload) as unknown;
            if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
              translatedMap = parsed as Record<string, string>;
            }
          } catch {
            translatedMap = null;
          }
          if (!translatedMap) return;

          for (const item of uniqueItems) {
            const translatedText = translatedMap[item.id];
            if (typeof translatedText !== 'string' || !translatedText) continue;
            setCache(`addCue:${item.text}`, translatedText);
            for (const entry of cuesById.get(item.id) ?? []) {
              if (entry.startEpoch === cacheEpoch) {
                entry.cue.text = translatedText;
              }
            }
          }
        })
        .catch(() => {});
    };

    window.TextTrack.prototype.addCue = function (cue: TextTrackCue): void {
      const marsCue = cue as MarsTextTrackCueWithState & { text?: string };
      const isAllowedCue =
        win._marsSubtitleTranslationEnabled &&
        !win._marsSubtitlePassthrough &&
        (detectPlatform() !== 'youtube' ||
          extractYouTubeVideoId(typeof location !== 'undefined' ? location.href : '') !== null);
      if (isAllowedCue && marsCue && marsCue.text && !marsCue._marsTranslated) {
        const originalText = marsCue.text;
        marsCue._marsTranslated = true;

        const metrics = getSubtitleMetrics();
        metrics.addCueCount += 1;

        const cached = getCache(`addCue:${originalText}`);
        if (cached !== undefined) {
          metrics.addCueCacheHits += 1;
          marsCue.text = cached;
        } else {
          pendingAddCues.push({
            cue: marsCue,
            originalText,
            startEpoch: cacheEpoch,
          });
          if (addCueDebounceTimer) {
            clearTimeout(addCueDebounceTimer);
          }
          addCueDebounceTimer = setTimeout(flushPendingAddCues, ADD_CUE_DEBOUNCE_MS);
        }
      }
      originalAddCue.call(this, cue);
    };
  }

  win.marsRestoreSubtitle = function (): void {
    clearPendingAndCache();
    enablePassthrough(10000);
    window.postMessage({ type: 'MARS_CACHE_CLEARED', token: sessionToken }, '*');
  };
}
