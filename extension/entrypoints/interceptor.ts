import { defineUnlistedScript } from 'wxt/utils/define-unlisted-script';
import {
  getSubtitleType,
  resolveValidatedSubtitleFormat,
  type SubtitleFormatType,
} from '~/lib/content/subtitle_matcher';

interface MarsVideoInfoState {
  platform?: string;
  subtitleDetected?: boolean;
  subtitleFormat?: string;
  subtitleLoadMethod?: string;
}

interface MarsWindow extends Window {
  _marsSubtitleInterceptorInjected?: boolean;
  _marsSubtitlePassthrough?: boolean;
  marsVideoInfo?: MarsVideoInfoState;
  marsRestoreSubtitle?: () => void;
}

interface MarsXMLHttpRequest extends XMLHttpRequest {
  _marsMethod?: string;
  _marsUrl?: string;
  _marsAsync?: boolean;
  _marsHeaders?: Record<string, string>;
  _marsHeadersPatched?: boolean;
  _marsAborted?: boolean;
}

type InterceptedSubtitleType = SubtitleFormatType | 'cue';

interface PendingTranslationEntry {
  resolve: (result: { text: string; cacheable: boolean }) => void;
  originalText: string;
  timerId: ReturnType<typeof setTimeout>;
}

type MarsTextTrackCueWithState = TextTrackCue & {
  _marsTranslated?: boolean;
};

export default defineUnlistedScript(() => {
  const currentScript = document.currentScript as HTMLScriptElement | null;
  const sessionToken = currentScript?.dataset?.marsToken || '';
  if (currentScript) {
    delete currentScript.dataset.marsToken;
  }

  const win = window as MarsWindow;
  if (win._marsSubtitleInterceptorInjected) return;
  win._marsSubtitleInterceptorInjected = true;

  console.log('[Mars Translator] Subtitle Interceptor diaktifkan di Main World.');

  const originalFetch = window.fetch;
  const originalXHROpen = XMLHttpRequest.prototype.open;
  const originalXHRSend = XMLHttpRequest.prototype.send;
  const originalXHRAbort = XMLHttpRequest.prototype.abort;
  const originalXHRSetRequestHeader = XMLHttpRequest.prototype.setRequestHeader;

  const pendingTranslations = new Map<string, PendingTranslationEntry>();
  const translationCache = new Map<string, string>();
  const translationInFlight = new Map<string, Promise<string>>();
  let cacheEpoch = 0;
  let passthroughTimer: ReturnType<typeof setTimeout> | null = null;

  const MAX_CACHE_SIZE = 200;
  const TIMEOUT_BASE_MS = 10000;
  const TIMEOUT_PER_CHAR_MS = 50;
  const TIMEOUT_MAX_MS = 60000;

  win.marsVideoInfo = win.marsVideoInfo || {};

  function detectPlatform(): string {
    const host = location.hostname;
    if (host.includes('youtube.com') || host.includes('youtu.be')) return 'youtube';
    if (host.includes('vimeo.com')) return 'vimeo';
    if (host.includes('frontendmasters.com')) return 'frontendmasters';
    if (host.includes('udemy.com')) return 'udemy';
    if (host.includes('coursera.org')) return 'coursera';
    if (host.includes('netflix.com')) return 'netflix';
    return 'generic';
  }

  win.marsVideoInfo.platform = detectPlatform();
  if (sessionToken) {
    window.postMessage(
      {
        type: 'MARS_INTERCEPTOR_READY',
        platform: win.marsVideoInfo.platform,
        token: sessionToken,
      },
      '*',
    );
  }

  function clearPendingAndCache(): void {
    cacheEpoch += 1;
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

  window.addEventListener('message', (event: MessageEvent) => {
    if (event.source !== window || !event.data) return;
    if (!sessionToken || event.data.token !== sessionToken) return;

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
        entry.resolve({ text, cacheable: !aborted && typeof translatedContent === 'string' && translatedContent.length > 0 });
      }
    }

    if (event.data.type === 'MARS_CLEAR_SUBTITLE_CACHE') {
      clearPendingAndCache();
      window.postMessage({ type: 'MARS_CACHE_CLEARED', token: sessionToken }, '*');
    }

    if (event.data.type === 'MARS_ENABLE_PASSTHROUGH') {
      const duration = Number.parseInt(String(event.data?.duration ?? ''), 10) || 10000;
      enablePassthrough(duration);
    }
  });

  function setCache(url: string, content: string): void {
    if (translationCache.size >= MAX_CACHE_SIZE) {
      const firstKey = translationCache.keys().next().value;
      if (firstKey !== undefined) {
        translationCache.delete(firstKey);
      }
    }
    translationCache.set(url, content);
  }

  function getTimeout(textLength: number): number {
    return Math.min(
      Math.max(TIMEOUT_BASE_MS, textLength * TIMEOUT_PER_CHAR_MS),
      TIMEOUT_MAX_MS,
    );
  }

  function getOrStartTranslation(
    url: string,
    originalText: string,
    subtitleType: InterceptedSubtitleType,
    loadMethod: 'fetch' | 'xhr' | 'cue' = 'fetch',
  ): Promise<string> {
    const cached = translationCache.get(url);
    if (cached !== undefined) {
      return Promise.resolve(cached);
    }

    const inFlight = translationInFlight.get(url);
    if (inFlight) {
      return inFlight;
    }

    const startEpoch = cacheEpoch;
    const translationPromise = new Promise<{ text: string; cacheable: boolean }>((resolve) => {
      const timeoutMs = getTimeout(originalText.length);
      const timerId = setTimeout(() => {
        if (pendingTranslations.has(url)) {
          console.warn(`[Mars Translator] Translation timeout (${timeoutMs}ms) for: ${url}`);
          pendingTranslations.delete(url);
          resolve({ text: originalText, cacheable: false });
        }
      }, timeoutMs);

      pendingTranslations.set(url, { resolve, originalText, timerId });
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

  window.fetch = function (...args: Parameters<typeof fetch>): Promise<Response> {
    if (win._marsSubtitlePassthrough) {
      return originalFetch.apply(window, args);
    }

    const resource = args[0];
    let url = '';

    if (typeof resource === 'string') url = resource;
    else if (resource instanceof Request) url = resource.url;
    else if (resource instanceof URL) url = resource.toString();

    const subtitleTypeByUrl = getSubtitleType(url);
    if (!subtitleTypeByUrl) {
      return originalFetch.apply(window, args);
    }

    return originalFetch
      .apply(window, args)
      .then(async (response) => {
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

  const OVERRIDDEN_XHR_PROPS = [
    'readyState',
    'status',
    'statusText',
    'responseText',
    'response',
    'responseType',
    'responseURL',
    'getResponseHeader',
    'getAllResponseHeaders',
  ] as const;

  XMLHttpRequest.prototype.open = function (
    this: MarsXMLHttpRequest,
    method: string,
    url: string | URL,
    async: boolean = true,
    username?: string | null,
    password?: string | null,
  ): void {
    for (const prop of OVERRIDDEN_XHR_PROPS) {
      if (Object.prototype.hasOwnProperty.call(this, prop)) {
        delete (this as unknown as Record<string, unknown>)[prop];
      }
    }
    this._marsHeadersPatched = false;
    this._marsAborted = false;
    this._marsMethod = method;
    this._marsUrl = typeof url === 'string' ? url : url ? url.toString() : '';
    this._marsAsync = async !== false;
    this._marsHeaders = {};
    if (username !== undefined || password !== undefined) {
      originalXHROpen.call(this, method, url, async !== false, username ?? null, password ?? null);
    } else {
      originalXHROpen.call(this, method, url, async !== false);
    }
  };

  XMLHttpRequest.prototype.abort = function (this: MarsXMLHttpRequest): void {
    this._marsAborted = true;
    originalXHRAbort.call(this);
  };

  XMLHttpRequest.prototype.setRequestHeader = function (
    this: MarsXMLHttpRequest,
    name: string,
    value: string,
  ): void {
    this._marsHeaders = this._marsHeaders || {};
    const existingValue = this._marsHeaders[name];
    this._marsHeaders[name] = existingValue ? `${existingValue}, ${value}` : value;
    originalXHRSetRequestHeader.call(this, name, value);
  };

  XMLHttpRequest.prototype.send = function (
    this: MarsXMLHttpRequest,
    body?: Document | XMLHttpRequestBodyInit | null,
  ): void {
    if (win._marsSubtitlePassthrough) {
      originalXHRSend.call(this, body);
      return;
    }

    const url = this._marsUrl || '';
    const subtitleTypeByUrl = getSubtitleType(url);

    if (!subtitleTypeByUrl) {
      originalXHRSend.call(this, body);
      return;
    }

    const xhr = this;
    const method = String(xhr._marsMethod || 'GET').toUpperCase();
    const requestedResponseType = xhr.responseType || '';
    const hasCustomHeaders = Object.keys(xhr._marsHeaders || {}).length > 0;

    // Jangan mengambil alih request yang semantiknya tidak bisa direplikasi dengan aman.
    if (
      xhr._marsAsync === false ||
      method !== 'GET' ||
      hasCustomHeaders ||
      xhr.withCredentials ||
      !['', 'text', 'json'].includes(requestedResponseType)
    ) {
      console.debug(
        '[Mars Translator] XHR subtitle dilewatkan agar request asli tetap utuh:',
        url,
      );
      originalXHRSend.call(this, body);
      return;
    }

    void (async () => {
      try {
        const response = await originalFetch.call(window, url, {
          method,
          credentials: 'same-origin',
        });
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
        let responseValue: unknown = translatedText;
        if (requestedResponseType === 'json') {
          responseValue = JSON.parse(translatedText);
        }

        Object.defineProperty(xhr, 'readyState', { get: () => 4, configurable: true });
        Object.defineProperty(xhr, 'status', { get: () => response.status, configurable: true });
        Object.defineProperty(xhr, 'statusText', {
          get: () => response.statusText,
          configurable: true,
        });
        Object.defineProperty(xhr, 'responseText', {
          get: () => translatedText,
          configurable: true,
        });
        Object.defineProperty(xhr, 'response', { get: () => responseValue, configurable: true });
        Object.defineProperty(xhr, 'responseType', {
          get: () => requestedResponseType,
          configurable: true,
        });
        Object.defineProperty(xhr, 'responseURL', {
          get: () => response.url || url,
          configurable: true,
        });

        const subFormat =
          subtitleType === 'youtube' ? 'application/json' : 'text/vtt; charset=utf-8';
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

        xhr.dispatchEvent(new ProgressEvent('readystatechange'));
        xhr.dispatchEvent(new ProgressEvent('load'));
        xhr.dispatchEvent(new ProgressEvent('loadend'));
      } catch (err) {
        if (xhr._marsAborted) return;
        console.warn('[Mars Translator] XHR takeover gagal, fallback ke XHR asli:', err);
        originalXHRSend.call(xhr, body);
      }
    })();
  };

  if (window.TextTrack && window.TextTrack.prototype.addCue) {
    const originalAddCue = window.TextTrack.prototype.addCue;
    window.TextTrack.prototype.addCue = function (cue: TextTrackCue): void {
      const marsCue = cue as MarsTextTrackCueWithState & { text?: string };
      if (!win._marsSubtitlePassthrough && marsCue && marsCue.text && !marsCue._marsTranslated) {
        const originalText = marsCue.text;
        marsCue._marsTranslated = true;

        const cacheKey = `addCue:${originalText}`;

        getOrStartTranslation(cacheKey, originalText, 'cue', 'cue')
          .then((translatedText) => {
            if (translatedText) {
              marsCue.text = translatedText;
            }
          })
          .catch(() => {});
      }
      originalAddCue.call(this, cue);
    };
  }

  win.marsRestoreSubtitle = function (): void {
    clearPendingAndCache();
    enablePassthrough(10000);
    window.postMessage({ type: 'MARS_CACHE_CLEARED', token: sessionToken }, '*');
  };
});
