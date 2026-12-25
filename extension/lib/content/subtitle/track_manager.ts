import { api as defaultApi } from '~/utils/api';
import {
  MAX_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_TRANSLATE_ITEM_CHARS,
} from '~/utils/constants';
import { shouldSkipTranslation } from '~/utils/language_detector';
import type {
  TranslateItem,
  VideoSubtitleInfo,
  VideoSubtitleTrackInfo,
} from '~/utils/types';
import { detectGenericDomCaptions } from './generic_caption_observer';
import { orderItemsByPlaybackTime } from './playback_priority';
import {
  abortedTranslationMaps,
  clearSubtitleCache,
  getMarsWindow,
  getSessionToken,
  isFrontendMastersHost,
  type SubtitleTranslatorCallbacks,
  type TimedSubtitleItem,
} from './shared';
import { showSubtitleStatus } from './toast_ui';
import { parseVTT, reconstructVTT } from './vtt_parser';
import { detectYouTubeDomCaptions, extractYouTubeVideoId } from './youtube_caption_observer';

export interface TranslateSubtitleChunksOptions {
  onItemTranslated?: (item: TranslateItem, translatedText: string) => void;
  onChunkStart?: (chunk: TimedSubtitleItem[]) => void;
  microBatchSize?: number;
  progressOffset?: number;
  progressTotal?: number;
  statusLabel?: string;
}

type MutableTextTrackCue = TextTrackCue & {
  text?: string;
  startTime?: number;
};

const DEFAULT_SUBTITLE_MICRO_BATCH_SIZE = 5;
const originalCueTextMap = new WeakMap<TextTrackCue, string>();
let translatedCueSet = new WeakSet<TextTrackCue>();
let inFlightCueSet = new WeakSet<TextTrackCue>();
let textTrackCueSeq = 0;

function normalizeCueMatchText(text: string): string {
  return String(text ?? '')
    .replace(/\s+/g, ' ')
    .trim();
}

function lookupLocalSubtitleCache(
  text: string,
  callbacks: SubtitleTranslatorCallbacks,
): string | null {
  if (!callbacks.lookupLocalCache) return null;
  const direct = callbacks.lookupLocalCache(text);
  if (direct) return direct;
  const collapsed = normalizeCueMatchText(text);
  if (collapsed && collapsed !== text) {
    return callbacks.lookupLocalCache(collapsed) ?? null;
  }
  return null;
}

function applyLiveCueTranslation(
  cue: MutableTextTrackCue,
  translatedText: string,
  callbacks: SubtitleTranslatorCallbacks,
): void {
  if (!originalCueTextMap.has(cue) && typeof cue.text === 'string') {
    originalCueTextMap.set(cue, cue.text);
  }
  const origText = originalCueTextMap.get(cue) ?? cue.text ?? '';
  cue.text = translatedText;
  translatedCueSet.add(cue);
  inFlightCueSet.delete(cue);
  if (origText && translatedText) {
    callbacks.onPrefillCache?.(origText, translatedText);
  }
}

function isSubtitleOrCaptionTrack(track: TextTrack | null | undefined): track is TextTrack {
  if (!track) return false;
  const kind = String(track.kind ?? '').toLowerCase();
  return kind === '' || kind === 'subtitles' || kind === 'captions';
}

function resetTranslatedCueTracking(): void {
  translatedCueSet = new WeakSet<TextTrackCue>();
  inFlightCueSet = new WeakSet<TextTrackCue>();
}

function matchVttItemsToLiveCues(
  items: TimedSubtitleItem[],
  cueList: MutableTextTrackCue[],
): Map<string, MutableTextTrackCue> {
  const matched = new Map<string, MutableTextTrackCue>();
  const usedCueIndices = new Set<number>();
  const normalizedCueTexts = cueList.map((cue) =>
    typeof cue?.text === 'string' ? normalizeCueMatchText(cue.text) : '',
  );
  const cueIndicesByNormText = new Map<string, number[]>();
  for (let i = 0; i < normalizedCueTexts.length; i += 1) {
    const norm = normalizedCueTexts[i]!;
    if (!norm) continue;
    const bucket = cueIndicesByNormText.get(norm);
    if (bucket) {
      bucket.push(i);
    } else {
      cueIndicesByNormText.set(norm, [i]);
    }
  }

  items.forEach((item, idx) => {
    const targetNorm = normalizeCueMatchText(item.text);
    if (!targetNorm) return;

    let matchIdx = -1;
    const candidates = cueIndicesByNormText.get(targetNorm);

    // Pass 1: exact normalized text + matching start time (within 250ms).
    if (candidates && typeof item.startMs === 'number') {
      for (const i of candidates) {
        if (usedCueIndices.has(i)) continue;
        const cue = cueList[i];
        if (
          typeof cue?.startTime === 'number' &&
          Math.abs(cue.startTime * 1000 - item.startMs) <= 250
        ) {
          matchIdx = i;
          break;
        }
      }
    }

    // Pass 2: exact normalized text in cue order.
    if (matchIdx === -1 && candidates) {
      for (const i of candidates) {
        if (usedCueIndices.has(i)) continue;
        matchIdx = i;
        break;
      }
    }

    // Pass 3: index + start time match (e.g. HTML/formatting tags stripped by browser VTT parser).
    if (
      matchIdx === -1 &&
      idx < cueList.length &&
      !usedCueIndices.has(idx) &&
      typeof item.startMs === 'number' &&
      typeof cueList[idx]?.startTime === 'number' &&
      Math.abs(cueList[idx]!.startTime! * 1000 - item.startMs) <= 250
    ) {
      matchIdx = idx;
    }

    if (matchIdx !== -1 && cueList[matchIdx]) {
      usedCueIndices.add(matchIdx);
      matched.set(item.id, cueList[matchIdx]!);
    }
  });

  return matched;
}

function restoreTextTrackCues(cues: TextTrackCueList | null | undefined): void {
  if (!cues) return;
  for (let i = 0; i < cues.length; i += 1) {
    const cue = cues[i] as MutableTextTrackCue | undefined;
    if (cue) {
      if (originalCueTextMap.has(cue)) {
        cue.text = originalCueTextMap.get(cue)!;
        originalCueTextMap.delete(cue);
      }
      translatedCueSet.delete(cue);
      inFlightCueSet.delete(cue);
    }
  }
}

function isAbortLikeError(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false;
  const e = err as { name?: unknown; code?: unknown };
  return e.name === 'AbortError' || e.code === 'ABORTED';
}

let fmScrapedHref: string | null = null;
let lastTranslateAborted = false;

/**
 * Returns whether the most recent `translateSubtitleChunks` call aborted early due to backend errors.
 */
export function didLastTranslateAbort(): boolean {
  return lastTranslateAborted;
}

/**
 * Translates parsed subtitle cue items in chunks of `MAX_BATCH_SIZE`, streaming progressively
 * over WebSocket (`translateBatchStream`) when supported by the API client.
 */
export async function translateSubtitleChunks(
  items: TimedSubtitleItem[],
  _url: string,
  callbacks: SubtitleTranslatorCallbacks = {},
  onChunkProgress?: () => void,
  signal?: AbortSignal,
  options: TranslateSubtitleChunksOptions = {},
): Promise<Record<string, string>> {
  lastTranslateAborted = false;
  const apiClient = callbacks.apiClient ?? defaultApi;
  const useStream = typeof apiClient.translateBatchStream === 'function';
  const microBatchSize = options.microBatchSize ?? DEFAULT_SUBTITLE_MICRO_BATCH_SIZE;
  const statusLabel =
    options.statusLabel ?? (useStream ? 'Streaming Subtitle...' : 'Menerjemahkan Subtitle...');
  const chunkSize = MAX_BATCH_SIZE;
  const translatedMap: Record<string, string> = {};

  let completed = 0;
  let consecutiveErrors = 0;
  const translatableItems: TimedSubtitleItem[] = [];
  const leaderByNormText = new Map<string, string>();
  const duplicatesByLeaderId = new Map<string, TimedSubtitleItem[]>();
  const preResolvedItems: Array<{ item: TimedSubtitleItem; translated: string }> = [];
  const metricsHost = globalThis as typeof globalThis & {
    __marsSubtitleMetrics?: { dedupSaved?: number; cacheHits?: number };
  };

  for (const item of items) {
    if (!item.text || item.text.length > MAX_TRANSLATE_ITEM_CHARS) {
      translatedMap[item.id] = item.text;
      continue;
    }
    const trimmed = item.text.trim();
    if (!trimmed || shouldSkipTranslation(trimmed)) {
      translatedMap[item.id] = item.text;
      continue;
    }
    const localHit = lookupLocalSubtitleCache(item.text, callbacks);
    if (localHit) {
      translatedMap[item.id] = localHit;
      preResolvedItems.push({ item, translated: localHit });
      if (metricsHost.__marsSubtitleMetrics) {
        metricsHost.__marsSubtitleMetrics.cacheHits =
          (metricsHost.__marsSubtitleMetrics.cacheHits ?? 0) + 1;
      }
      continue;
    }
    const normKey = normalizeCueMatchText(item.text);
    const existingLeaderId = normKey ? leaderByNormText.get(normKey) : undefined;
    if (existingLeaderId) {
      const dups = duplicatesByLeaderId.get(existingLeaderId);
      if (dups) {
        dups.push(item);
      } else {
        duplicatesByLeaderId.set(existingLeaderId, [item]);
      }
      if (metricsHost.__marsSubtitleMetrics) {
        metricsHost.__marsSubtitleMetrics.dedupSaved =
          (metricsHost.__marsSubtitleMetrics.dedupSaved ?? 0) + 1;
      }
      continue;
    }
    if (normKey) {
      leaderByNormText.set(normKey, item.id);
    }
    translatableItems.push(item);
  }

  for (const entry of preResolvedItems) {
    options.onItemTranslated?.(entry.item, entry.translated);
  }

  const fanOutLeaderTranslation = (
    leaderItem: TimedSubtitleItem,
    translatedText: string,
    notifyCallback: boolean,
  ): void => {
    translatedMap[leaderItem.id] = translatedText;
    if (notifyCallback && translatedText) {
      options.onItemTranslated?.(leaderItem, translatedText);
    }
    const dups = duplicatesByLeaderId.get(leaderItem.id);
    if (dups) {
      for (const dup of dups) {
        translatedMap[dup.id] = translatedText;
        if (notifyCallback && translatedText) {
          options.onItemTranslated?.(dup, translatedText);
        }
      }
    }
  };

  const progressOffset = Math.max(0, options.progressOffset ?? 0);
  const progressTotal = Math.max(
    progressOffset + translatableItems.length,
    options.progressTotal ?? translatableItems.length,
  );

  const computeProgressPct = (): number => {
    if (progressTotal <= 0) return 0;
    return Math.min(100, Math.round(((progressOffset + completed) / progressTotal) * 100));
  };

  const fillRemainingOriginal = (fromIndex: number): void => {
    translatableItems.slice(fromIndex).forEach((item) => {
      if (!(item.id in translatedMap)) {
        translatedMap[item.id] = item.text;
      }
      const dups = duplicatesByLeaderId.get(item.id);
      if (dups) {
        for (const dup of dups) {
          if (!(dup.id in translatedMap)) {
            translatedMap[dup.id] = dup.text;
          }
        }
      }
    });
  };

  let cursor = 0;
  while (cursor < translatableItems.length) {
    if (signal?.aborted) {
      lastTranslateAborted = true;
      abortedTranslationMaps.add(translatedMap);
      fillRemainingOriginal(cursor);
      break;
    }

    const chunkStart = cursor;
    const chunk: TimedSubtitleItem[] = [];
    let chunkChars = 0;
    while (cursor < translatableItems.length && chunk.length < chunkSize) {
      const nextItem = translatableItems[cursor]!;
      if (chunk.length > 0 && chunkChars + nextItem.text.length > MAX_BATCH_TOTAL_CHARS) {
        break;
      }
      chunk.push(nextItem);
      chunkChars += nextItem.text.length;
      cursor += 1;
    }

    // Strip extra fields (such as `startMs`) before sending payload to backend.
    const payloadChunk: TranslateItem[] = chunk.map((item) => ({
      id: item.id,
      text: item.text,
    }));
    const chunkById = new Map<string, TimedSubtitleItem>(chunk.map((item) => [item.id, item]));
    const seenChunkIds = new Set<string>();
    if (options.onChunkStart) {
      const coveredChunk: TimedSubtitleItem[] = [];
      for (const item of chunk) {
        coveredChunk.push(item);
        const dups = duplicatesByLeaderId.get(item.id);
        if (dups) {
          for (const dup of dups) coveredChunk.push(dup);
        }
      }
      options.onChunkStart(coveredChunk);
    }

    showSubtitleStatus(statusLabel, computeProgressPct());
    onChunkProgress?.();

    try {
      if (useStream) {
        let profileNotified = false;
        const response = await apiClient.translateBatchStream!(payloadChunk, {
          mode: 'subtitle',
          microBatchSize,
          signal,
          onProfile: (profile, model) => {
            if (signal?.aborted || profileNotified) return;
            profileNotified = true;
            callbacks.onTranslationProfile?.(profile, model);
          },
          onItem: (ev) => {
            if (signal?.aborted) return;
            const originalItem = chunkById.get(ev.id);
            if (!originalItem) return;
            const translatedText = ev.translated_text ?? '';
            fanOutLeaderTranslation(originalItem, translatedText, false);
            if (!seenChunkIds.has(ev.id)) {
              seenChunkIds.add(ev.id);
              completed += 1;
              showSubtitleStatus(statusLabel, computeProgressPct());
              onChunkProgress?.();
              if (translatedText) {
                options.onItemTranslated?.(originalItem, translatedText);
                const dups = duplicatesByLeaderId.get(originalItem.id);
                if (dups) {
                  for (const dup of dups) {
                    options.onItemTranslated?.(dup, translatedText);
                  }
                }
              }
            }
          },
        });

        if (signal?.aborted) {
          lastTranslateAborted = true;
          abortedTranslationMaps.add(translatedMap);
          fillRemainingOriginal(chunkStart);
          break;
        }

        if (response?.translation_profile && response?.model && !profileNotified) {
          profileNotified = true;
          callbacks.onTranslationProfile?.(response.translation_profile, response.model);
        }

        if (response && Array.isArray(response.results)) {
          for (const res of response.results) {
            if (seenChunkIds.has(res.id)) continue;
            const originalItem = chunkById.get(res.id);
            if (!originalItem) continue;
            seenChunkIds.add(res.id);
            completed += 1;
            fanOutLeaderTranslation(originalItem, res.translated_text, true);
          }

          // Respons parsial tidak boleh menghapus cue yang tidak dikembalikan backend.
          for (const item of chunk) {
            if (!seenChunkIds.has(item.id)) {
              seenChunkIds.add(item.id);
              completed += 1;
              if (!(item.id in translatedMap)) {
                fanOutLeaderTranslation(item, item.text, false);
              }
            }
          }
          consecutiveErrors = 0;
        } else if (seenChunkIds.size > 0) {
          for (const item of chunk) {
            if (!seenChunkIds.has(item.id)) {
              seenChunkIds.add(item.id);
              completed += 1;
              if (!(item.id in translatedMap)) {
                fanOutLeaderTranslation(item, item.text, false);
              }
            }
          }
          consecutiveErrors = 0;
        } else {
          for (const item of chunk) {
            if (!(item.id in translatedMap)) {
              fanOutLeaderTranslation(item, item.text, false);
            }
          }
          completed += chunk.length - seenChunkIds.size;
          consecutiveErrors += 1;
        }
      } else {
        const response = signal
          ? await apiClient.translateBatch(payloadChunk, 'subtitle', signal)
          : await apiClient.translateBatch(payloadChunk, 'subtitle');

        if (signal?.aborted) {
          lastTranslateAborted = true;
          abortedTranslationMaps.add(translatedMap);
          fillRemainingOriginal(chunkStart);
          break;
        }

        if (response && response.results) {
          if (response.translation_profile && response.model) {
            callbacks.onTranslationProfile?.(response.translation_profile, response.model);
          }
          response.results.forEach((res) => {
            const originalItem = chunkById.get(res.id);
            if (originalItem) {
              fanOutLeaderTranslation(originalItem, res.translated_text, true);
            } else {
              translatedMap[res.id] = res.translated_text;
            }
          });

          // Respons parsial tidak boleh menghapus cue yang tidak dikembalikan backend.
          chunk.forEach((item) => {
            if (!(item.id in translatedMap)) {
              fanOutLeaderTranslation(item, item.text, false);
            }
          });
          consecutiveErrors = 0;
        } else {
          chunk.forEach((item) => {
            fanOutLeaderTranslation(item, item.text, false);
          });
          consecutiveErrors += 1;
        }
        completed += chunk.length;
      }
    } catch (err) {
      if (signal?.aborted || isAbortLikeError(err)) {
        lastTranslateAborted = true;
        abortedTranslationMaps.add(translatedMap);
        fillRemainingOriginal(chunkStart);
        break;
      }
      console.error('[Mars Translator] Gagal translate chunk', err);
      chunk.forEach((c) => {
        if (!(c.id in translatedMap)) {
          translatedMap[c.id] = c.text;
        }
      });
      completed += chunk.length - seenChunkIds.size;
      consecutiveErrors += 1;
    }

    if (consecutiveErrors >= 2) {
      console.warn(
        '[Mars Translator] Backend server tidak merespons. Menghentikan batch translation.',
      );
      lastTranslateAborted = true;
      abortedTranslationMaps.add(translatedMap);
      showSubtitleStatus('Server Backend Mati / Offline', null, false, true);

      fillRemainingOriginal(cursor);
      break;
    }

    onChunkProgress?.();
  }

  return translatedMap;
}

/**
 * Detects the current video platform from hostname.
 */
export function detectPlatformFromHost(hostname: string = location.hostname): string {
  const lower = String(hostname || '').toLowerCase();
  if (lower.includes('youtube.com') || lower.includes('youtu.be')) return 'youtube';
  if (lower.includes('vimeo.com')) return 'vimeo';
  if (isFrontendMastersHost(lower)) return 'frontendmasters';
  if (lower.includes('udemy.com')) return 'udemy';
  if (lower.includes('coursera.org')) return 'coursera';
  if (lower.includes('netflix.com')) return 'netflix';
  return 'generic';
}

/**
 * Scans video and subtitle track diagnostic state on the current page.
 */
export function scanVideoInfo(): VideoSubtitleInfo {
  const win = getMarsWindow();
  const tracks: VideoSubtitleTrackInfo[] = [];
  const hasDoc =
    typeof document !== 'undefined' && typeof document.querySelectorAll === 'function';

  const info: VideoSubtitleInfo = {
    platform: win.marsVideoInfo?.platform || detectPlatformFromHost(),
    videoCount: hasDoc ? document.querySelectorAll('video').length : 0,
    subtitleDetected: false,
    subtitleFormat: win.marsVideoInfo?.subtitleFormat || null,
    subtitleLoadMethod: win.marsVideoInfo?.subtitleLoadMethod || null,
    subtitleStatus:
      win.marsVideoInfo?.subtitleStatus || (win.marsSubtitleDetected ? 'done' : 'idle'),
    tracks,
    interceptorPresent: Boolean(win._marsSubtitleInterceptorInjected),
    subtitleEnabled: Boolean(win.marsSubtitleEnabled),
    isVideoPage: false,
  };

  if (hasDoc) {
    document.querySelectorAll('track').forEach((t) => {
      const src = t.getAttribute('src') || '';
      tracks.push({
        lang: t.getAttribute('srclang') || '',
        kind: t.getAttribute('kind') || '',
        label: t.getAttribute('label') || '',
        src,
        isTranslated: t.getAttribute('data-mars-translated') === 'true',
        format: src.match(/\.(\w+)(\?|#|$)/)?.[1] || 'unknown',
      });
    });
  }

  if (info.tracks.length > 0) info.subtitleDetected = true;
  if (win.marsVideoInfo?.subtitleDetected) info.subtitleDetected = true;
  if (info.platform === 'youtube') {
    const isYtVideoPage = extractYouTubeVideoId() !== null;
    info.isVideoPage = isYtVideoPage;
    if (isYtVideoPage) {
      const domCaptions = detectYouTubeDomCaptions();
      if (domCaptions.active) {
        info.subtitleDetected = true;
        if (!info.subtitleFormat) {
          info.subtitleFormat = 'youtube';
        }
        if (!info.subtitleLoadMethod) {
          info.subtitleLoadMethod = 'dom';
        }
      }
    }
  } else {
    if (hasDoc) {
      let foundTextTrack = false;
      document.querySelectorAll('video').forEach((videoNode) => {
        const textTracks = (videoNode as HTMLVideoElement).textTracks;
        if (!textTracks) return;
        for (let i = 0; i < textTracks.length; i += 1) {
          const tt = textTracks[i];
          if (!isSubtitleOrCaptionTrack(tt)) continue;
          const hasCues = Boolean(tt?.cues && tt.cues.length > 0);
          if (tt?.mode === 'showing' || hasCues) {
            foundTextTrack = true;
            break;
          }
        }
      });
      if (foundTextTrack) {
        info.subtitleDetected = true;
        if (!info.subtitleFormat) info.subtitleFormat = 'vtt';
        if (!info.subtitleLoadMethod) info.subtitleLoadMethod = 'track';
      }

      const genericDom = detectGenericDomCaptions();
      if (genericDom.active) {
        info.subtitleDetected = true;
        if (!info.subtitleFormat) info.subtitleFormat = 'dom';
        if (!info.subtitleLoadMethod) info.subtitleLoadMethod = 'dom';
      }
    }

    info.isVideoPage =
      info.videoCount > 0 ||
      info.tracks.length > 0 ||
      info.subtitleDetected ||
      Boolean(win.marsSubtitleDetected);
  }
  if (info.subtitleFormat && !info.subtitleLoadMethod) {
    info.subtitleLoadMethod = 'track';
  }

  return info;
}

/**
 * Translates live cues across all `<video>` `video.textTracks` (including programmatic
 * `addTextTrack()` / HLS.js / Video.js / Shaka / Udemy / master.dev cues without `<track>` DOM nodes).
 * Uses `lookupLocalCache` for 0ms hits, streams untranslated cues over WebSocket, and mutates `cue.text` in-place.
 */
export async function processVideoTextTracks(
  callbacks: SubtitleTranslatorCallbacks = {},
  signal?: AbortSignal,
): Promise<void> {
  if (
    signal?.aborted ||
    typeof document === 'undefined' ||
    typeof document.querySelectorAll !== 'function'
  ) {
    return;
  }

  const videos = Array.from(document.querySelectorAll('video')) as HTMLVideoElement[];
  if (videos.length === 0) return;

  const itemsToTranslate: TimedSubtitleItem[] = [];
  const cueById = new Map<string, MutableTextTrackCue>();
  const queuedCues: MutableTextTrackCue[] = [];
  let appliedLocalCount = 0;
  let primaryCurrentTimeMs = 0;

  for (const video of videos) {
    const textTracks = video.textTracks;
    if (!textTracks || textTracks.length === 0) continue;

    const videoCurrentTimeMs =
      typeof video.currentTime === 'number' && Number.isFinite(video.currentTime)
        ? Math.max(0, Math.round(video.currentTime * 1000))
        : 0;

    for (let i = 0; i < textTracks.length; i += 1) {
      const tt = textTracks[i];
      if (!isSubtitleOrCaptionTrack(tt)) continue;
      if (tt.mode === 'disabled') continue;

      const cues = tt.cues;
      if (!cues || cues.length === 0) continue;

      for (let j = 0; j < cues.length; j += 1) {
        const cue = cues[j] as MutableTextTrackCue | undefined;
        if (!cue) continue;
        if (translatedCueSet.has(cue) || inFlightCueSet.has(cue)) continue;

        const rawText = typeof cue.text === 'string' ? cue.text : '';
        const trimmed = rawText.trim();
        if (!trimmed || trimmed.length > MAX_TRANSLATE_ITEM_CHARS) continue;

        if (shouldSkipTranslation(trimmed)) {
          translatedCueSet.add(cue);
          continue;
        }

        const localHit = lookupLocalSubtitleCache(rawText, callbacks);
        if (localHit) {
          applyLiveCueTranslation(cue, localHit, callbacks);
          appliedLocalCount += 1;
          continue;
        }

        const id = `tt_${++textTrackCueSeq}`;
        const startMs =
          typeof cue.startTime === 'number' &&
          Number.isFinite(cue.startTime) &&
          cue.startTime >= 0
            ? Math.round(cue.startTime * 1000)
            : undefined;
        const item: TimedSubtitleItem =
          startMs !== undefined ? { id, text: rawText, startMs } : { id, text: rawText };

        inFlightCueSet.add(cue);
        queuedCues.push(cue);
        cueById.set(id, cue);
        itemsToTranslate.push(item);
        if (primaryCurrentTimeMs === 0 && videoCurrentTimeMs > 0) {
          primaryCurrentTimeMs = videoCurrentTimeMs;
        }
      }
    }
  }

  const win = getMarsWindow();
  if (appliedLocalCount > 0 && itemsToTranslate.length === 0) {
    win.marsSubtitleDetected = true;
    win.marsSubtitleDetectedType = win.marsSubtitleDetectedType || 'vtt (textTrack)';
    win.marsVideoInfo = win.marsVideoInfo || {};
    win.marsVideoInfo.subtitleDetected = true;
    win.marsVideoInfo.subtitleFormat = win.marsVideoInfo.subtitleFormat || 'vtt';
    win.marsVideoInfo.subtitleLoadMethod = win.marsVideoInfo.subtitleLoadMethod || 'track';
    win.marsVideoInfo.subtitleStatus = 'done';
    return;
  }

  if (itemsToTranslate.length === 0) return;

  win.marsSubtitleDetected = true;
  win.marsSubtitleDetectedType = 'vtt (textTrack)';
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsVideoInfo.subtitleDetected = true;
  win.marsVideoInfo.subtitleFormat = 'vtt';
  win.marsVideoInfo.subtitleLoadMethod = 'track';
  win.marsVideoInfo.subtitleStatus = 'translating';

  const orderedItems = orderItemsByPlaybackTime(itemsToTranslate, primaryCurrentTimeMs);

  try {
    const translatedMap = await translateSubtitleChunks(
      orderedItems,
      'video_text_tracks',
      callbacks,
      undefined,
      signal,
      {
        microBatchSize: DEFAULT_SUBTITLE_MICRO_BATCH_SIZE,
        statusLabel: 'Streaming Subtitle...',
        onItemTranslated: (item, translatedText) => {
          if (signal?.aborted) return;
          const liveCue = cueById.get(item.id);
          if (liveCue) {
            applyLiveCueTranslation(liveCue, translatedText, callbacks);
          }
        },
      },
    );

    const aborted = abortedTranslationMaps.has(translatedMap) || Boolean(signal?.aborted);
    if (aborted) {
      if (signal?.aborted) {
        if (win.marsVideoInfo?.subtitleStatus === 'translating') {
          win.marsVideoInfo.subtitleStatus = 'idle';
        }
      } else {
        win.marsVideoInfo.subtitleStatus = 'error';
      }
    } else {
      win.marsVideoInfo.subtitleStatus = 'done';
      showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
    }
  } finally {
    for (const cue of queuedCues) {
      inFlightCueSet.delete(cue);
    }
  }
}

/**
 * Translates an HTML5 `<track>` element's cues directly when already loaded (CORS-safe, no refetch),
 * or fetches and parses its VTT source with live `VTTCue.text` mutation / Blob URL fallback.
 */
export async function processTrackElement(
  track: HTMLTrackElement,
  callbacks: SubtitleTranslatorCallbacks = {},
  signal?: AbortSignal,
): Promise<void> {
  if (signal?.aborted) return;
  const currentStatus = track.getAttribute('data-mars-translated');
  if (
    currentStatus === 'processing' ||
    currentStatus === 'true' ||
    currentStatus === 'restored'
  ) {
    return;
  }

  const src = track.getAttribute('src');
  const initialLiveCues = track.track?.cues;
  const hasLiveCues = Boolean(initialLiveCues && initialLiveCues.length > 0);
  if (!src && !hasLiveCues) return;

  if (src && !src.toLowerCase().includes('.vtt')) {
    if (track.kind !== 'subtitles' && track.kind !== 'captions') return;
  }

  track.setAttribute('data-mars-translated', 'processing');

  if (src && !track.hasAttribute('data-mars-original-src')) {
    track.setAttribute('data-mars-original-src', src);
  }

  const video = track.closest?.('video') || document.querySelector?.('video') || null;

  const win = getMarsWindow();
  win.marsSubtitleDetected = true;
  win.marsSubtitleDetectedType = 'vtt (track)';
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsVideoInfo.subtitleDetected = true;
  win.marsVideoInfo.subtitleFormat = 'vtt';
  win.marsVideoInfo.subtitleLoadMethod = 'track';
  win.marsVideoInfo.subtitleStatus = 'translating';

  const currentTimeMs =
    video && typeof video.currentTime === 'number' && Number.isFinite(video.currentTime)
      ? Math.max(0, Math.round(video.currentTime * 1000))
      : 0;

  // Fast CORS-safe path: if live cues are already loaded by the browser, translate directly without refetching `src`.
  if (hasLiveCues && initialLiveCues) {
    const cueList = Array.from(
      initialLiveCues as unknown as ArrayLike<MutableTextTrackCue>,
    );
    const itemsToTranslate: TimedSubtitleItem[] = [];
    const cueById = new Map<string, MutableTextTrackCue>();
    const queuedCues: MutableTextTrackCue[] = [];
    let appliedCount = 0;
    let alreadyTranslatedCount = 0;
    let inFlightCount = 0;

    for (let i = 0; i < cueList.length; i += 1) {
      const cue = cueList[i];
      if (!cue) continue;
      if (translatedCueSet.has(cue)) {
        alreadyTranslatedCount += 1;
        continue;
      }
      if (inFlightCueSet.has(cue)) {
        inFlightCount += 1;
        continue;
      }

      const rawText = typeof cue.text === 'string' ? cue.text : '';
      const trimmed = rawText.trim();
      if (!trimmed || trimmed.length > MAX_TRANSLATE_ITEM_CHARS) continue;

      if (shouldSkipTranslation(trimmed)) {
        translatedCueSet.add(cue);
        continue;
      }

      const localHit = lookupLocalSubtitleCache(rawText, callbacks);
      if (localHit) {
        applyLiveCueTranslation(cue, localHit, callbacks);
        appliedCount += 1;
        continue;
      }

      const id = `track_cue_${i}`;
      const startMs =
        typeof cue.startTime === 'number' &&
        Number.isFinite(cue.startTime) &&
        cue.startTime >= 0
          ? Math.round(cue.startTime * 1000)
          : undefined;
      itemsToTranslate.push(
        startMs !== undefined ? { id, text: rawText, startMs } : { id, text: rawText },
      );
      cueById.set(id, cue);
      inFlightCueSet.add(cue);
      queuedCues.push(cue);
    }

    try {
      if (itemsToTranslate.length === 0) {
        if (appliedCount > 0 || (alreadyTranslatedCount > 0 && inFlightCount === 0)) {
          track.setAttribute('data-mars-translated', 'true');
          win.marsVideoInfo.subtitleStatus = 'done';
          if (appliedCount > 0) {
            showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
          }
        } else if (inFlightCount > 0) {
          track.removeAttribute('data-mars-translated');
        } else {
          track.setAttribute('data-mars-translated', 'empty');
          win.marsVideoInfo.subtitleStatus = 'idle';
        }
        return;
      }

      const orderedItems = orderItemsByPlaybackTime(itemsToTranslate, currentTimeMs);
      const translatedMap = await translateSubtitleChunks(
        orderedItems,
        src || 'track_live_cues',
        callbacks,
        undefined,
        signal,
        {
          microBatchSize: DEFAULT_SUBTITLE_MICRO_BATCH_SIZE,
          statusLabel: 'Streaming Subtitle...',
          onItemTranslated: (item, translatedText) => {
            if (signal?.aborted) return;
            const liveCue = cueById.get(item.id);
            if (liveCue) {
              applyLiveCueTranslation(liveCue, translatedText, callbacks);
            }
          },
        },
      );

      const aborted = abortedTranslationMaps.has(translatedMap) || Boolean(signal?.aborted);
      if (aborted) {
        if (signal?.aborted) {
          restoreTextTrackCues(track.track?.cues);
          track.setAttribute('data-mars-translated', 'restored');
          win.marsVideoInfo.subtitleStatus = 'idle';
        } else {
          track.setAttribute('data-mars-translated', 'error');
          win.marsVideoInfo.subtitleStatus = 'error';
        }
      } else {
        track.setAttribute('data-mars-translated', 'true');
        win.marsVideoInfo.subtitleStatus = 'done';
        showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
      }
    } catch (err) {
      console.error('[Mars Translator] Gagal memproses live <track> cues:', err);
      track.setAttribute('data-mars-translated', 'error');
      win.marsVideoInfo.subtitleStatus = 'error';
      showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);
    } finally {
      for (const cue of queuedCues) {
        inFlightCueSet.delete(cue);
      }
    }
    return;
  }

  if (!src) return;
  showSubtitleStatus('Pre-Fetch Subtitle HTML5...', 0);

  try {
    const absoluteSrc = new URL(src, location.href).toString();
    const response = await fetch(absoluteSrc);
    if (!response.ok) throw new Error('Gagal fetch file subtitle');

    const content = await response.text();
    if (signal?.aborted) {
      track.setAttribute('data-mars-translated', 'restored');
      win.marsVideoInfo.subtitleStatus = 'idle';
      return;
    }

    const parsed = parseVTT(content);
    if (parsed.items.length === 0) {
      track.setAttribute('data-mars-translated', 'empty');
      showSubtitleStatus('Subtitle kosong', null, false, true);
      return;
    }

    const liveCues = track.track?.cues;
    const cueList: MutableTextTrackCue[] =
      liveCues && liveCues.length > 0
        ? Array.from(liveCues as unknown as ArrayLike<MutableTextTrackCue>)
        : [];
    const matchedCueByItemId =
      cueList.length > 0
        ? matchVttItemsToLiveCues(parsed.items, cueList)
        : new Map<string, MutableTextTrackCue>();

    const orderedItems = orderItemsByPlaybackTime(parsed.items, currentTimeMs);

    let mutatedLiveCues = 0;
    const translatedMap = await translateSubtitleChunks(
      orderedItems,
      absoluteSrc,
      callbacks,
      undefined,
      signal,
      {
        microBatchSize: DEFAULT_SUBTITLE_MICRO_BATCH_SIZE,
        onItemTranslated: (item, translatedText) => {
          const liveCue = matchedCueByItemId.get(item.id);
          if (liveCue) {
            applyLiveCueTranslation(liveCue, translatedText, callbacks);
            mutatedLiveCues += 1;
          } else {
            callbacks.onPrefillCache?.(item.text, translatedText);
          }
        },
      },
    );

    const aborted = abortedTranslationMaps.has(translatedMap) || Boolean(signal?.aborted);
    if (aborted) {
      if (signal?.aborted) {
        restoreTextTrackCues(track.track?.cues);
        track.setAttribute('data-mars-translated', 'restored');
        win.marsVideoInfo.subtitleStatus = 'idle';
      } else {
        track.setAttribute('data-mars-translated', 'error');
        win.marsVideoInfo.subtitleStatus = 'error';
      }
    } else if (matchedCueByItemId.size > 0 && mutatedLiveCues > 0) {
      track.setAttribute('data-mars-translated', 'true');
      win.marsVideoInfo.subtitleStatus = 'done';
      showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
    } else {
      const translatedContent = reconstructVTT(parsed.structure, translatedMap);

      const blob = new Blob([translatedContent], { type: 'text/vtt' });
      const blobUrl = URL.createObjectURL(blob);

      const previousBlobUrl = track.getAttribute('data-mars-blob-url');
      if (previousBlobUrl) {
        URL.revokeObjectURL(previousBlobUrl);
      }

      track.setAttribute('src', blobUrl);
      track.setAttribute('data-mars-blob-url', blobUrl);
      track.setAttribute('data-mars-translated', 'true');
      win.marsVideoInfo.subtitleStatus = 'done';
      showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
    }
  } catch (err) {
    console.error('[Mars Translator] Gagal memproses <track> subtitle:', err);
    track.setAttribute('data-mars-translated', 'error');
    win.marsVideoInfo.subtitleStatus = 'error';
    showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);
  }
}

/**
 * Observes existing and newly added `<track>` elements for subtitle translation.
 */
export function setupTrackInterceptor(
  callbacks: SubtitleTranslatorCallbacks = {},
  isSubtitleEnabled: () => boolean = () => true,
  getSignal?: () => AbortSignal | undefined,
): Pick<MutationObserver, 'disconnect'> | null {
  if (typeof document === 'undefined') return null;

  if (!document.documentElement) {
    let deferredObserver: Pick<MutationObserver, 'disconnect'> | null = null;
    let disposed = false;
    const onDomReady = (): void => {
      if (disposed) return;
      deferredObserver = setupTrackInterceptor(callbacks, isSubtitleEnabled, getSignal);
    };
    window.addEventListener('DOMContentLoaded', onDomReady, { once: true });
    return {
      disconnect(): void {
        disposed = true;
        window.removeEventListener('DOMContentLoaded', onDomReady);
        deferredObserver?.disconnect();
        deferredObserver = null;
      },
    };
  }

  if (isSubtitleEnabled()) {
    document.querySelectorAll('track').forEach((track) => {
      void processTrackElement(track as HTMLTrackElement, callbacks, getSignal?.());
    });
  }

  // Live HTMLCollection length check is O(1) in browsers; skips 100% of DOM walks on non-<track> pages.
  const liveTracks =
    typeof document.getElementsByTagName === 'function'
      ? document.getElementsByTagName('track')
      : null;

  const observer = new MutationObserver((mutations) => {
    if (!isSubtitleEnabled()) return;
    if (liveTracks && liveTracks.length === 0) return;

    for (const mutation of mutations) {
      if (mutation.type === 'childList') {
        const addedNodes = mutation.addedNodes;
        for (let i = 0; i < addedNodes.length; i += 1) {
          const node = addedNodes[i];
          if (!node || node.nodeType !== 1) continue;
          const el = node as Element;
          if (el.tagName === 'TRACK' || el.tagName?.toLowerCase() === 'track') {
            void processTrackElement(el as HTMLTrackElement, callbacks, getSignal?.());
          } else if (typeof el.getElementsByTagName === 'function') {
            const nested = el.getElementsByTagName('track');
            for (let j = 0; j < nested.length; j += 1) {
              void processTrackElement(nested[j] as HTMLTrackElement, callbacks, getSignal?.());
            }
          } else if (el.querySelectorAll) {
            el.querySelectorAll('track').forEach((track) => {
              void processTrackElement(track as HTMLTrackElement, callbacks, getSignal?.());
            });
          }
        }
      } else if (mutation.type === 'attributes' && mutation.attributeName === 'src') {
        const targetEl = mutation.target as Element;
        if (targetEl.tagName === 'TRACK' || targetEl.tagName?.toLowerCase() === 'track') {
          const trackEl = targetEl as HTMLTrackElement;
          const status = trackEl.getAttribute('data-mars-translated');
          if (status !== 'true' && status !== 'processing' && status !== 'restored') {
            void processTrackElement(trackEl, callbacks, getSignal?.());
          }
        }
      }
    }
  });

  observer.observe(document.documentElement, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['src'],
  });

  return observer;
}

/**
 * Pre-fetches Frontend Masters transcript lines into backend and local caches.
 */
export async function scrapeFrontendMastersTranscript(
  callbacks: SubtitleTranslatorCallbacks = {},
  isSubtitleEnabled: () => boolean = () => true,
  signal?: AbortSignal,
): Promise<void> {
  if (!isSubtitleEnabled() || signal?.aborted) return;
  const currentHref = location.href;
  if (fmScrapedHref === currentHref) return;
  if (!isFrontendMastersHost(location.hostname)) return;

  const transcriptLines = document.querySelectorAll('div.transcripts a.line');
  if (transcriptLines.length < 5) return;

  fmScrapedHref = currentHref;
  console.log(
    `[Mars Translator] 🕵️ Menemukan ${transcriptLines.length} baris transcript Frontend Masters. Memulai Pre-Fetch...`,
  );

  showSubtitleStatus('Menyedot Transcript Video...', 0);

  const items: TranslateItem[] = [];
  transcriptLines.forEach((el, idx) => {
    const text = (el as HTMLElement).innerText;
    if (text && text.trim()) {
      items.push({ id: `fm_tr_${idx}`, text });
    }
  });

  if (items.length === 0) {
    fmScrapedHref = null;
    return;
  }

  try {
    const translatedMap = await translateSubtitleChunks(
      items,
      'frontendmasters_transcript',
      callbacks,
      undefined,
      signal,
    );

    if (callbacks.onPrefillCache) {
      items.forEach((item) => {
        const translatedText = translatedMap[item.id];
        if (translatedText) {
          callbacks.onPrefillCache?.(item.text, translatedText);
        }
      });
    }

    if (!abortedTranslationMaps.has(translatedMap)) {
      showSubtitleStatus('Transcript Tersimpan di Cache (0 Latency Siap)!', 100, true);
      console.log(
        '[Mars Translator] ✅ Seluruh transcript Frontend Masters berhasil di-cache.',
      );
    } else {
      fmScrapedHref = null;
    }
  } catch (err) {
    console.error('[Mars Translator] Gagal mem-pre-fetch transcript:', err);
    showSubtitleStatus('Gagal cache transcript', null, false, true);
    fmScrapedHref = null;
  }
}

/**
 * Restores original subtitle tracks and enables interceptor passthrough.
 * If `shouldProceed` returns false after the short settle delay (e.g. tab was re-enabled),
 * destructive DOM and flag resets are skipped.
 */
export async function restoreSubtitle(shouldProceed?: () => boolean): Promise<void> {
  clearSubtitleCache();
  window.postMessage(
    { type: 'MARS_ENABLE_PASSTHROUGH', duration: '15000', token: getSessionToken() },
    '*',
  );

  await new Promise((r) => setTimeout(r, 100));
  if (shouldProceed && !shouldProceed()) {
    return;
  }

  if (typeof document !== 'undefined') {
    const tracks = document.querySelectorAll('track[data-mars-translated]');
    tracks.forEach((track) => {
      const trackEl = track as HTMLTrackElement;
      restoreTextTrackCues(trackEl.track?.cues);

      const originalSrc = track.getAttribute('data-mars-original-src');
      const blobUrl = track.getAttribute('data-mars-blob-url');
      track.setAttribute('data-mars-translated', 'restored');
      if (originalSrc && (blobUrl || track.getAttribute('src') !== originalSrc)) {
        track.setAttribute('src', originalSrc);
      }
      if (blobUrl) URL.revokeObjectURL(blobUrl);
      track.removeAttribute('data-mars-original-src');
      track.removeAttribute('data-mars-blob-url');
    });

    const videos = document.querySelectorAll('video');
    videos.forEach((videoNode) => {
      const textTracks = (videoNode as HTMLVideoElement).textTracks;
      if (!textTracks) return;
      for (let i = 0; i < textTracks.length; i += 1) {
        restoreTextTrackCues(textTracks[i]?.cues);
      }
    });

    const ytSegments = document.querySelectorAll('.ytp-caption-segment[data-mars-caption-orig]');
    ytSegments.forEach((node) => {
      const el = node as HTMLElement;
      const orig = el.dataset?.marsCaptionOrig;
      if (orig) {
        el.textContent = orig;
      }
      if (el.dataset) {
        delete el.dataset.marsCaptionOrig;
        delete el.dataset.marsCaptionTranslated;
      }
    });

    const genericSegments = document.querySelectorAll('[data-mars-generic-caption="1"]');
    genericSegments.forEach((node) => {
      const el = node as HTMLElement;
      const orig = el.dataset?.marsCaptionOrig;
      if (orig) {
        el.textContent = orig;
      }
      if (el.dataset) {
        delete el.dataset.marsCaptionOrig;
        delete el.dataset.marsCaptionTranslated;
        delete el.dataset.marsGenericCaption;
      }
    });
  }

  resetTranslatedCueTracking();
  fmScrapedHref = null;
  const win = getMarsWindow();
  win.marsSubtitlePassthroughUntil = Date.now() + 15000;
  win.marsNetworkTranslatedVideoId = null;
  win.marsSubtitleDetected = false;
  win.marsSubtitleDetectedType = null;
  win.marsVideoInfo = {};
}
