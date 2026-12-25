import { api as defaultApi } from '~/utils/api';
import {
  MAX_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_TRANSLATE_ITEM_CHARS,
} from '~/utils/constants';
import { shouldSkipTranslation } from '~/utils/language_detector';
import type { TranslateItem } from '~/utils/types';
import { extractYouTubeVideoId } from '../subtitle_matcher';
import { getMarsWindow, type SubtitleTranslatorCallbacks } from './shared';

export { extractYouTubeVideoId };

const CAPTION_SEGMENT_SELECTOR = '.ytp-caption-segment';
const CAPTION_CONTAINER_SELECTOR = '.ytp-caption-window-container, .caption-window';
const PLAYER_ROOT_SELECTOR = '.ytp-caption-window-container, #movie_player, .html5-video-player';
const SUBTITLES_BUTTON_SELECTOR = '.ytp-subtitles-button[aria-pressed="true"]';
const CAPTION_DEBOUNCE_MS = 100;
const MAX_CAPTION_CACHE_SIZE = 2000;
const ERROR_BACKOFF_THRESHOLD = 3;
const ERROR_BACKOFF_MS = 15000;

function collapseCaptionWhitespace(text: string): string {
  return String(text ?? '')
    .replace(/\s+/g, ' ')
    .trim();
}

export interface YouTubeDomCaptionDetection {
  active: boolean;
  visibleSegments: number;
  ccButtonPressed: boolean;
}

export interface YouTubeCaptionObserverDeps {
  callbacks?: SubtitleTranslatorCallbacks;
  isSubtitleEnabled?: () => boolean;
  shouldTranslate?: () => boolean;
  isNetworkTranslatedForVideo?: (videoId: string | null) => boolean;
  isTextPendingInStream?: (text: string) => boolean;
  shouldPauseForOverlay?: () => boolean;
  isPassthroughActive?: () => boolean;
}

export interface YouTubeCaptionObserverController {
  setEnabled: (enabled: boolean) => void;
  ingestStreamTranslation: (originalText: string, translatedText: string) => void;
  hasCachedTranslation: (text: string) => boolean;
  getCachedTranslation: (text: string) => string | undefined;
  scanAndTranslate: () => void;
  restoreCaptions: () => void;
  clearCache: () => void;
  resetForVideo: (videoId?: string | null) => void;
  dispose: () => void;
}

/**
 * Inspects YouTube player DOM for visible captions or an active CC toggle.
 */
export function detectYouTubeDomCaptions(): YouTubeDomCaptionDetection {
  if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
    return { active: false, visibleSegments: 0, ccButtonPressed: false };
  }

  let visibleSegments = 0;
  try {
    const segments = document.querySelectorAll(CAPTION_SEGMENT_SELECTOR);
    segments.forEach((seg) => {
      if ((seg.textContent ?? '').trim().length > 0) {
        visibleSegments += 1;
      }
    });
  } catch {
    visibleSegments = 0;
  }

  let ccButtonPressed = false;
  let hasContainer = false;
  if (typeof document.querySelector === 'function') {
    try {
      ccButtonPressed = Boolean(document.querySelector(SUBTITLES_BUTTON_SELECTOR));
      hasContainer = Boolean(document.querySelector(CAPTION_CONTAINER_SELECTOR));
    } catch {
      ccButtonPressed = false;
      hasContainer = false;
    }
  }

  return {
    active: visibleSegments > 0 || (ccButtonPressed && hasContainer),
    visibleSegments,
    ccButtonPressed,
  };
}

/**
 * Creates a live YouTube DOM caption fallback observer that detects and translates
 * `.ytp-caption-segment` elements whenever `/api/timedtext` interception did not
 * already translate the current video (e.g., already-open tab, cached track, or fallback).
 */
export function createYouTubeCaptionObserver({
  callbacks = {},
  isSubtitleEnabled = () => true,
  shouldTranslate = () => true,
  isNetworkTranslatedForVideo = () => false,
  isTextPendingInStream = () => false,
  shouldPauseForOverlay = () => false,
  isPassthroughActive = () => false,
}: YouTubeCaptionObserverDeps = {}): YouTubeCaptionObserverController {
  const captionCache = new Map<string, string>();
  const inFlightTexts = new Set<string>();
  const pendingTexts = new Set<string>();
  let debounceTimer: ReturnType<typeof setTimeout> | null = null;
  let observer: MutationObserver | null = null;
  let observedTarget: Node | null = null;
  let domReadyListener: (() => void) | null = null;
  let activeFetchController: AbortController | null = null;
  let disposed = false;
  let consecutiveErrors = 0;
  let backoffUntil = 0;
  let activeEpoch = 0;

  function abortInFlightFetch(): void {
    if (activeFetchController) {
      activeFetchController.abort();
      activeFetchController = null;
    }
  }

  function isActiveOnVideoPage(): boolean {
    return (
      !disposed &&
      isSubtitleEnabled() &&
      shouldTranslate() &&
      !isPassthroughActive() &&
      extractYouTubeVideoId() !== null
    );
  }

  function setSingleCacheKey(key: string, translated: string): void {
    if (!key) return;
    if (captionCache.has(key)) {
      captionCache.delete(key);
    }
    captionCache.set(key, translated);
    while (captionCache.size > MAX_CAPTION_CACHE_SIZE) {
      const oldest = captionCache.keys().next().value;
      if (oldest === undefined) break;
      captionCache.delete(oldest);
    }
  }

  function setCacheEntry(original: string, translated: string): void {
    const trimmed = String(original ?? '').trim();
    if (!trimmed) return;
    setSingleCacheKey(trimmed, translated);
    const collapsed = collapseCaptionWhitespace(trimmed);
    if (collapsed && collapsed !== trimmed) {
      setSingleCacheKey(collapsed, translated);
    }
  }

  function getCachedTranslation(text: string): string | undefined {
    const trimmed = String(text ?? '').trim();
    if (!trimmed) return undefined;
    const exact = captionCache.get(trimmed);
    if (exact !== undefined) {
      captionCache.delete(trimmed);
      captionCache.set(trimmed, exact);
      return exact;
    }
    const collapsed = collapseCaptionWhitespace(trimmed);
    if (collapsed && collapsed !== trimmed) {
      const collapsedHit = captionCache.get(collapsed);
      if (collapsedHit !== undefined) {
        captionCache.delete(collapsed);
        captionCache.set(collapsed, collapsedHit);
        return collapsedHit;
      }
    }
    if (callbacks.lookupLocalCache) {
      const localDirect = callbacks.lookupLocalCache(trimmed);
      if (localDirect) {
        setCacheEntry(trimmed, localDirect);
        return localDirect;
      }
      if (collapsed && collapsed !== trimmed) {
        const localCollapsed = callbacks.lookupLocalCache(collapsed);
        if (localCollapsed) {
          setCacheEntry(trimmed, localCollapsed);
          return localCollapsed;
        }
      }
    }
    return undefined;
  }

  function hasCachedTranslation(text: string): boolean {
    return getCachedTranslation(text) !== undefined;
  }

  function markDomSubtitleStatus(status: 'translating' | 'done' | 'error'): void {
    const win = getMarsWindow();
    win.marsSubtitleDetected = true;
    win.marsSubtitleDetectedType = 'youtube';
    win.marsVideoInfo = win.marsVideoInfo || {};
    win.marsVideoInfo.platform = win.marsVideoInfo.platform || 'youtube';
    win.marsVideoInfo.subtitleDetected = true;
    if (!win.marsVideoInfo.subtitleFormat) {
      win.marsVideoInfo.subtitleFormat = 'youtube';
    }
    if (!win.marsVideoInfo.subtitleLoadMethod) {
      win.marsVideoInfo.subtitleLoadMethod = 'dom';
    }
    win.marsVideoInfo.subtitleStatus = status;
  }

  function applyTranslationToVisibleSegments(original: string, translated: string): boolean {
    if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
      return false;
    }
    const trimmedOrig = String(original ?? '').trim();
    const collapsedOrig = collapseCaptionWhitespace(trimmedOrig);
    if (!trimmedOrig || !translated) return false;

    let applied = false;
    const segments = document.querySelectorAll(CAPTION_SEGMENT_SELECTOR);
    segments.forEach((node) => {
      const el = node as HTMLElement;
      const currentText = (el.textContent ?? '').trim();
      if (!currentText) return;

      const recordedTranslated = el.dataset?.marsCaptionTranslated;
      if (
        recordedTranslated &&
        (currentText === recordedTranslated ||
          collapseCaptionWhitespace(currentText) === collapseCaptionWhitespace(recordedTranslated))
      ) {
        return;
      }

      const collapsedCurrent = collapseCaptionWhitespace(currentText);
      const recordedOrig = el.dataset?.marsCaptionOrig;
      const collapsedRecorded = recordedOrig ? collapseCaptionWhitespace(recordedOrig) : '';

      const matchesCurrent =
        currentText === trimmedOrig ||
        (collapsedOrig.length > 0 && collapsedCurrent === collapsedOrig);
      const matchesRecorded =
        Boolean(recordedOrig) &&
        currentText === recordedOrig &&
        (recordedOrig === trimmedOrig ||
          (collapsedOrig.length > 0 && collapsedRecorded === collapsedOrig));

      if (matchesCurrent || matchesRecorded) {
        if (el.dataset) {
          el.dataset.marsCaptionOrig = currentText;
          el.dataset.marsCaptionTranslated = translated;
        }
        el.textContent = translated;
        applied = true;
      }
    });
    return applied;
  }

  function ingestStreamTranslation(originalText: string, translatedText: string): void {
    if (disposed) return;
    const trimmedOrig = String(originalText ?? '').trim();
    const trimmedTranslated = String(translatedText ?? '').trim();
    if (!trimmedOrig || !trimmedTranslated) return;

    setCacheEntry(trimmedOrig, trimmedTranslated);
    pendingTexts.delete(trimmedOrig);
    const collapsedOrig = collapseCaptionWhitespace(trimmedOrig);
    if (collapsedOrig) {
      pendingTexts.delete(collapsedOrig);
    }

    if (isActiveOnVideoPage()) {
      applyTranslationToVisibleSegments(trimmedOrig, trimmedTranslated);
    }
  }

  async function flushPending(): Promise<void> {
    if (disposed || pendingTexts.size === 0) return;
    if (!isActiveOnVideoPage() || shouldPauseForOverlay()) {
      pendingTexts.clear();
      return;
    }

    const currentVideoId = extractYouTubeVideoId();
    if (isNetworkTranslatedForVideo(currentVideoId)) {
      pendingTexts.clear();
      return;
    }

    if (Date.now() < backoffUntil) {
      pendingTexts.clear();
      return;
    }

    // Single-flight guard: avoid overlapping/orphaned requests on rolling DOM captions.
    if (activeFetchController) {
      return;
    }

    const items: TranslateItem[] = [];
    let totalChars = 0;
    const batchTexts: string[] = [];

    for (const text of Array.from(pendingTexts)) {
      pendingTexts.delete(text);
      if (inFlightTexts.has(text) || hasCachedTranslation(text) || isTextPendingInStream(text)) {
        continue;
      }
      if (text.length > MAX_TRANSLATE_ITEM_CHARS) continue;
      if (items.length >= MAX_BATCH_SIZE) {
        pendingTexts.add(text);
        continue;
      }
      if (items.length > 0 && totalChars + text.length > MAX_BATCH_TOTAL_CHARS) {
        pendingTexts.add(text);
        continue;
      }
      const id = `ytdom_${items.length}`;
      items.push({ id, text });
      batchTexts.push(text);
      inFlightTexts.add(text);
      totalChars += text.length;
    }

    if (items.length === 0) return;

    const apiClient = callbacks.apiClient ?? defaultApi;
    const requestEpoch = activeEpoch;
    const controller = new AbortController();
    activeFetchController = controller;
    markDomSubtitleStatus('translating');

    const itemById = new Map(items.map((item) => [item.id, item.text]));
    let translatedAny = false;
    const isStale = (): boolean =>
      disposed ||
      controller.signal.aborted ||
      requestEpoch !== activeEpoch ||
      !isSubtitleEnabled() ||
      isPassthroughActive();

    const handleTranslatedItem = (id: string, translatedRaw: string): void => {
      if (isStale()) return;
      const orig = itemById.get(id);
      const translated = String(translatedRaw ?? '').trim();
      if (!orig || !translated) return;
      setCacheEntry(orig, translated);
      callbacks.onPrefillCache?.(orig, translated);
      applyTranslationToVisibleSegments(orig, translated);
      translatedAny = true;
    };

    try {
      if (typeof apiClient.translateBatchStream === 'function') {
        const seenIds = new Set<string>();
        let profileNotified = false;
        const response = await apiClient.translateBatchStream(items, {
          mode: 'subtitle',
          microBatchSize: 5,
          signal: controller.signal,
          onProfile: (profile, model) => {
            if (profileNotified || isStale()) return;
            profileNotified = true;
            callbacks.onTranslationProfile?.(profile, model);
          },
          onItem: (ev) => {
            if (seenIds.has(ev.id)) return;
            seenIds.add(ev.id);
            handleTranslatedItem(ev.id, ev.translated_text);
          },
        });
        if (isStale()) {
          return;
        }
        if (response?.translation_profile && response?.model && !profileNotified) {
          profileNotified = true;
          callbacks.onTranslationProfile?.(response.translation_profile, response.model);
        }
        for (const res of response?.results ?? []) {
          if (seenIds.has(res.id)) continue;
          seenIds.add(res.id);
          handleTranslatedItem(res.id, res.translated_text);
        }
      } else {
        const response = await apiClient.translateBatch(items, 'subtitle', controller.signal);
        if (isStale()) {
          return;
        }

        if (response?.translation_profile && response?.model) {
          callbacks.onTranslationProfile?.(response.translation_profile, response.model);
        }

        for (const res of response?.results ?? []) {
          handleTranslatedItem(res.id, res.translated_text);
        }
      }

      consecutiveErrors = 0;
      backoffUntil = 0;
      if (translatedAny) {
        markDomSubtitleStatus('done');
      }
    } catch (err) {
      const errObj = err as { name?: unknown; code?: unknown } | null;
      if (
        controller.signal.aborted ||
        errObj?.name === 'AbortError' ||
        errObj?.code === 'ABORTED'
      ) {
        return;
      }
      console.warn('[Mars Translator] Gagal menerjemahkan live caption YouTube:', err);
      consecutiveErrors += 1;
      if (consecutiveErrors >= ERROR_BACKOFF_THRESHOLD) {
        backoffUntil = Date.now() + ERROR_BACKOFF_MS;
      }
      markDomSubtitleStatus('error');
    } finally {
      if (activeFetchController === controller) {
        activeFetchController = null;
      }
      for (const text of batchTexts) {
        inFlightTexts.delete(text);
      }
      if (!disposed && isActiveOnVideoPage() && pendingTexts.size > 0 && Date.now() >= backoffUntil) {
        scheduleFlush();
      }
    }
  }

  function scheduleFlush(): void {
    if (debounceTimer) clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      debounceTimer = null;
      void flushPending();
    }, CAPTION_DEBOUNCE_MS);
  }

  function scanAndTranslate(): void {
    if (disposed || typeof document === 'undefined') return;
    if (typeof document.querySelectorAll !== 'function') return;
    if (!isActiveOnVideoPage() || shouldPauseForOverlay()) return;

    const currentVideoId = extractYouTubeVideoId();
    if (isNetworkTranslatedForVideo(currentVideoId)) return;

    const segments = document.querySelectorAll(CAPTION_SEGMENT_SELECTOR);
    let queuedAny = false;

    segments.forEach((node) => {
      const el = node as HTMLElement;
      const rawText = (el.textContent ?? '').trim();
      if (!rawText || rawText.length > MAX_TRANSLATE_ITEM_CHARS) return;

      const recordedTranslated = el.dataset?.marsCaptionTranslated;
      if (
        recordedTranslated &&
        (recordedTranslated === rawText ||
          collapseCaptionWhitespace(recordedTranslated) === collapseCaptionWhitespace(rawText))
      ) {
        return;
      }

      if (el.dataset) {
        el.dataset.marsCaptionOrig = rawText;
        delete el.dataset.marsCaptionTranslated;
      }

      if (shouldSkipTranslation(rawText)) {
        return;
      }

      const cached = getCachedTranslation(rawText);
      if (cached) {
        if (el.dataset) {
          el.dataset.marsCaptionTranslated = cached;
        }
        el.textContent = cached;
        markDomSubtitleStatus('done');
        return;
      }

      if (!inFlightTexts.has(rawText) && !isTextPendingInStream(rawText)) {
        pendingTexts.add(rawText);
        queuedAny = true;
      }
    });

    if (queuedAny) {
      scheduleFlush();
    }
  }

  function disconnectObserver(): void {
    if (domReadyListener && typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('DOMContentLoaded', domReadyListener);
      domReadyListener = null;
    }
    observer?.disconnect();
    observer = null;
    observedTarget = null;
  }

  function restoreCaptions(): void {
    activeEpoch += 1;
    abortInFlightFetch();
    pendingTexts.clear();
    if (debounceTimer) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }
    if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
      return;
    }
    const segments = document.querySelectorAll(`${CAPTION_SEGMENT_SELECTOR}[data-mars-caption-orig]`);
    segments.forEach((node) => {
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
  }

  function clearCache(): void {
    activeEpoch += 1;
    abortInFlightFetch();
    captionCache.clear();
    pendingTexts.clear();
    consecutiveErrors = 0;
    backoffUntil = 0;
  }

  function resetForVideo(): void {
    activeEpoch += 1;
    abortInFlightFetch();
    pendingTexts.clear();
    consecutiveErrors = 0;
    backoffUntil = 0;
    if (debounceTimer) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }
  }

  function resolveObservationTarget(): Node | null {
    if (typeof document === 'undefined') return null;
    if (typeof document.querySelector === 'function') {
      const scoped = document.querySelector(PLAYER_ROOT_SELECTOR);
      if (scoped) return scoped;
    }
    return document.body || document.documentElement || null;
  }

  function ensureScopedObserver(): void {
    if (disposed || typeof document === 'undefined' || typeof MutationObserver !== 'function') {
      return;
    }
    if (!isSubtitleEnabled() || extractYouTubeVideoId() === null) {
      disconnectObserver();
      return;
    }
    const nextTarget = resolveObservationTarget();
    if (!nextTarget) {
      if (!domReadyListener && typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
        domReadyListener = () => {
          domReadyListener = null;
          ensureScopedObserver();
        };
        window.addEventListener('DOMContentLoaded', domReadyListener, { once: true });
      }
      return;
    }
    if (observer && observedTarget === nextTarget) {
      return;
    }
    observer?.disconnect();
    observedTarget = nextTarget;
    observer = new MutationObserver((mutations) => {
      if (!isActiveOnVideoPage() || shouldPauseForOverlay()) return;
      // Upgrade scope to #movie_player / .ytp-caption-window-container once player mounts.
      if (
        (observedTarget === document.body || observedTarget === document.documentElement) &&
        typeof document.querySelector === 'function'
      ) {
        const scoped = document.querySelector(PLAYER_ROOT_SELECTOR);
        if (scoped && scoped !== observedTarget) {
          ensureScopedObserver();
        }
      }
      for (const mutation of mutations) {
        const targetNode = mutation.target;
        const targetEl =
          targetNode.nodeType === 1 ? (targetNode as Element) : targetNode.parentElement;
        const className = typeof targetEl?.className === 'string' ? targetEl.className : '';
        if (
          className &&
          (className.includes('ytp-progress') ||
            className.includes('ytp-time-') ||
            className.includes('ytp-scrubber'))
        ) {
          continue;
        }
        if (
          className.includes('ytp-caption') ||
          className.includes('caption-window') ||
          targetEl?.closest?.(CAPTION_CONTAINER_SELECTOR) ||
          targetEl?.matches?.(CAPTION_SEGMENT_SELECTOR)
        ) {
          scanAndTranslate();
          return;
        }
        if (mutation.type === 'childList' && mutation.addedNodes?.length) {
          for (const added of mutation.addedNodes) {
            if (!added || added.nodeType !== 1) continue;
            const addedEl = added as Element;
            const addedCls = typeof addedEl.className === 'string' ? addedEl.className : '';
            if (
              addedCls.includes('ytp-caption') ||
              addedCls.includes('caption-window') ||
              addedEl.matches?.(`${CAPTION_CONTAINER_SELECTOR}, ${CAPTION_SEGMENT_SELECTOR}`) ||
              (addedEl.childElementCount > 0 && addedEl.querySelector?.(CAPTION_SEGMENT_SELECTOR))
            ) {
              scanAndTranslate();
              return;
            }
          }
        }
      }
    });

    observer.observe(nextTarget, {
      childList: true,
      subtree: true,
      characterData: true,
    });
    scanAndTranslate();
  }

  function setEnabled(enabled: boolean): void {
    if (disposed) return;
    if (enabled && isSubtitleEnabled() && extractYouTubeVideoId() !== null) {
      consecutiveErrors = 0;
      backoffUntil = 0;
      ensureScopedObserver();
      scanAndTranslate();
    } else {
      disconnectObserver();
      restoreCaptions();
    }
  }

  ensureScopedObserver();

  return {
    setEnabled,
    ingestStreamTranslation,
    hasCachedTranslation,
    getCachedTranslation,
    scanAndTranslate: () => {
      ensureScopedObserver();
      scanAndTranslate();
    },
    restoreCaptions,
    clearCache,
    resetForVideo: () => {
      resetForVideo();
      ensureScopedObserver();
    },
    dispose(): void {
      disposed = true;
      activeEpoch += 1;
      abortInFlightFetch();
      disconnectObserver();
      if (debounceTimer) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      pendingTexts.clear();
      inFlightTexts.clear();
    },
  };
}
