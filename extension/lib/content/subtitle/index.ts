import type { WxtBrowser } from 'wxt/browser';
import { injectScript } from 'wxt/utils/inject-script';
import { MAX_TRANSLATE_ITEM_CHARS } from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { TranslateItem } from '~/utils/types';
import {
  extractTimedtextVideoId,
  isIndonesianSubtitleUrl,
} from '../subtitle_matcher';
import {
  createGenericCaptionObserver,
  detectGenericDomCaptions,
  type GenericCaptionObserverController,
  type GenericDomCaptionDetection,
} from './generic_caption_observer';
import {
  INTERCEPTOR_ACK_ATTR,
  INTERCEPTOR_INIT_EVENT,
  INTERCEPTOR_INIT_TOKEN_ATTR,
  INTERCEPTOR_REQUEST_EVENT,
  installSubtitleInterceptor,
} from './interceptor_core';
import { getActiveVideoElement, orderItemsByPlaybackTime } from './playback_priority';
import {
  abortedTranslationMaps,
  clearSubtitleCache,
  getMarsWindow,
  getSessionToken,
  isFrontendMastersHost,
  type SubtitleApiClient,
  type SubtitleTranslatorCallbacks,
  type TimedSubtitleItem,
} from './shared';
import {
  createTimedCaptionOverlay,
  TIMED_OVERLAY_ACTIVE_CLASS,
  TIMED_OVERLAY_ID,
  TIMED_OVERLAY_STYLE_ID,
  type TimedCaptionOverlayController,
} from './timed_caption_overlay';
import { dismissSubtitleToast, showSubtitleStatus } from './toast_ui';
import {
  detectPlatformFromHost,
  didLastTranslateAbort,
  processTrackElement,
  processVideoTextTracks,
  restoreSubtitle,
  scanVideoInfo,
  scrapeFrontendMastersTranscript,
  setupTrackInterceptor,
  translateSubtitleChunks,
  type TranslateSubtitleChunksOptions,
} from './track_manager';
import {
  parseVTT,
  reconstructVTT,
  type ParsedVTTBlock,
  type ParsedVTTResult,
} from './vtt_parser';
import {
  createYouTubeCaptionObserver,
  detectYouTubeDomCaptions,
  extractYouTubeVideoId,
  type YouTubeCaptionObserverController,
  type YouTubeDomCaptionDetection,
} from './youtube_caption_observer';
import {
  parseYouTube,
  parseYouTubeXml,
  reconstructYouTube,
  reconstructYouTubeXml,
  type ParsedYouTubeResult,
  type ParsedYouTubeXmlCue,
  type ParsedYouTubeXmlResult,
  type YouTubeSubtitleData,
  type YouTubeSubtitleEvent,
  type YouTubeSubtitleSegment,
} from './youtube_parser';

export {
  clearSubtitleCache,
  createGenericCaptionObserver,
  createTimedCaptionOverlay,
  createYouTubeCaptionObserver,
  detectGenericDomCaptions,
  detectPlatformFromHost,
  detectYouTubeDomCaptions,
  didLastTranslateAbort,
  dismissSubtitleToast,
  extractYouTubeVideoId,
  getActiveVideoElement,
  getSessionToken,
  installSubtitleInterceptor,
  isFrontendMastersHost,
  orderItemsByPlaybackTime,
  parseVTT,
  parseYouTube,
  parseYouTubeXml,
  processTrackElement,
  processVideoTextTracks,
  reconstructVTT,
  reconstructYouTube,
  reconstructYouTubeXml,
  restoreSubtitle,
  scanVideoInfo,
  scrapeFrontendMastersTranscript,
  setupTrackInterceptor,
  showSubtitleStatus,
  TIMED_OVERLAY_ACTIVE_CLASS,
  TIMED_OVERLAY_ID,
  TIMED_OVERLAY_STYLE_ID,
  translateSubtitleChunks,
  type GenericCaptionObserverController,
  type GenericDomCaptionDetection,
  type ParsedVTTBlock,
  type ParsedVTTResult,
  type ParsedYouTubeResult,
  type ParsedYouTubeXmlCue,
  type ParsedYouTubeXmlResult,
  type SubtitleApiClient,
  type SubtitleTranslatorCallbacks,
  type TimedCaptionOverlayController,
  type TimedSubtitleItem,
  type TranslateSubtitleChunksOptions,
  type YouTubeCaptionObserverController,
  type YouTubeDomCaptionDetection,
  type YouTubeSubtitleData,
  type YouTubeSubtitleEvent,
  type YouTubeSubtitleSegment,
};

function handshakeMainWorldInterceptor(sessionToken: string): boolean {
  if (typeof document === 'undefined' || typeof window === 'undefined') return false;
  const root = document.documentElement;
  if (
    !root ||
    typeof root.setAttribute !== 'function' ||
    typeof root.getAttribute !== 'function' ||
    typeof window.dispatchEvent !== 'function' ||
    typeof Event !== 'function'
  ) {
    return false;
  }

  root.removeAttribute?.(INTERCEPTOR_ACK_ATTR);
  root.setAttribute(INTERCEPTOR_INIT_TOKEN_ATTR, sessionToken);
  try {
    window.dispatchEvent(new Event(INTERCEPTOR_INIT_EVENT));
  } finally {
    root.removeAttribute?.(INTERCEPTOR_INIT_TOKEN_ATTR);
  }

  const acked = root.getAttribute(INTERCEPTOR_ACK_ATTR) === '1';
  if (acked) {
    root.removeAttribute?.(INTERCEPTOR_ACK_ATTR);
    const win = getMarsWindow();
    win._marsSubtitleInterceptorInjected = true;
  }
  return acked;
}

/**
 * Handshakes with the static MAIN-world interceptor content script, falling back
 * to WXT's `injectScript('/interceptor.js')` when needed.
 */
export async function injectSubtitleInterceptor(): Promise<void> {
  if (typeof document === 'undefined') return;
  const sessionToken = getSessionToken();
  const win = getMarsWindow();
  win.marsVideoInfo = win.marsVideoInfo || {};

  if (handshakeMainWorldInterceptor(sessionToken)) {
    return;
  }

  if (document.getElementById('mars-subtitle-interceptor')) return;

  try {
    const injected = await injectScript('/interceptor.js', {
      keepInDom: true,
      modifyScript: (script) => {
        script.id = 'mars-subtitle-interceptor';
        script.dataset.marsToken = sessionToken;
      },
    });
    injected?.script?.remove?.();
    console.log('[Mars Translator] 💉 Interceptor script disuntikkan ke halaman.');
  } catch (error) {
    console.warn('[Mars Translator] Gagal menyuntikkan interceptor:', error);
  }
}

/**
 * Initializes subtitle interception, track observation, live YouTube DOM caption fallback,
 * transcript scraping, and message listeners.
 * Returns a cleanup callback to tear down observers, timers, and listeners.
 */
export function initSubtitleTranslator(
  callbacks: SubtitleTranslatorCallbacks = {},
): () => void {
  const win = getMarsWindow();
  const sessionToken = getSessionToken();
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsSubtitleEnabled = false;
  win.marsSubtitleDetected = win.marsSubtitleDetected ?? false;
  win.marsSubtitleDetectedType = win.marsSubtitleDetectedType ?? null;

  const isYouTube = detectPlatformFromHost() === 'youtube';
  let subtitleTranslationEnabled = false;
  let subtitleToggleEpoch = 0;
  let activeTranslateAbortController: AbortController | null = null;
  let trackTranslateAbortController: AbortController | null = null;
  let ytCaptionObserver: YouTubeCaptionObserverController | null = null;
  let timedOverlay: TimedCaptionOverlayController | null = null;
  let genericCaptionObserver: GenericCaptionObserverController | null = null;
  let lastYouTubeVideoId = extractYouTubeVideoId();
  let streamSeq = 0;

  const trackedNonYtVideos = new Set<HTMLVideoElement>();
  const trackedTextTrackLists = new Set<TextTrackList>();
  const trackedTextTracks = new Set<TextTrack>();
  let nonYtPopstateAttached = false;
  let nonYtCueDebounceTimer: ReturnType<typeof setTimeout> | null = null;
  let nonYtSourceDebounceTimer: ReturnType<typeof setTimeout> | null = null;

  interface ActiveSubtitleStreamState {
    streamId: number;
    url: string;
    videoId: string | null;
    allItems: TimedSubtitleItem[];
    translatedIds: Set<string>;
    pendingTextCounts: Map<string, number>;
    waveController: AbortController | null;
    videoEl: HTMLVideoElement | null;
    seekedHandler: (() => void) | null;
    seekDebounceTimer: ReturnType<typeof setTimeout> | null;
    stopped: boolean;
  }

  function normalizeStreamTextKey(text: string): string {
    return String(text ?? '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  let activeStream: ActiveSubtitleStreamState | null = null;

  function detachStreamSeekListener(state: ActiveSubtitleStreamState): void {
    if (state.seekDebounceTimer) {
      clearTimeout(state.seekDebounceTimer);
      state.seekDebounceTimer = null;
    }
    if (state.videoEl && state.seekedHandler) {
      state.videoEl.removeEventListener?.('seeked', state.seekedHandler);
      state.seekedHandler = null;
    }
    state.videoEl = null;
  }

  function stopActiveSubtitleStream(): void {
    const state = activeStream;
    if (!state) return;
    state.stopped = true;
    activeStream = null;
    detachStreamSeekListener(state);
    if (state.waveController) {
      state.waveController.abort();
      state.waveController = null;
    }
  }

  function isEffectiveMainWorldEnabled(): boolean {
    if (!subtitleTranslationEnabled) return false;
    if (isYouTube && extractYouTubeVideoId() === null) return false;
    return true;
  }

  function syncMainWorldSubtitleEnabled(enabled: boolean): void {
    window.postMessage(
      {
        type: 'MARS_SET_SUBTITLE_ENABLED',
        enabled,
        token: sessionToken,
      },
      '*',
    );
  }

  function cancelActiveSubtitleTranslation(): void {
    stopActiveSubtitleStream();
    if (activeTranslateAbortController) {
      activeTranslateAbortController.abort();
      activeTranslateAbortController = null;
    }
    if (trackTranslateAbortController) {
      trackTranslateAbortController.abort();
      trackTranslateAbortController = null;
    }
    dismissSubtitleToast(true);
    if (win.marsVideoInfo?.subtitleStatus === 'translating') {
      win.marsVideoInfo.subtitleStatus = 'idle';
    }
  }

  async function runProgressiveYouTubeStream(
    url: string,
    content: string,
    subtitleType: string,
    loadMethod: string | undefined,
    incomingVideoId: string | undefined,
  ): Promise<void> {
    const activeYtVideoId = isYouTube ? extractYouTubeVideoId() : null;
    const reqYtVideoId = isYouTube ? incomingVideoId || extractTimedtextVideoId(url) : null;
    const blockedByPolicy =
      !subtitleTranslationEnabled ||
      (isYouTube && !activeYtVideoId) ||
      (isYouTube && Boolean(reqYtVideoId) && reqYtVideoId !== activeYtVideoId) ||
      isIndonesianSubtitleUrl(url);

    if (blockedByPolicy) {
      return;
    }

    let parsedItems: TimedSubtitleItem[] = [];
    if (subtitleType === 'youtube') {
      parsedItems = parseYouTube(content).items;
    } else if (subtitleType === 'youtube-xml') {
      parsedItems = parseYouTubeXml(content).items;
    } else if (subtitleType === 'vtt') {
      parsedItems = parseVTT(content).items;
    }

    const translatableItems = parsedItems.filter(
      (item) => item.text && item.text.trim().length > 0 && item.text.length <= MAX_TRANSLATE_ITEM_CHARS,
    );
    if (translatableItems.length === 0) {
      return;
    }

    stopActiveSubtitleStream();
    const startToggleEpoch = subtitleToggleEpoch;
    const myStreamToken = ++streamSeq;
    if (callbacks.ensureCacheHydrated) {
      await callbacks.ensureCacheHydrated().catch(() => {});
      if (
        !subtitleTranslationEnabled ||
        startToggleEpoch !== subtitleToggleEpoch ||
        myStreamToken !== streamSeq
      ) {
        return;
      }
    }
    const state: ActiveSubtitleStreamState = {
      streamId: myStreamToken,
      url,
      videoId: activeYtVideoId,
      allItems: translatableItems,
      translatedIds: new Set<string>(),
      pendingTextCounts: new Map<string, number>(),
      waveController: null,
      videoEl: null,
      seekedHandler: null,
      seekDebounceTimer: null,
      stopped: false,
    };

    if (isYouTube && timedOverlay) {
      timedOverlay.setCues(translatableItems, activeYtVideoId);
      timedOverlay.setEnabled(true);
    }

    for (const item of translatableItems) {
      const normalizedKey = normalizeStreamTextKey(item.text);
      const cached =
        ytCaptionObserver?.getCachedTranslation(item.text) ??
        callbacks.lookupLocalCache?.(item.text) ??
        (normalizedKey && normalizedKey !== item.text
          ? callbacks.lookupLocalCache?.(normalizedKey) ?? undefined
          : undefined);
      if (cached) {
        state.translatedIds.add(item.id);
        timedOverlay?.setTranslation(item.id, cached);
        ytCaptionObserver?.ingestStreamTranslation(item.text, cached);
      } else if (normalizedKey) {
        state.pendingTextCounts.set(
          normalizedKey,
          (state.pendingTextCounts.get(normalizedKey) ?? 0) + 1,
        );
      }
    }

    activeStream = state;
    win.marsSubtitleDetected = true;
    win.marsSubtitleDetectedType = subtitleType;
    win.marsVideoInfo = win.marsVideoInfo || {};
    win.marsVideoInfo.platform = isYouTube
      ? 'youtube'
      : win.marsVideoInfo.platform || detectPlatformFromHost();
    win.marsVideoInfo.subtitleDetected = true;
    win.marsVideoInfo.subtitleFormat = subtitleType;
    win.marsVideoInfo.subtitleLoadMethod = loadMethod || win.marsVideoInfo.subtitleLoadMethod || 'xhr';
    win.marsVideoInfo.subtitleStatus = 'translating';

    if (state.translatedIds.size >= state.allItems.length) {
      win.marsVideoInfo.subtitleStatus = 'done';
      showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
      if (activeStream === state) {
        activeStream = null;
      }
      return;
    }

    let reprioritizePending = false;
    let currentWaveHeadId: string | null = null;
    let currentWaveHeadStartMs: number | null = null;
    let currentWaveChunkIds = new Set<string>();
    let hadFatalError = false;
    const nowPerf = (): number =>
      typeof performance !== 'undefined' && typeof performance.now === 'function'
        ? performance.now()
        : Date.now();
    const metricsHost = globalThis as typeof globalThis & {
      __marsSubtitleMetrics?: {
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
      };
    };
    const ensureMetrics = () => {
      if (!metricsHost.__marsSubtitleMetrics) {
        metricsHost.__marsSubtitleMetrics = {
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
      return metricsHost.__marsSubtitleMetrics;
    };
    const streamStartPerfMs = nowPerf();
    let recordedTtfc = false;
    let pendingSeekPerfMs: number | null = null;
    let pendingSeekTargetId: string | null = null;

    const SEEK_DEBOUNCE_MS = 150;
    const SEEK_LOOKBEHIND_MS = 5000;
    const SEEK_IN_FLIGHT_SKIP_MS = 10000;

    const attachSeekListenerIfAvailable = (): void => {
      if (state.stopped || activeStream !== state) return;
      const videoEl = getActiveVideoElement();
      if (!videoEl || videoEl === state.videoEl) return;
      if (typeof videoEl.addEventListener !== 'function') return;

      detachStreamSeekListener(state);
      const onSeeked = (): void => {
        if (state.stopped || activeStream !== state) return;
        if (state.seekDebounceTimer) {
          clearTimeout(state.seekDebounceTimer);
        }
        state.seekDebounceTimer = setTimeout(() => {
          state.seekDebounceTimer = null;
          if (state.stopped || activeStream !== state) return;
          const activeVideo = state.videoEl ?? getActiveVideoElement();
          const currentSec =
            activeVideo && typeof activeVideo.currentTime === 'number' && Number.isFinite(activeVideo.currentTime)
              ? activeVideo.currentTime
              : 0;
          const seekMs = Math.max(0, Math.round(currentSec * 1000));
          const thresholdMs = Math.max(0, seekMs - SEEK_LOOKBEHIND_MS);

          const firstNearSeek = state.allItems.find(
            (item) => typeof item.startMs === 'number' && item.startMs >= thresholdMs,
          );
          const firstAfterSeek = state.allItems.find(
            (item) => typeof item.startMs === 'number' && item.startMs >= seekMs,
          );

          const targetCue =
            firstNearSeek && !state.translatedIds.has(firstNearSeek.id)
              ? firstNearSeek
              : firstAfterSeek && !state.translatedIds.has(firstAfterSeek.id)
                ? firstAfterSeek
                : null;

          if (!targetCue || targetCue.id === currentWaveHeadId) {
            return;
          }

          if (
            currentWaveChunkIds.has(targetCue.id) &&
            typeof targetCue.startMs === 'number' &&
            currentWaveHeadStartMs !== null &&
            Math.abs(targetCue.startMs - currentWaveHeadStartMs) <= SEEK_IN_FLIGHT_SKIP_MS
          ) {
            ensureMetrics().seekAbortsSkipped += 1;
            return;
          }

          ensureMetrics().seekAborts += 1;
          pendingSeekPerfMs = nowPerf();
          pendingSeekTargetId = targetCue.id;
          reprioritizePending = true;
          state.waveController?.abort();
        }, SEEK_DEBOUNCE_MS);
      };

      state.videoEl = videoEl;
      state.seekedHandler = onSeeked;
      videoEl.addEventListener('seeked', onSeeked);
    };

    attachSeekListenerIfAvailable();
    showSubtitleStatus('Streaming Subtitle...', 0);

    try {
      while (
        !state.stopped &&
        activeStream === state &&
        subtitleTranslationEnabled &&
        startToggleEpoch === subtitleToggleEpoch
      ) {
        attachSeekListenerIfAvailable();
        const remaining = state.allItems.filter((item) => !state.translatedIds.has(item.id));
        if (remaining.length === 0) {
          break;
        }

        const activeVideo = state.videoEl ?? getActiveVideoElement();
        const currentTimeMs =
          activeVideo && typeof activeVideo.currentTime === 'number' && Number.isFinite(activeVideo.currentTime)
            ? Math.max(0, Math.round(activeVideo.currentTime * 1000))
            : 0;
        const ordered = orderItemsByPlaybackTime(remaining, currentTimeMs, SEEK_LOOKBEHIND_MS);
        currentWaveHeadId = ordered[0]?.id ?? null;
        currentWaveHeadStartMs =
          typeof ordered[0]?.startMs === 'number' ? ordered[0].startMs : null;
        currentWaveChunkIds = new Set<string>();

        const waveController = new AbortController();
        state.waveController = waveController;
        reprioritizePending = false;

        const translatedMap = await translateSubtitleChunks(
          ordered,
          url,
          callbacks,
          undefined,
          waveController.signal,
          {
            microBatchSize: 5,
            progressOffset: state.translatedIds.size,
            progressTotal: state.allItems.length,
            statusLabel: 'Streaming Subtitle...',
            onChunkStart: (chunk) => {
              currentWaveChunkIds = new Set(chunk.map((c) => c.id));
              currentWaveHeadStartMs =
                typeof chunk[0]?.startMs === 'number' ? chunk[0].startMs : currentWaveHeadStartMs;
            },
            onItemTranslated: (item, translatedText) => {
              if (state.stopped || activeStream !== state) return;
              if (!recordedTtfc) {
                recordedTtfc = true;
                ensureMetrics().ttfcMs = Math.round(nowPerf() - streamStartPerfMs);
              }
              if (pendingSeekTargetId === item.id && pendingSeekPerfMs !== null) {
                ensureMetrics().lastSeekToCaptionMs = Math.round(nowPerf() - pendingSeekPerfMs);
                pendingSeekPerfMs = null;
                pendingSeekTargetId = null;
              }
              if (!state.translatedIds.has(item.id)) {
                state.translatedIds.add(item.id);
                const key = normalizeStreamTextKey(item.text);
                if (key) {
                  const prev = state.pendingTextCounts.get(key) ?? 0;
                  if (prev <= 1) {
                    state.pendingTextCounts.delete(key);
                  } else {
                    state.pendingTextCounts.set(key, prev - 1);
                  }
                }
              }
              timedOverlay?.setTranslation(item.id, translatedText);
              ytCaptionObserver?.ingestStreamTranslation(item.text, translatedText);
              callbacks.onPrefillCache?.(item.text, translatedText);
            },
          },
        );

        if (state.waveController === waveController) {
          state.waveController = null;
        }

        if (state.stopped || activeStream !== state || !subtitleTranslationEnabled || startToggleEpoch !== subtitleToggleEpoch) {
          break;
        }

        if (reprioritizePending) {
          continue;
        }

        const wasAborted = abortedTranslationMaps.has(translatedMap) || waveController.signal.aborted;
        if (wasAborted) {
          hadFatalError = true;
          break;
        }

        // Wave completed normally across all remaining items.
        break;
      }

      if (
        !state.stopped &&
        activeStream === state &&
        subtitleTranslationEnabled &&
        startToggleEpoch === subtitleToggleEpoch
      ) {
        if (hadFatalError) {
          win.marsVideoInfo.subtitleStatus = 'error';
        } else {
          win.marsVideoInfo.subtitleStatus = 'done';
          showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
        }
      }
    } catch (err) {
      if (!state.stopped && activeStream === state) {
        console.error('[Mars Translator] Error saat streaming subtitle:', err);
        win.marsVideoInfo = win.marsVideoInfo || {};
        win.marsVideoInfo.subtitleStatus = 'error';
        showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);
      }
    } finally {
      detachStreamSeekListener(state);
      if (state.waveController) {
        state.waveController = null;
      }
      if (activeStream === state) {
        activeStream = null;
      }
    }
  }

  const messageListener = async (event: MessageEvent): Promise<void> => {
    if (event.source !== window || !event.data) return;
    if (!sessionToken || event.data.token !== sessionToken) return;

    if (event.data.type === 'MARS_INTERCEPTOR_READY') {
      win._marsSubtitleInterceptorInjected = true;
      win.marsVideoInfo = win.marsVideoInfo || {};
      if (typeof event.data.platform === 'string' && event.data.platform) {
        win.marsVideoInfo.platform = event.data.platform;
      }
      syncMainWorldSubtitleEnabled(isEffectiveMainWorldEnabled());
      return;
    }

    if (event.data.type === 'MARS_CACHE_CLEARED') {
      ytCaptionObserver?.clearCache();
      genericCaptionObserver?.clearCache();
      return;
    }

    if (event.data.type === 'MARS_STREAM_SUBTITLE') {
      const { url, content, subtitleType, loadMethod, videoId } = event.data as {
        url: string;
        content: string;
        subtitleType: string;
        loadMethod?: string;
        videoId?: string;
      };
      await runProgressiveYouTubeStream(url, content, subtitleType, loadMethod, videoId);
      return;
    }

    if (event.data.type === 'MARS_TRANSLATE_SUBTITLE') {
      const { url, content, subtitleType, loadMethod } = event.data as {
        url: string;
        content: string;
        subtitleType: string;
        loadMethod?: string;
      };

      const activeYtVideoId = isYouTube ? extractYouTubeVideoId() : null;
      const reqYtVideoId = isYouTube ? extractTimedtextVideoId(url) : null;
      const blockedByPolicy =
        !subtitleTranslationEnabled ||
        (isYouTube && !activeYtVideoId) ||
        (isYouTube && Boolean(reqYtVideoId) && reqYtVideoId !== activeYtVideoId) ||
        isIndonesianSubtitleUrl(url);

      if (blockedByPolicy) {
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
        return;
      }

      console.log(
        `[Mars Translator] 📝 Memproses subtitle (${subtitleType}) untuk: ${url}`,
      );

      let requestController: AbortController | null = null;
      try {
        let parsedItems: TranslateItem[] = [];
        let structure: ParsedVTTBlock[] | null = null;
        let parsedData: YouTubeSubtitleData | null = null;
        let parsedXml: ParsedYouTubeXmlResult | null = null;

        if (subtitleType === 'vtt') {
          const parsed = parseVTT(content);
          parsedItems = parsed.items;
          structure = parsed.structure;
        } else if (subtitleType === 'youtube') {
          const parsed = parseYouTube(content);
          parsedItems = parsed.items;
          parsedData = parsed.data;
        } else if (subtitleType === 'youtube-xml') {
          const parsed = parseYouTubeXml(content);
          parsedItems = parsed.items;
          parsedXml = parsed;
        } else if (subtitleType === 'cue') {
          const trimmed = String(content ?? '').trim();
          if (trimmed) {
            parsedItems = [{ id: 'cue_0', text: trimmed }];
          }
        } else if (subtitleType === 'cue-batch') {
          try {
            const parsed = JSON.parse(content) as unknown;
            if (Array.isArray(parsed)) {
              parsedItems = parsed
                .filter(
                  (entry): entry is TranslateItem =>
                    Boolean(
                      entry &&
                        typeof entry === 'object' &&
                        typeof (entry as TranslateItem).id === 'string' &&
                        typeof (entry as TranslateItem).text === 'string' &&
                        (entry as TranslateItem).text.trim().length > 0,
                    ),
                )
                .map((entry) => ({ id: entry.id, text: entry.text }));
            }
          } catch {
            parsedItems = [];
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

        if (subtitleType !== 'cue' && subtitleType !== 'cue-batch' && activeTranslateAbortController) {
          activeTranslateAbortController.abort();
        }
        requestController = new AbortController();
        activeTranslateAbortController = requestController;

        win.marsSubtitleDetected = true;
        win.marsSubtitleDetectedType = subtitleType;
        win.marsVideoInfo = win.marsVideoInfo || {};
        win.marsVideoInfo.subtitleDetected = true;
        win.marsVideoInfo.subtitleFormat = subtitleType;
        win.marsVideoInfo.subtitleLoadMethod =
          loadMethod || win.marsVideoInfo.subtitleLoadMethod || 'fetch';
        win.marsVideoInfo.subtitleStatus = 'translating';

        if (subtitleType !== 'cue' && subtitleType !== 'cue-batch') {
          showSubtitleStatus('Memulai Pre-Fetch Subtitle...', 0);
        }

        const sendProgressHeartbeat = (): void => {
          window.postMessage(
            {
              type: 'MARS_SUBTITLE_PROGRESS',
              originalUrl: url,
              token: sessionToken,
            },
            '*',
          );
        };

        const translatedMap = await translateSubtitleChunks(
          parsedItems,
          url,
          callbacks,
          sendProgressHeartbeat,
          requestController.signal,
        );

        const intentionallyCancelled =
          requestController.signal.aborted || !subtitleTranslationEnabled;
        if (intentionallyCancelled) {
          if (win.marsVideoInfo?.subtitleStatus === 'translating') {
            win.marsVideoInfo.subtitleStatus = 'idle';
          }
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
          return;
        }

        let translatedContent = content;
        if (subtitleType === 'vtt' && structure) {
          translatedContent = reconstructVTT(structure, translatedMap);
        } else if (subtitleType === 'youtube' && parsedData) {
          translatedContent = reconstructYouTube(parsedData, translatedMap);
        } else if (subtitleType === 'youtube-xml' && parsedXml) {
          translatedContent = reconstructYouTubeXml(parsedXml, translatedMap);
        } else if (subtitleType === 'cue') {
          translatedContent = translatedMap.cue_0 ?? content;
        } else if (subtitleType === 'cue-batch') {
          translatedContent = JSON.stringify(translatedMap);
        }

        const wasAborted = abortedTranslationMaps.has(translatedMap);
        win.marsVideoInfo.subtitleStatus = wasAborted ? 'error' : 'done';
        if (!wasAborted && subtitleType !== 'cue' && subtitleType !== 'cue-batch') {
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
      } finally {
        if (requestController && activeTranslateAbortController === requestController) {
          activeTranslateAbortController = null;
        }
      }
    }
  };

  // Register message + reverse-handshake listeners BEFORE handshake/injection
  // so token exchange succeeds regardless of whether MAIN or ISOLATED runs first.
  window.addEventListener('message', messageListener);
  const onMainWorldTokenRequest = (): void => {
    if (handshakeMainWorldInterceptor(sessionToken)) {
      window.removeEventListener(INTERCEPTOR_REQUEST_EVENT, onMainWorldTokenRequest);
      syncMainWorldSubtitleEnabled(isEffectiveMainWorldEnabled());
    }
  };
  window.addEventListener(INTERCEPTOR_REQUEST_EVENT, onMainWorldTokenRequest);

  let fallbackInjectTimer: ReturnType<typeof setTimeout> | null = null;
  if (handshakeMainWorldInterceptor(sessionToken)) {
    window.removeEventListener(INTERCEPTOR_REQUEST_EVENT, onMainWorldTokenRequest);
    syncMainWorldSubtitleEnabled(isEffectiveMainWorldEnabled());
  } else {
    fallbackInjectTimer = setTimeout(() => {
      fallbackInjectTimer = null;
      if (!win._marsSubtitleInterceptorInjected) {
        void injectSubtitleInterceptor();
      }
    }, 0);
  }

  const trackObserver = setupTrackInterceptor(
    callbacks,
    () => subtitleTranslationEnabled,
    () => trackTranslateAbortController?.signal,
  );

  const handleYouTubeVideoChange = (): void => {
    const nextVideoId = extractYouTubeVideoId();
    if (nextVideoId === lastYouTubeVideoId) return;
    lastYouTubeVideoId = nextVideoId;
    cancelActiveSubtitleTranslation();
    timedOverlay?.clear();
    clearSubtitleCache();
    win.marsSubtitleDetected = false;
    win.marsSubtitleDetectedType = null;
    win.marsNetworkTranslatedVideoId = null;
    win.marsVideoInfo = {
      platform: 'youtube',
      subtitleDetected: false,
      subtitleFormat: null,
      subtitleLoadMethod: null,
      subtitleStatus: 'idle',
    };
    if (!nextVideoId) {
      syncMainWorldSubtitleEnabled(false);
      ytCaptionObserver?.setEnabled(false);
      ytCaptionObserver?.resetForVideo(null);
      dismissSubtitleToast(true);
    } else {
      syncMainWorldSubtitleEnabled(subtitleTranslationEnabled);
      ytCaptionObserver?.resetForVideo(nextVideoId);
      if (subtitleTranslationEnabled) {
        ytCaptionObserver?.setEnabled(true);
      }
    }
  };

  const onNonYouTubeCueOrTrackChange = (): void => {
    if (!subtitleTranslationEnabled) return;
    attachNonYouTubeListeners();
    if (nonYtCueDebounceTimer) clearTimeout(nonYtCueDebounceTimer);
    nonYtCueDebounceTimer = setTimeout(() => {
      nonYtCueDebounceTimer = null;
      if (!subtitleTranslationEnabled) return;
      attachNonYouTubeListeners();
      void processVideoTextTracks(callbacks, trackTranslateAbortController?.signal);
    }, 80);
  };

  const onNonYouTubeVideoSourceChange = (): void => {
    if (!subtitleTranslationEnabled) return;
    if (nonYtSourceDebounceTimer) clearTimeout(nonYtSourceDebounceTimer);
    nonYtSourceDebounceTimer = setTimeout(() => {
      nonYtSourceDebounceTimer = null;
      if (!subtitleTranslationEnabled) return;

      if (trackTranslateAbortController) {
        trackTranslateAbortController.abort();
      }
      trackTranslateAbortController = new AbortController();
      const nextSignal = trackTranslateAbortController.signal;

      attachNonYouTubeListeners();
      genericCaptionObserver?.resetForVideo();
      genericCaptionObserver?.scanAndTranslate();

      if (typeof document !== 'undefined' && typeof document.querySelectorAll === 'function') {
        document.querySelectorAll('track').forEach((track) => {
          const status = track.getAttribute('data-mars-translated');
          if (status === 'restored' || status === 'error' || status === 'empty') {
            track.removeAttribute('data-mars-translated');
          }
          void processTrackElement(track as HTMLTrackElement, callbacks, nextSignal);
        });
      }
      void processVideoTextTracks(callbacks, nextSignal);
      if (isFrontendMastersHost(location.hostname)) {
        runFmScrapeOnce(nextSignal);
        ensureFmPoll();
      }
    }, 150);
  };

  function attachNonYouTubeListeners(): void {
    if (isYouTube || !subtitleTranslationEnabled) return;

    if (!nonYtPopstateAttached && typeof window.addEventListener === 'function') {
      window.addEventListener('popstate', onNonYouTubeVideoSourceChange);
      nonYtPopstateAttached = true;
    }

    if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
      return;
    }

    document.querySelectorAll('video').forEach((node) => {
      const video = node as HTMLVideoElement;
      if (!trackedNonYtVideos.has(video) && typeof video.addEventListener === 'function') {
        video.addEventListener('loadedmetadata', onNonYouTubeVideoSourceChange);
        video.addEventListener('emptied', onNonYouTubeVideoSourceChange);
        trackedNonYtVideos.add(video);
      }

      const textTracks = video.textTracks;
      if (!textTracks) return;

      if (
        !trackedTextTrackLists.has(textTracks) &&
        typeof textTracks.addEventListener === 'function'
      ) {
        textTracks.addEventListener('addtrack', onNonYouTubeCueOrTrackChange);
        textTracks.addEventListener('change', onNonYouTubeCueOrTrackChange);
        trackedTextTrackLists.add(textTracks);
      }

      for (let i = 0; i < textTracks.length; i += 1) {
        const tt = textTracks[i];
        if (!tt || trackedTextTracks.has(tt)) continue;
        if (typeof tt.addEventListener === 'function') {
          tt.addEventListener('cuechange', onNonYouTubeCueOrTrackChange);
          trackedTextTracks.add(tt);
        }
      }
    });
  }

  function detachNonYouTubeListeners(): void {
    if (nonYtCueDebounceTimer) {
      clearTimeout(nonYtCueDebounceTimer);
      nonYtCueDebounceTimer = null;
    }
    if (nonYtSourceDebounceTimer) {
      clearTimeout(nonYtSourceDebounceTimer);
      nonYtSourceDebounceTimer = null;
    }

    trackedNonYtVideos.forEach((video) => {
      video.removeEventListener?.('loadedmetadata', onNonYouTubeVideoSourceChange);
      video.removeEventListener?.('emptied', onNonYouTubeVideoSourceChange);
    });
    trackedNonYtVideos.clear();

    trackedTextTrackLists.forEach((trackList) => {
      trackList.removeEventListener?.('addtrack', onNonYouTubeCueOrTrackChange);
      trackList.removeEventListener?.('change', onNonYouTubeCueOrTrackChange);
    });
    trackedTextTrackLists.clear();

    trackedTextTracks.forEach((tt) => {
      tt.removeEventListener?.('cuechange', onNonYouTubeCueOrTrackChange);
    });
    trackedTextTracks.clear();

    if (nonYtPopstateAttached && typeof window.removeEventListener === 'function') {
      window.removeEventListener('popstate', onNonYouTubeVideoSourceChange);
      nonYtPopstateAttached = false;
    }
  }

  if (isYouTube) {
    timedOverlay = createTimedCaptionOverlay();
    ytCaptionObserver = createYouTubeCaptionObserver({
      callbacks,
      isSubtitleEnabled: () => subtitleTranslationEnabled,
      shouldTranslate: () => subtitleTranslationEnabled,
      shouldPauseForOverlay: () =>
        Boolean(
          timedOverlay?.isHandlingCurrentPlayback() ||
            (activeStream &&
              !activeStream.stopped &&
              timedOverlay?.hasTimedCuesForVideo(extractYouTubeVideoId())),
        ),
      isTextPendingInStream: (text) => {
        if (!activeStream || activeStream.stopped) return false;
        const key = normalizeStreamTextKey(text);
        return key.length > 0 && (activeStream.pendingTextCounts.get(key) ?? 0) > 0;
      },
      isPassthroughActive: () => Date.now() < (win.marsSubtitlePassthroughUntil ?? 0),
    });

    window.addEventListener('yt-navigate-finish', handleYouTubeVideoChange);
    window.addEventListener('popstate', handleYouTubeVideoChange);
  } else {
    genericCaptionObserver = createGenericCaptionObserver({
      callbacks,
      isSubtitleEnabled: () => subtitleTranslationEnabled,
      isPassthroughActive: () => Date.now() < (win.marsSubtitlePassthroughUntil ?? 0),
    });
  }

  let fmIntervalId: ReturnType<typeof setInterval> | null = null;
  let fmScrapedDoneHref: string | null = null;
  let fmScrapeInFlight = false;

  function stopFmPoll(): void {
    if (fmIntervalId) {
      clearInterval(fmIntervalId);
      fmIntervalId = null;
    }
  }

  function runFmScrapeOnce(signal?: AbortSignal): void {
    if (!subtitleTranslationEnabled || fmScrapeInFlight) return;
    if (!isFrontendMastersHost(location.hostname)) {
      stopFmPoll();
      return;
    }
    const href = typeof location !== 'undefined' ? location.href : '';
    if (href && fmScrapedDoneHref === href) {
      stopFmPoll();
      return;
    }
    const lineCount =
      typeof document !== 'undefined' && typeof document.querySelectorAll === 'function'
        ? document.querySelectorAll('div.transcripts a.line').length
        : 0;
    if (lineCount < 5) return;

    fmScrapeInFlight = true;
    void scrapeFrontendMastersTranscript(
      callbacks,
      () => subtitleTranslationEnabled,
      signal ?? trackTranslateAbortController?.signal,
    )
      .then(() => {
        if (!didLastTranslateAbort() && subtitleTranslationEnabled) {
          fmScrapedDoneHref = href;
          stopFmPoll();
        }
      })
      .finally(() => {
        fmScrapeInFlight = false;
      });
  }

  function ensureFmPoll(): void {
    if (!isFrontendMastersHost(location.hostname)) return;
    const href = typeof location !== 'undefined' ? location.href : '';
    if (href && fmScrapedDoneHref === href) {
      stopFmPoll();
      return;
    }
    if (fmIntervalId) return;
    fmIntervalId = setInterval(() => {
      if (!subtitleTranslationEnabled) return;
      runFmScrapeOnce();
    }, 3000);
  }

  ensureFmPoll();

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
    const message = rawMessage as { type?: string; enabled?: boolean } | undefined;
    if (message?.type === MESSAGE_TYPES.SET_SUBTITLE_ENABLED) {
      const nextEnabled = Boolean(message.enabled);
      if (nextEnabled && isYouTube && !extractYouTubeVideoId()) {
        sendResponse({
          ok: false,
          enabled: false,
          message: 'Buka halaman video terlebih dahulu untuk mengaktifkan subtitle.',
          info: scanVideoInfo(),
        });
        return false;
      }

      if (nextEnabled) {
        const enableEpoch = ++subtitleToggleEpoch;
        subtitleTranslationEnabled = true;
        win.marsSubtitleEnabled = true;
        win.marsSubtitlePassthroughUntil = 0;
        syncMainWorldSubtitleEnabled(true);

        const activateSubtitleLayer = (): void => {
          if (!subtitleTranslationEnabled || enableEpoch !== subtitleToggleEpoch) return;
          if (isYouTube) {
            const activeYtId = extractYouTubeVideoId();
            if (!activeYtId) return;
            lastYouTubeVideoId = activeYtId;
            timedOverlay?.setEnabled(true);
            ytCaptionObserver?.setEnabled(true);
          } else {
            if (trackTranslateAbortController) {
              trackTranslateAbortController.abort();
            }
            trackTranslateAbortController = new AbortController();
            const trackSignal = trackTranslateAbortController.signal;

            if (typeof document !== 'undefined' && typeof document.querySelectorAll === 'function') {
              document.querySelectorAll('track').forEach((track) => {
                const status = track.getAttribute('data-mars-translated');
                if (status === 'restored' || status === 'error' || status === 'empty') {
                  track.removeAttribute('data-mars-translated');
                }
                void processTrackElement(track as HTMLTrackElement, callbacks, trackSignal);
              });
            }

            void processVideoTextTracks(callbacks, trackSignal);
            genericCaptionObserver?.setEnabled(true);
            attachNonYouTubeListeners();

            if (isFrontendMastersHost(location.hostname)) {
              runFmScrapeOnce(trackSignal);
              ensureFmPoll();
            }
          }
        };

        if (callbacks.ensureCacheHydrated) {
          void callbacks.ensureCacheHydrated().catch(() => {}).finally(activateSubtitleLayer);
        } else {
          activateSubtitleLayer();
        }

        const info = scanVideoInfo();
        info.detected = Boolean(win.marsSubtitleDetected || info.subtitleDetected);
        info.type =
          win.marsSubtitleDetectedType ||
          (info.subtitleDetected ? info.subtitleFormat || 'unknown' : 'unknown');

        sendResponse({ ok: true, enabled: true, info });
        return false;
      }

      const disableEpoch = ++subtitleToggleEpoch;
      subtitleTranslationEnabled = false;
      win.marsSubtitleEnabled = false;
      fmScrapedDoneHref = null;
      stopFmPoll();
      detachNonYouTubeListeners();
      cancelActiveSubtitleTranslation();
      timedOverlay?.clear();
      syncMainWorldSubtitleEnabled(false);
      clearSubtitleCache();
      ytCaptionObserver?.setEnabled(false);
      ytCaptionObserver?.restoreCaptions();
      ytCaptionObserver?.clearCache();
      genericCaptionObserver?.setEnabled(false);
      genericCaptionObserver?.restoreCaptions();
      genericCaptionObserver?.clearCache();

      restoreSubtitle(() => disableEpoch === subtitleToggleEpoch)
        .then(() => {
          if (disableEpoch !== subtitleToggleEpoch) {
            win.marsSubtitlePassthroughUntil = 0;
            win.marsSubtitleEnabled = subtitleTranslationEnabled;
            syncMainWorldSubtitleEnabled(isEffectiveMainWorldEnabled());
            sendResponse({ ok: true, enabled: subtitleTranslationEnabled, info: scanVideoInfo() });
            return;
          }
          win.marsSubtitleEnabled = false;
          const info = scanVideoInfo();
          info.detected = Boolean(win.marsSubtitleDetected || info.subtitleDetected);
          info.type =
            win.marsSubtitleDetectedType ||
            (info.subtitleDetected ? info.subtitleFormat || 'unknown' : 'unknown');
          sendResponse({ ok: true, enabled: false, info });
        })
        .catch((err: unknown) => {
          sendResponse({
            ok: false,
            enabled: false,
            error: err instanceof Error ? err.message : String(err),
          });
        });
      return true;
    }

    if (message?.type === MESSAGE_TYPES.CHECK_SUBTITLE_STATUS) {
      if (isYouTube) {
        handleYouTubeVideoChange();
        if (subtitleTranslationEnabled) {
          ytCaptionObserver?.scanAndTranslate();
        }
      } else if (subtitleTranslationEnabled) {
        attachNonYouTubeListeners();
        genericCaptionObserver?.scanAndTranslate();
        void processVideoTextTracks(callbacks, trackTranslateAbortController?.signal);
      }
      const info = scanVideoInfo();

      info.detected = Boolean(win.marsSubtitleDetected || info.subtitleDetected);
      info.type =
        win.marsSubtitleDetectedType ||
        (info.subtitleDetected ? info.subtitleFormat || 'unknown' : 'unknown');

      sendResponse(info);
      return false;
    }

    if (message?.type === MESSAGE_TYPES.RESTORE_SUBTITLE) {
      const restoreEpoch = ++subtitleToggleEpoch;
      subtitleTranslationEnabled = false;
      win.marsSubtitleEnabled = false;
      fmScrapedDoneHref = null;
      stopFmPoll();
      detachNonYouTubeListeners();
      cancelActiveSubtitleTranslation();
      timedOverlay?.clear();
      syncMainWorldSubtitleEnabled(false);
      ytCaptionObserver?.setEnabled(false);
      ytCaptionObserver?.restoreCaptions();
      ytCaptionObserver?.clearCache();
      genericCaptionObserver?.setEnabled(false);
      genericCaptionObserver?.restoreCaptions();
      genericCaptionObserver?.clearCache();
      restoreSubtitle(() => restoreEpoch === subtitleToggleEpoch)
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
    detachNonYouTubeListeners();
    cancelActiveSubtitleTranslation();
    window.removeEventListener('message', messageListener);
    window.removeEventListener(INTERCEPTOR_REQUEST_EVENT, onMainWorldTokenRequest);
    if (fallbackInjectTimer) {
      clearTimeout(fallbackInjectTimer);
      fallbackInjectTimer = null;
    }
    if (isYouTube) {
      window.removeEventListener('yt-navigate-finish', handleYouTubeVideoChange);
      window.removeEventListener('popstate', handleYouTubeVideoChange);
    }
    ytCaptionObserver?.dispose();
    ytCaptionObserver = null;
    timedOverlay?.dispose();
    timedOverlay = null;
    genericCaptionObserver?.dispose();
    genericCaptionObserver = null;
    trackObserver?.disconnect();
    stopFmPoll();
    runtime?.onMessage?.removeListener(runtimeMessageListener);
    dismissSubtitleToast(true);
  };
}
