import type { WxtBrowser } from 'wxt/browser';
import {
  CACHE_SAVE_DELAY_MS,
  CACHE_STORAGE_KEY,
  LEGACY_CACHE_STORAGE_KEY,
  MAX_PERSISTENT_CACHE_ITEMS,
} from '~/utils/constants';
import type { SessionCacheSnapshot } from '~/utils/types';
import type { DomScannerOptions } from './dom_scanner';

export interface CacheContext {
  translationProfile?: string | null;
  model?: string | null;
  optionsFingerprint?: string | null;
}

export interface ApplyTranslationOptions {
  saveToCache?: boolean;
  cacheContext?: CacheContext | null;
  markProcessed?: boolean;
}

export interface CreateTextReplacerDeps {
  originalTextMap: Map<Text, string>;
  translationCache: Map<string, string>;
  isTranslatableNode: (node: Text, options?: DomScannerOptions) => boolean;
  getApplyingState: () => boolean;
  setApplyingState: (value: boolean) => void;
  getCacheContext: () => CacheContext | null | undefined;
  onCacheUpdated?: (
    context: CacheContext | null,
    entries: Record<string, string>,
  ) => void;
}

export interface TextReplacer {
  applyCachedTranslations: (nodes: Text[], context?: CacheContext | null) => number;
  applyTranslation: (
    node: Text,
    originalText: string,
    translatedText: string | null | undefined,
    options?: ApplyTranslationOptions,
  ) => boolean;
  beginApplying?: () => void;
  endApplying?: () => void;
  getAppliedTranslation: (node: Text) => string | undefined;
  getCachedTranslation: (
    text: string | null | undefined,
    context?: CacheContext | null,
  ) => string | undefined;
  hydrateFromSessionSnapshot?: (
    snapshot: SessionCacheSnapshot | null | undefined,
    currentOptionsFingerprint?: string,
  ) => CacheContext | null;
  isElementFrozen: (el: Element | null | undefined) => boolean;
  recordExternalRevert: (node: Node) => boolean;
  resetFlickerTracking: () => void;
  setCachedTranslation: (
    text: string | null | undefined,
    translatedText: string | null | undefined,
    context?: CacheContext | null,
  ) => void;
  initializePersistentCache: () => Promise<void>;
  restoreOriginalText: () => void;
  dispose?: () => void;
}

const FLICKER_WINDOW_MS = 5000;
const MAX_REVERTS_IN_WINDOW = 2;
const MAX_SAME_TEXT_WRITES_IN_WINDOW = 3;
const SESSION_SYNC_DELAY_MS = 250;

interface WriteActivity {
  lastOriginal: string;
  count: number;
  windowStart: number;
  lastPassId: number;
  lastNode: Text;
}

interface RevertActivity {
  count: number;
  windowStart: number;
}

function getLocalStorageArea(): WxtBrowser['storage']['local'] | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return (g.chrome ?? g.browser)?.storage?.local;
}

/**
 * Creates a stateful text replacement and translation cache controller for DOM text nodes.
 */
export function createTextReplacer({
  originalTextMap,
  translationCache,
  isTranslatableNode,
  getApplyingState: _getApplyingState,
  setApplyingState,
  getCacheContext,
  onCacheUpdated,
}: CreateTextReplacerDeps): TextReplacer {
  let cacheSaveTimer: ReturnType<typeof setTimeout> | null = null;
  let sessionSyncTimer: ReturnType<typeof setTimeout> | null = null;
  let pendingSessionContext: CacheContext | null = null;
  let pendingSessionEntries: Record<string, string> = {};
  let activeApplyBatchDepth = 0;
  let writePassCounter = 0;
  let activeBatchPassId = 0;
  let translatedTextMap = new WeakMap<Text, string>();
  let writeActivityMap = new WeakMap<Element, WriteActivity>();
  let revertActivityMap = new WeakMap<Element, RevertActivity>();
  let frozenElements = new WeakSet<Element>();

  function getAppliedTranslation(node: Text): string | undefined {
    return translatedTextMap.get(node);
  }

  function isElementFrozen(el: Element | null | undefined): boolean {
    if (!el) return false;
    const body = typeof document !== 'undefined' ? document.body : null;
    let current: Element | null | undefined = el;
    while (current) {
      if (frozenElements.has(current)) return true;
      if (current === body) break;
      current = current.parentElement;
    }
    return false;
  }

  function recordExternalRevert(node: Node): boolean {
    if (node.nodeType === 3) {
      translatedTextMap.delete(node as Text);
    }
    const parentElement = node.parentElement;
    if (!parentElement) return false;
    if (isElementFrozen(parentElement)) return true;

    const now = Date.now();
    const activity = revertActivityMap.get(parentElement);
    if (!activity || now - activity.windowStart >= FLICKER_WINDOW_MS) {
      revertActivityMap.set(parentElement, { count: 1, windowStart: now });
      return false;
    }

    activity.count += 1;
    if (activity.count >= MAX_REVERTS_IN_WINDOW) {
      frozenElements.add(parentElement);
      return true;
    }
    return false;
  }

  function recordWriteActivity(
    parentElement: Element | null | undefined,
    normalizedOriginal: string,
    node: Text,
    currentPassId: number,
  ): void {
    if (!parentElement) return;
    const now = Date.now();
    const activity = writeActivityMap.get(parentElement);
    if (
      !activity ||
      activity.lastOriginal !== normalizedOriginal ||
      now - activity.windowStart >= FLICKER_WINDOW_MS
    ) {
      writeActivityMap.set(parentElement, {
        lastOriginal: normalizedOriginal,
        count: 1,
        windowStart: now,
        lastPassId: currentPassId,
        lastNode: node,
      });
      return;
    }

    if (activity.lastPassId === currentPassId && activity.lastNode !== node) {
      return;
    }

    activity.lastPassId = currentPassId;
    activity.lastNode = node;
    activity.count += 1;
    if (activity.count >= MAX_SAME_TEXT_WRITES_IN_WINDOW) {
      frozenElements.add(parentElement);
    }
  }

  function resetFlickerTracking(): void {
    translatedTextMap = new WeakMap<Text, string>();
    writeActivityMap = new WeakMap<Element, WriteActivity>();
    revertActivityMap = new WeakMap<Element, RevertActivity>();
    frozenElements = new WeakSet<Element>();
  }

  function beginApplying(): void {
    if (activeApplyBatchDepth === 0) {
      writePassCounter += 1;
      activeBatchPassId = writePassCounter;
    }
    activeApplyBatchDepth += 1;
    setApplyingState(true);
  }

  function endApplying(): void {
    activeApplyBatchDepth = Math.max(0, activeApplyBatchDepth - 1);
    setTimeout(() => setApplyingState(false), 0);
  }

  function normalizeCacheText(text: unknown): string {
    return String(text ?? '')
      .replace(/\r\n/g, '\n')
      .replace(/\r/g, '\n')
      .trim();
  }

  function getCacheKey(text: unknown, explicitContext?: CacheContext | null): string | null {
    const context = explicitContext || getCacheContext?.();
    if (!context?.translationProfile || !context?.model) return null;
    return JSON.stringify([
      'translate',
      context.translationProfile,
      context.model,
      context.optionsFingerprint || '',
      normalizeCacheText(text),
    ]);
  }

  function getCachedTranslation(
    text: string | null | undefined,
    context?: CacheContext | null,
  ): string | undefined {
    const cacheKey = getCacheKey(text, context);
    return cacheKey ? translationCache.get(cacheKey) : undefined;
  }

  function trimTranslationCache(): void {
    while (translationCache.size > MAX_PERSISTENT_CACHE_ITEMS) {
      const oldestKey = translationCache.keys().next().value;
      if (oldestKey === undefined) break;
      translationCache.delete(oldestKey);
    }
  }

  async function savePersistentCache(): Promise<void> {
    const localStorage = getLocalStorageArea();
    if (!localStorage) return;
    trimTranslationCache();
    await localStorage.set({
      [CACHE_STORAGE_KEY]: Object.fromEntries(translationCache),
    });
  }

  function schedulePersistentCacheSave(): void {
    if (!getLocalStorageArea()) return;
    if (cacheSaveTimer) clearTimeout(cacheSaveTimer);
    cacheSaveTimer = setTimeout(() => {
      cacheSaveTimer = null;
      savePersistentCache().catch((error) => {
        console.warn('Mars Translator gagal menyimpan cache:', error);
      });
    }, CACHE_SAVE_DELAY_MS);
  }

  function getContextKey(ctx: CacheContext | null | undefined): string {
    if (!ctx?.translationProfile || !ctx?.model) return '';
    return `${ctx.translationProfile}\0${ctx.model}\0${ctx.optionsFingerprint || ''}`;
  }

  function flushPendingSessionSync(): void {
    if (!onCacheUpdated) return;
    const entries = pendingSessionEntries;
    const ctx = pendingSessionContext;
    pendingSessionEntries = {};
    pendingSessionContext = null;
    if (ctx && Object.keys(entries).length > 0) {
      onCacheUpdated(ctx, entries);
    }
  }

  function scheduleSessionCacheSync(
    ctx: CacheContext | null | undefined,
    cacheKey: string,
    translatedText: string,
  ): void {
    if (!onCacheUpdated || !ctx?.translationProfile || !ctx?.model) return;
    if (
      pendingSessionContext &&
      getContextKey(pendingSessionContext) !== getContextKey(ctx)
    ) {
      flushPendingSessionSync();
    }
    pendingSessionContext = {
      translationProfile: ctx.translationProfile,
      model: ctx.model,
      optionsFingerprint: ctx.optionsFingerprint || '',
    };
    pendingSessionEntries[cacheKey] = translatedText;

    if (sessionSyncTimer) clearTimeout(sessionSyncTimer);
    sessionSyncTimer = setTimeout(() => {
      sessionSyncTimer = null;
      flushPendingSessionSync();
    }, SESSION_SYNC_DELAY_MS);
  }

  function setCachedTranslation(
    text: string | null | undefined,
    translatedText: string | null | undefined,
    context?: CacheContext | null,
  ): void {
    const cacheKey = getCacheKey(text, context);
    const normalizedOriginal = normalizeCacheText(text);
    const normalizedTranslation = normalizeCacheText(translatedText || '');
    if (!cacheKey || !normalizedOriginal || !normalizedTranslation) return;
    if (normalizedOriginal === normalizedTranslation) return;

    if (translationCache.has(cacheKey)) translationCache.delete(cacheKey);
    translationCache.set(cacheKey, translatedText as string);
    trimTranslationCache();
    schedulePersistentCacheSave();
    scheduleSessionCacheSync(
      context || getCacheContext?.() || null,
      cacheKey,
      translatedText as string,
    );
  }

  function hydrateFromSessionSnapshot(
    snapshot: SessionCacheSnapshot | null | undefined,
    currentOptionsFingerprint?: string,
  ): CacheContext | null {
    const ctx = snapshot?.context;
    if (!ctx?.translationProfile || !ctx?.model) {
      return null;
    }
    if (
      currentOptionsFingerprint &&
      ctx.optionsFingerprint !== currentOptionsFingerprint
    ) {
      return null;
    }

    if (snapshot?.entries && typeof snapshot.entries === 'object') {
      for (const [key, value] of Object.entries(snapshot.entries)) {
        if (typeof key === 'string' && typeof value === 'string') {
          if (translationCache.has(key)) translationCache.delete(key);
          translationCache.set(key, value);
        }
      }
      trimTranslationCache();
    }

    return {
      translationProfile: ctx.translationProfile,
      model: ctx.model,
      optionsFingerprint: ctx.optionsFingerprint || '',
    };
  }

  async function initializePersistentCache(): Promise<void> {
    const localStorage = getLocalStorageArea();
    if (!localStorage) return;
    await localStorage.remove(LEGACY_CACHE_STORAGE_KEY);
    const data = await localStorage.get(CACHE_STORAGE_KEY);
    const storedCache = data?.[CACHE_STORAGE_KEY];
    if (!storedCache || typeof storedCache !== 'object') return;

    for (const [key, value] of Object.entries(storedCache as Record<string, unknown>)) {
      if (typeof key === 'string' && typeof value === 'string') {
        translationCache.set(key, value);
      }
    }
    trimTranslationCache();
  }

  function applyTranslation(
    node: Text,
    originalText: string,
    translatedText: string | null | undefined,
    options: ApplyTranslationOptions = {},
  ): boolean {
    if (!translatedText) return false;
    const normalizedOriginal = normalizeCacheText(originalText);
    if (normalizedOriginal === normalizeCacheText(translatedText)) {
      if (options.markProcessed && !originalTextMap.has(node)) {
        originalTextMap.set(node, originalText);
      }
      return false;
    }

    const parentElement = node.parentElement;
    if (isElementFrozen(parentElement)) {
      return false;
    }

    const leadingSpace = originalText.match(/^\s*/)?.[0] || '';
    const trailingSpace = originalText.match(/\s*$/)?.[0] || '';
    const nextValue = `${leadingSpace}${translatedText}${trailingSpace}`;
    const currentPassId =
      activeApplyBatchDepth > 0 ? activeBatchPassId : ++writePassCounter;

    if (options.saveToCache !== false) {
      setCachedTranslation(originalText, translatedText, options.cacheContext);
    }
    if (!originalTextMap.has(node)) originalTextMap.set(node, originalText);
    translatedTextMap.set(node, nextValue);
    node.nodeValue = nextValue;
    recordWriteActivity(parentElement, normalizedOriginal, node, currentPassId);
    return true;
  }

  function applyCachedTranslations(
    nodes: Text[],
    context?: CacheContext | null,
  ): number {
    if (!(context || getCacheContext?.())?.translationProfile) return 0;
    if (nodes.length === 0) return 0;

    let appliedCount = 0;
    beginApplying();
    try {
      for (const node of nodes) {
        const originalText = node.nodeValue ?? '';
        const cachedTranslation = getCachedTranslation(originalText, context);
        if (!cachedTranslation || !isTranslatableNode(node)) continue;
        if (
          applyTranslation(node, originalText, cachedTranslation, {
            saveToCache: false,
            cacheContext: context,
          })
        ) {
          appliedCount += 1;
        }
      }
    } finally {
      endApplying();
    }
    return appliedCount;
  }

  function restoreOriginalText(): void {
    beginApplying();
    try {
      originalTextMap.forEach((originalText, node) => {
        if (node.parentElement && document.body.contains(node.parentElement)) {
          node.nodeValue = originalText;
        }
      });
      originalTextMap.clear();
      resetFlickerTracking();
    } finally {
      endApplying();
    }
  }

  function dispose(): void {
    if (cacheSaveTimer) {
      clearTimeout(cacheSaveTimer);
      cacheSaveTimer = null;
    }
    if (sessionSyncTimer) {
      clearTimeout(sessionSyncTimer);
      sessionSyncTimer = null;
    }
    pendingSessionEntries = {};
    pendingSessionContext = null;
  }

  return {
    applyCachedTranslations,
    applyTranslation,
    beginApplying,
    endApplying,
    getAppliedTranslation,
    getCachedTranslation,
    hydrateFromSessionSnapshot,
    isElementFrozen,
    recordExternalRevert,
    resetFlickerTracking,
    setCachedTranslation,
    initializePersistentCache,
    restoreOriginalText,
    dispose,
  };
}
