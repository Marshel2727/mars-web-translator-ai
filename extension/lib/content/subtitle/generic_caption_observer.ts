import { api as defaultApi } from '~/utils/api';
import {
  MAX_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_TRANSLATE_ITEM_CHARS,
} from '~/utils/constants';
import { shouldSkipTranslation } from '~/utils/language_detector';
import type { TranslateItem } from '~/utils/types';
import { getMarsWindow, type SubtitleTranslatorCallbacks } from './shared';

export const GENERIC_CAPTION_SELECTORS = [
  '.vjs-text-track-display',
  '.shaka-text-container',
  '.jw-captions',
  '.plyr__captions',
  '[data-purpose="captions-cue-text"]',
  '.captions-text',
  '.caption-window',
].join(', ');

const PLAYER_SCOPED_CAPTION_SELECTORS = [
  '[data-testid*="caption"]',
  '[class*="caption-text"]',
  '[class*="captions-display"]',
].join(', ');

const VIDEO_PLAYER_ROOT_SELECTORS = [
  '.video-js',
  '.shaka-video-container',
  '.jwplayer',
  '.plyr',
  '[data-testid*="video-player"]',
  '[class*="video-player"]',
  '[class*="VideoPlayer"]',
  '[class*="player-container"]',
].join(', ');

const IGNORED_LEAF_TAGS = new Set(['SCRIPT', 'STYLE', 'BUTTON', 'SVG', 'PATH', 'INPUT', 'SELECT']);
const CAPTION_DEBOUNCE_MS = 80;
const MAX_CAPTION_CACHE_SIZE = 1000;
const ERROR_BACKOFF_THRESHOLD = 3;
const ERROR_BACKOFF_MS = 15000;

function collapseWhitespace(text: string): string {
  return String(text ?? '')
    .replace(/\s+/g, ' ')
    .trim();
}

export interface GenericDomCaptionDetection {
  active: boolean;
  visibleSegments: number;
}

export interface GenericCaptionObserverDeps {
  callbacks?: SubtitleTranslatorCallbacks;
  isSubtitleEnabled?: () => boolean;
  isPassthroughActive?: () => boolean;
}

export interface GenericCaptionObserverController {
  setEnabled: (enabled: boolean) => void;
  scanAndTranslate: () => void;
  restoreCaptions: () => void;
  clearCache: () => void;
  resetForVideo: () => void;
  dispose: () => void;
}

function collectPlayerScopes(): Element[] {
  if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
    return [];
  }
  const scopes = new Set<Element>();
  try {
    document.querySelectorAll(VIDEO_PLAYER_ROOT_SELECTORS).forEach((el) => {
      scopes.add(el);
    });
    document.querySelectorAll('video').forEach((video) => {
      const parent = video.parentElement;
      if (parent && parent !== document.body && parent !== document.documentElement) {
        scopes.add(parent);
      }
    });
  } catch {
    // Ignore selector errors in minimal DOM environments.
  }
  return Array.from(scopes);
}

function collectLeafCaptionElements(root: Element, out: Set<HTMLElement>): void {
  const tag = (root.tagName || '').toUpperCase();
  if (IGNORED_LEAF_TAGS.has(tag)) return;

  const children = (root as { children?: ArrayLike<Element> }).children;
  const childCount = children ? children.length : 0;

  if (childCount === 0) {
    const text = (root.textContent ?? '').trim();
    if (text.length > 0) {
      out.add(root as HTMLElement);
    }
    return;
  }

  let addedDescendant = false;
  for (let i = 0; i < childCount; i += 1) {
    const child = children![i];
    if (!child) continue;
    const beforeSize = out.size;
    collectLeafCaptionElements(child, out);
    if (out.size > beforeSize) {
      addedDescendant = true;
    }
  }

  if (!addedDescendant) {
    const text = (root.textContent ?? '').trim();
    if (text.length > 0) {
      out.add(root as HTMLElement);
    }
  }
}

function queryGenericCaptionElements(): HTMLElement[] {
  if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
    return [];
  }

  const leaves = new Set<HTMLElement>();

  try {
    document.querySelectorAll(GENERIC_CAPTION_SELECTORS).forEach((container) => {
      // Skip YouTube-specific segments (handled by youtube_caption_observer).
      if (
        typeof (container as Element).matches === 'function' &&
        (container as Element).matches('.ytp-caption-segment')
      ) {
        return;
      }
      collectLeafCaptionElements(container, leaves);
    });
  } catch {
    // Ignore selector errors.
  }

  // Broader caption selectors are strictly scoped inside video player containers so normal page text is never touched.
  const playerScopes = collectPlayerScopes();
  for (const scope of playerScopes) {
    if (typeof scope.querySelectorAll !== 'function') continue;
    try {
      scope.querySelectorAll(PLAYER_SCOPED_CAPTION_SELECTORS).forEach((el) => {
        collectLeafCaptionElements(el, leaves);
      });
    } catch {
      // Ignore selector errors.
    }
  }

  return Array.from(leaves);
}

/**
 * Inspects non-YouTube custom player caption overlays for visible caption text.
 */
export function detectGenericDomCaptions(): GenericDomCaptionDetection {
  const elements = queryGenericCaptionElements();
  let visibleSegments = 0;
  for (const el of elements) {
    if ((el.textContent ?? '').trim().length > 0) {
      visibleSegments += 1;
    }
  }
  return {
    active: visibleSegments > 0,
    visibleSegments,
  };
}

/**
 * Creates a strictly gated DOM caption observer for non-YouTube custom caption overlays
 * (Video.js, Shaka, JWPlayer, Plyr, Udemy, Frontend Masters/master.dev, etc.).
 * Attaches ZERO MutationObservers while disabled.
 */
export function createGenericCaptionObserver({
  callbacks = {},
  isSubtitleEnabled = () => false,
  isPassthroughActive = () => false,
}: GenericCaptionObserverDeps = {}): GenericCaptionObserverController {
  const captionCache = new Map<string, string>();
  const inFlightTexts = new Set<string>();
  const pendingTexts = new Set<string>();
  const trackedElements = new Set<HTMLElement>();
  let observer: MutationObserver | null = null;
  let observedTarget: Node | null = null;
  let debounceTimer: ReturnType<typeof setTimeout> | null = null;
  let activeFetchController: AbortController | null = null;
  let enabled = false;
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

  function isActive(): boolean {
    return !disposed && enabled && isSubtitleEnabled() && !isPassthroughActive();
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
    const collapsed = collapseWhitespace(trimmed);
    if (collapsed && collapsed !== trimmed) {
      setSingleCacheKey(collapsed, translated);
    }
  }

  function lookupCached(text: string): string | undefined {
    const trimmed = String(text ?? '').trim();
    if (!trimmed) return undefined;

    if (callbacks.lookupLocalCache) {
      const localDirect = callbacks.lookupLocalCache(trimmed);
      if (localDirect) return localDirect;
      const collapsed = collapseWhitespace(trimmed);
      if (collapsed && collapsed !== trimmed) {
        const localCollapsed = callbacks.lookupLocalCache(collapsed);
        if (localCollapsed) return localCollapsed;
      }
    }

    const direct = captionCache.get(trimmed);
    if (direct !== undefined) {
      captionCache.delete(trimmed);
      captionCache.set(trimmed, direct);
      return direct;
    }
    const collapsed = collapseWhitespace(trimmed);
    if (collapsed && collapsed !== trimmed) {
      const collapsedHit = captionCache.get(collapsed);
      if (collapsedHit !== undefined) {
        captionCache.delete(collapsed);
        captionCache.set(collapsed, collapsedHit);
        return collapsedHit;
      }
    }
    return undefined;
  }

  function markDomStatus(status: 'translating' | 'done' | 'error'): void {
    const win = getMarsWindow();
    win.marsSubtitleDetected = true;
    win.marsSubtitleDetectedType = win.marsSubtitleDetectedType || 'dom';
    win.marsVideoInfo = win.marsVideoInfo || {};
    win.marsVideoInfo.subtitleDetected = true;
    if (!win.marsVideoInfo.subtitleFormat) {
      win.marsVideoInfo.subtitleFormat = 'dom';
    }
    if (!win.marsVideoInfo.subtitleLoadMethod) {
      win.marsVideoInfo.subtitleLoadMethod = 'dom';
    }
    win.marsVideoInfo.subtitleStatus = status;
  }

  function applyTranslationToVisibleElements(original: string, translated: string): boolean {
    const trimmedOrig = String(original ?? '').trim();
    const collapsedOrig = collapseWhitespace(trimmedOrig);
    if (!trimmedOrig || !translated) return false;

    let applied = false;
    const elements = queryGenericCaptionElements();
    for (const el of elements) {
      const currentText = (el.textContent ?? '').trim();
      if (!currentText) continue;

      const recordedTranslated = el.dataset?.marsCaptionTranslated;
      if (
        recordedTranslated &&
        (currentText === recordedTranslated ||
          collapseWhitespace(currentText) === collapseWhitespace(recordedTranslated))
      ) {
        continue;
      }

      const collapsedCurrent = collapseWhitespace(currentText);
      const recordedOrig = el.dataset?.marsCaptionOrig;
      const collapsedRecorded = recordedOrig ? collapseWhitespace(recordedOrig) : '';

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
          el.dataset.marsGenericCaption = '1';
        }
        trackedElements.add(el);
        el.textContent = translated;
        applied = true;
      }
    }
    return applied;
  }

  async function flushPending(): Promise<void> {
    if (disposed || pendingTexts.size === 0) return;
    if (!isActive()) {
      pendingTexts.clear();
      return;
    }
    if (Date.now() < backoffUntil) {
      pendingTexts.clear();
      return;
    }

    // Single-flight guard: avoid overlapping/orphaned requests on live caption updates.
    if (activeFetchController) {
      return;
    }

    const items: TranslateItem[] = [];
    const batchTexts: string[] = [];
    let totalChars = 0;

    for (const text of Array.from(pendingTexts)) {
      pendingTexts.delete(text);
      if (inFlightTexts.has(text)) continue;
      const cached = lookupCached(text);
      if (cached) {
        applyTranslationToVisibleElements(text, cached);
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
      const id = `gendom_${items.length}`;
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
    markDomStatus('translating');

    const itemById = new Map(items.map((item) => [item.id, item.text]));
    let translatedAny = false;
    const isStale = (): boolean =>
      disposed || controller.signal.aborted || requestEpoch !== activeEpoch || !isActive();

    const handleTranslatedItem = (id: string, translatedRaw: string): void => {
      if (isStale()) return;
      const orig = itemById.get(id);
      const translated = String(translatedRaw ?? '').trim();
      if (!orig || !translated) return;
      setCacheEntry(orig, translated);
      callbacks.onPrefillCache?.(orig, translated);
      applyTranslationToVisibleElements(orig, translated);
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
        if (isStale()) return;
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
        if (isStale()) return;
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
        markDomStatus('done');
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
      console.warn('[Mars Translator] Gagal menerjemahkan live caption overlay:', err);
      consecutiveErrors += 1;
      if (consecutiveErrors >= ERROR_BACKOFF_THRESHOLD) {
        backoffUntil = Date.now() + ERROR_BACKOFF_MS;
      }
      markDomStatus('error');
    } finally {
      if (activeFetchController === controller) {
        activeFetchController = null;
      }
      for (const text of batchTexts) {
        inFlightTexts.delete(text);
      }
      if (!disposed && isActive() && pendingTexts.size > 0 && Date.now() >= backoffUntil) {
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
    if (!isActive() || typeof document === 'undefined') return;

    const elements = queryGenericCaptionElements();
    let queuedAny = false;

    for (const el of elements) {
      const rawText = (el.textContent ?? '').trim();
      if (!rawText || rawText.length > MAX_TRANSLATE_ITEM_CHARS) continue;

      const recordedTranslated = el.dataset?.marsCaptionTranslated;
      if (
        recordedTranslated &&
        (recordedTranslated === rawText ||
          collapseWhitespace(recordedTranslated) === collapseWhitespace(rawText))
      ) {
        continue;
      }

      if (shouldSkipTranslation(rawText)) {
        continue;
      }

      if (el.dataset) {
        el.dataset.marsCaptionOrig = rawText;
        el.dataset.marsGenericCaption = '1';
        delete el.dataset.marsCaptionTranslated;
      }
      trackedElements.add(el);

      const cached = lookupCached(rawText);
      if (cached) {
        if (el.dataset) {
          el.dataset.marsCaptionTranslated = cached;
        }
        el.textContent = cached;
        markDomStatus('done');
        continue;
      }

      if (!inFlightTexts.has(rawText)) {
        pendingTexts.add(rawText);
        queuedAny = true;
      }
    }

    if (queuedAny) {
      scheduleFlush();
    }
  }

  function resolveScopedTarget(): Node | null {
    if (typeof document === 'undefined') return null;

    if (typeof document.querySelector === 'function') {
      try {
        const playerRoot = document.querySelector(VIDEO_PLAYER_ROOT_SELECTORS);
        if (playerRoot) return playerRoot;
        const captionContainer = document.querySelector(GENERIC_CAPTION_SELECTORS);
        if (captionContainer) return captionContainer.parentElement || captionContainer;
      } catch {
        // Ignore selector errors.
      }
    }

    const playerScopes = collectPlayerScopes();
    if (playerScopes.length > 0) {
      return playerScopes[0] ?? null;
    }

    return document.body || document.documentElement || null;
  }

  function disconnectObserver(): void {
    observer?.disconnect();
    observer = null;
    observedTarget = null;
  }

  function ensureScopedObserver(): void {
    if (disposed || !enabled || !isSubtitleEnabled()) {
      disconnectObserver();
      return;
    }
    if (typeof document === 'undefined' || typeof MutationObserver !== 'function') {
      return;
    }

    const nextTarget = resolveScopedTarget();
    if (!nextTarget) return;
    if (observer && observedTarget === nextTarget) return;

    observer?.disconnect();
    observedTarget = nextTarget;
    observer = new MutationObserver(() => {
      if (!isActive()) return;
      // Upgrade from body/documentElement once a tighter player/caption container appears.
      if (observedTarget === document.body || observedTarget === document.documentElement) {
        const tighter = resolveScopedTarget();
        if (tighter && tighter !== observedTarget) {
          ensureScopedObserver();
        }
      }
      scanAndTranslate();
    });

    observer.observe(nextTarget, {
      childList: true,
      subtree: true,
      characterData: true,
    });
  }

  function restoreCaptions(): void {
    activeEpoch += 1;
    abortInFlightFetch();
    pendingTexts.clear();
    if (debounceTimer) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }

    const toRestore = new Set<HTMLElement>(trackedElements);
    if (typeof document !== 'undefined' && typeof document.querySelectorAll === 'function') {
      try {
        document.querySelectorAll('[data-mars-generic-caption="1"]').forEach((node) => {
          toRestore.add(node as HTMLElement);
        });
      } catch {
        // Ignore selector errors.
      }
    }

    toRestore.forEach((el) => {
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
    trackedElements.clear();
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
    if (enabled && isSubtitleEnabled()) {
      ensureScopedObserver();
    }
  }

  function setEnabled(nextEnabled: boolean): void {
    if (disposed) return;
    enabled = Boolean(nextEnabled);
    if (enabled && isSubtitleEnabled()) {
      consecutiveErrors = 0;
      backoffUntil = 0;
      ensureScopedObserver();
      scanAndTranslate();
    } else {
      disconnectObserver();
      restoreCaptions();
    }
  }

  // Strictly gated: do NOT attach MutationObserver at construction time.
  return {
    setEnabled,
    scanAndTranslate: () => {
      if (!isActive()) return;
      ensureScopedObserver();
      scanAndTranslate();
    },
    restoreCaptions,
    clearCache,
    resetForVideo,
    dispose(): void {
      disposed = true;
      enabled = false;
      activeEpoch += 1;
      abortInFlightFetch();
      disconnectObserver();
      if (debounceTimer) {
        clearTimeout(debounceTimer);
        debounceTimer = null;
      }
      pendingTexts.clear();
      inFlightTexts.clear();
      trackedElements.clear();
    },
  };
}
