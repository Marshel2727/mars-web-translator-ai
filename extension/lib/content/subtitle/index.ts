import type { WxtBrowser } from 'wxt/browser';
import { injectScript } from 'wxt/utils/inject-script';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { TranslateItem } from '~/utils/types';
import {
  abortedTranslationMaps,
  clearSubtitleCache,
  getMarsWindow,
  getSessionToken,
  type SubtitleApiClient,
  type SubtitleTranslatorCallbacks,
} from './shared';
import { dismissSubtitleToast, showSubtitleStatus } from './toast_ui';
import {
  detectPlatformFromHost,
  didLastTranslateAbort,
  processTrackElement,
  restoreSubtitle,
  scanVideoInfo,
  scrapeFrontendMastersTranscript,
  setupTrackInterceptor,
  translateSubtitleChunks,
} from './track_manager';
import {
  parseVTT,
  reconstructVTT,
  type ParsedVTTBlock,
  type ParsedVTTResult,
} from './vtt_parser';
import {
  parseYouTube,
  reconstructYouTube,
  type ParsedYouTubeResult,
  type YouTubeSubtitleData,
  type YouTubeSubtitleEvent,
  type YouTubeSubtitleSegment,
} from './youtube_parser';

export {
  clearSubtitleCache,
  detectPlatformFromHost,
  didLastTranslateAbort,
  dismissSubtitleToast,
  getSessionToken,
  parseVTT,
  parseYouTube,
  processTrackElement,
  reconstructVTT,
  reconstructYouTube,
  restoreSubtitle,
  scanVideoInfo,
  scrapeFrontendMastersTranscript,
  setupTrackInterceptor,
  showSubtitleStatus,
  translateSubtitleChunks,
  type ParsedVTTBlock,
  type ParsedVTTResult,
  type ParsedYouTubeResult,
  type SubtitleApiClient,
  type SubtitleTranslatorCallbacks,
  type YouTubeSubtitleData,
  type YouTubeSubtitleEvent,
  type YouTubeSubtitleSegment,
};

/**
 * Injects the MAIN-world subtitle interceptor script via WXT's `injectScript`.
 */
export async function injectSubtitleInterceptor(): Promise<void> {
  if (typeof document === 'undefined') return;
  if (document.getElementById('mars-subtitle-interceptor')) return;

  const win = getMarsWindow();
  win.marsVideoInfo = win.marsVideoInfo || {};

  try {
    await injectScript('/interceptor.js', {
      keepInDom: false,
      modifyScript: (script) => {
        script.id = 'mars-subtitle-interceptor';
        script.dataset.marsToken = getSessionToken();
      },
    });
    console.log('[Mars Translator] 💉 Interceptor script disuntikkan ke halaman.');
  } catch (error) {
    console.warn('[Mars Translator] Gagal menyuntikkan interceptor:', error);
  }
}

/**
 * Initializes subtitle interception, track observation, transcript scraping, and message listeners.
 * Returns a cleanup callback to tear down observers, timers, and listeners.
 */
export function initSubtitleTranslator(
  callbacks: SubtitleTranslatorCallbacks = {},
): () => void {
  const win = getMarsWindow();
  const sessionToken = getSessionToken();
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsSubtitleDetected = win.marsSubtitleDetected ?? false;
  win.marsSubtitleDetectedType = win.marsSubtitleDetectedType ?? null;

  void injectSubtitleInterceptor();

  const messageListener = async (event: MessageEvent): Promise<void> => {
    if (event.source !== window || !event.data) return;
    if (!sessionToken || event.data.token !== sessionToken) return;

    if (event.data.type === 'MARS_INTERCEPTOR_READY') {
      win._marsSubtitleInterceptorInjected = true;
      win.marsVideoInfo = win.marsVideoInfo || {};
      if (typeof event.data.platform === 'string' && event.data.platform) {
        win.marsVideoInfo.platform = event.data.platform;
      }
      return;
    }

    if (event.data.type === 'MARS_TRANSLATE_SUBTITLE') {
      const { url, content, subtitleType, loadMethod } = event.data as {
        url: string;
        content: string;
        subtitleType: string;
        loadMethod?: string;
      };
      console.log(
        `[Mars Translator] 📝 Memproses subtitle (${subtitleType}) untuk: ${url}`,
      );

      try {
        let parsedItems: TranslateItem[] = [];
        let structure: ParsedVTTBlock[] | null = null;
        let parsedData: YouTubeSubtitleData | null = null;

        if (subtitleType === 'vtt') {
          const parsed = parseVTT(content);
          parsedItems = parsed.items;
          structure = parsed.structure;
        } else if (subtitleType === 'youtube') {
          const parsed = parseYouTube(content);
          parsedItems = parsed.items;
          parsedData = parsed.data;
        } else if (subtitleType === 'cue') {
          const trimmed = String(content ?? '').trim();
          if (trimmed) {
            parsedItems = [{ id: 'cue_0', text: trimmed }];
          }
        }

        if (parsedItems.length === 0) {
          window.postMessage(
            {
              type: 'MARS_SUBTITLE_TRANSLATED',
              originalUrl: url,
              translatedContent: content,
              token: sessionToken,
            },
            '*',
          );
          return;
        }

        win.marsSubtitleDetected = true;
        win.marsSubtitleDetectedType = subtitleType;
        win.marsVideoInfo = win.marsVideoInfo || {};
        win.marsVideoInfo.subtitleDetected = true;
        win.marsVideoInfo.subtitleFormat = subtitleType;
        win.marsVideoInfo.subtitleLoadMethod = loadMethod || win.marsVideoInfo.subtitleLoadMethod || 'fetch';
        win.marsVideoInfo.subtitleStatus = 'translating';

        if (subtitleType !== 'cue') {
          showSubtitleStatus('Memulai Pre-Fetch Subtitle...', 0);
        }

        const translatedMap = await translateSubtitleChunks(
          parsedItems,
          url,
          callbacks,
        );

        let translatedContent = content;
        if (subtitleType === 'vtt' && structure) {
          translatedContent = reconstructVTT(structure, translatedMap);
        } else if (subtitleType === 'youtube' && parsedData) {
          translatedContent = reconstructYouTube(parsedData, translatedMap);
        } else if (subtitleType === 'cue') {
          translatedContent = translatedMap.cue_0 ?? content;
        }

        const wasAborted = abortedTranslationMaps.has(translatedMap);
        win.marsVideoInfo.subtitleStatus = wasAborted ? 'error' : 'done';
        if (!wasAborted && subtitleType !== 'cue') {
          showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
        }

        window.postMessage(
          {
            type: 'MARS_SUBTITLE_TRANSLATED',
            originalUrl: url,
            translatedContent,
            aborted: wasAborted,
            token: sessionToken,
          },
          '*',
        );
      } catch (err) {
        console.error('[Mars Translator] Error saat memproses subtitle:', err);
        win.marsVideoInfo = win.marsVideoInfo || {};
        win.marsVideoInfo.subtitleStatus = 'error';
        showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);

        window.postMessage(
          {
            type: 'MARS_SUBTITLE_TRANSLATED',
            originalUrl: url,
            translatedContent: content,
            aborted: true,
            token: sessionToken,
          },
          '*',
        );
      }
    }
  };

  window.addEventListener('message', messageListener);
  const trackObserver = setupTrackInterceptor(callbacks);

  let fmIntervalId: ReturnType<typeof setInterval> | null = null;
  if (location.hostname.includes('frontendmasters.com')) {
    fmIntervalId = setInterval(() => {
      void scrapeFrontendMastersTranscript(callbacks);
    }, 3000);
  }

  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  const runtime = (g.chrome ?? g.browser)?.runtime;
  type RuntimeOnMessageListener = Parameters<
    WxtBrowser['runtime']['onMessage']['addListener']
  >[0];
  const runtimeMessageListener: RuntimeOnMessageListener = (
    rawMessage,
    _sender,
    sendResponse,
  ) => {
    const message = rawMessage as { type?: string } | undefined;
    if (message?.type === MESSAGE_TYPES.CHECK_SUBTITLE_STATUS) {
      const info = scanVideoInfo();

      info.detected = Boolean(win.marsSubtitleDetected || info.subtitleDetected);
      info.type =
        win.marsSubtitleDetectedType ||
        (info.subtitleDetected ? info.subtitleFormat || 'unknown' : 'unknown');

      sendResponse(info);
      return false;
    }

    if (message?.type === MESSAGE_TYPES.RESTORE_SUBTITLE) {
      restoreSubtitle()
        .then(() => {
          sendResponse({ ok: true });
        })
        .catch((err: unknown) => {
          sendResponse({
            ok: false,
            error: err instanceof Error ? err.message : String(err),
          });
        });
      return true;
    }

    return false;
  };

  runtime?.onMessage?.addListener(runtimeMessageListener);

  return () => {
    window.removeEventListener('message', messageListener);
    trackObserver?.disconnect();
    if (fmIntervalId) {
      clearInterval(fmIntervalId);
      fmIntervalId = null;
    }
    runtime?.onMessage?.removeListener(runtimeMessageListener);
    dismissSubtitleToast(true);
  };
}
