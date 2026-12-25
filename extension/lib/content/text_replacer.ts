import type { WxtBrowser } from 'wxt/browser';
import {
  CACHE_SAVE_DELAY_MS,
  CACHE_STORAGE_KEY,
  LEGACY_CACHE_STORAGE_KEY,
  MAX_PERSISTENT_CACHE_ITEMS,
} from '~/utils/constants';
import { DEFAULT_SETTINGS } from '~/utils/settings';
import type { SessionCacheSnapshot } from '~/utils/types';
import type { DomScannerOptions } from './dom_scanner';

export interface CacheContext {
  translationProfile?: string | null;
  model?: string | null;
  optionsFingerprint?: string | null;
}

export interface ApplyTranslationOptions {
  saveToCache?: boolean;
  syncSession?: boolean;
  cacheContext?: CacheContext | null;
  markProcessed?: boolean;
}

export interface ApplyCachedOptions {
  skipValidation?: boolean;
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
  applyCachedTranslations: (
    nodes: Text[],
    context?: CacheContext | null,
    options?: ApplyCachedOptions,
  ) => number;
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
    syncSession?: boolean,
  ) => void;
  initializePersistentCache: () => Promise<void>;
  releaseInMemoryCache: () => void;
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
  let cacheIdleSaveId: number | null = null;
  let cacheDirty = false;
  let sessionSyncTimer: ReturnType<typeof setTimeout> | null = null;
  let pendingSessionContext: CacheContext | null = null;
  let pendingSessionEntries: Record<string, string> = {};
  let activeApplyBatchDepth = 0;
  let writePassCounter = 0;
  let activeBatchPassId = 0;
  let lastKeyProfile = '';
  let lastKeyModel = '';
  let lastKeyOptions = '';
  let lastKeyPrefix = '';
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
    const profile = context.translationProfile;
    const model = context.model;
    const opts = context.optionsFingerprint || '';
    if (
      profile !== lastKeyProfile ||
      model !== lastKeyModel ||
      opts !== lastKeyOptions ||
      !lastKeyPrefix
    ) {
      lastKeyProfile = profile;
      lastKeyModel = model;
      lastKeyOptions = opts;
      lastKeyPrefix = `["translate",${JSON.stringify(profile)},${JSON.stringify(model)},${JSON.stringify(opts)},`;
    }
    return `${lastKeyPrefix}${JSON.stringify(normalizeCacheText(text))}]`;
  }

  function getCachedTranslation(
    text: string | null | undefined,
    context?: CacheContext | null,
  ): string | undefined {
    if (translationCache.size === 0) return undefined;
    const cacheKey = getCacheKey(text, context);
    if (!cacheKey) return undefined;
    const value = translationCache.get(cacheKey);
    if (value !== undefined) {
      translationCache.delete(cacheKey);
      translationCache.set(cacheKey, value);
    }
    return value;
  }

  function trimTranslationCache(): void {
    while (translationCache.size > MAX_PERSISTENT_CACHE_ITEMS) {
      const oldestKey = translationCache.keys().next().value;
      if (oldestKey === undefined) break;
      translationCache.delete(oldestKey);
    }
  }

  async function savePersistentCache(): Promise<void> {
    if (!cacheDirty) return;
    const localStorage = getLocalStorageArea();
    if (!localStorage) return;
    cacheDirty = false;
    trimTranslationCache();
    try {
      await localStorage.set({
        [CACHE_STORAGE_KEY]: Object.fromEntries(translationCache),
      });
    } catch (error) {
      cacheDirty = true;
      throw error;
    }
  }

  function schedulePersistentCacheSave(): void {
    if (!cacheDirty || !getLocalStorageArea()) return;
    if (cacheSaveTimer) clearTimeout(cacheSaveTimer);
    if (cacheIdleSaveId !== null && typeof cancelIdleCallback === 'function') {
      cancelIdleCallback(cacheIdleSaveId);
      cacheIdleSaveId = null;
    }
    cacheSaveTimer = setTimeout(() => {
      cacheSaveTimer = null;
      const runSave = (): void => {
        cacheIdleSaveId = null;
        savePersistentCache().catch((error) => {
          console.warn('Mars Translator gagal menyimpan cache:', error);
        });
      };
      if (typeof requestIdleCallback === 'function') {
        cacheIdleSaveId = requestIdleCallback(runSave, { timeout: 2000 });
      } else {
        runSave();
      }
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
    syncSession = true,
  ): void {
    const cacheKey = getCacheKey(text, context);
    const normalizedOriginal = normalizeCacheText(text);
    const normalizedTranslation = normalizeCacheText(translatedText || '');
    if (!cacheKey || !normalizedOriginal || !normalizedTranslation) return;
    if (normalizedOriginal === normalizedTranslation) return;

    if (translationCache.get(cacheKey) === translatedText) {
      return;
    }

    if (translationCache.has(cacheKey)) translationCache.delete(cacheKey);
    translationCache.set(cacheKey, translatedText as string);
    cacheDirty = true;
    trimTranslationCache();
    schedulePersistentCacheSave();
    if (syncSession) {
      scheduleSessionCacheSync(
        context || getCacheContext?.() || null,
        cacheKey,
        translatedText as string,
      );
    }
  }

  function normalizeOptionsFingerprint(raw: string | null | undefined): string {
    if (!raw) return '';
    try {
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return raw;
      }
      return JSON.stringify({
        numCtx: parsed.numCtx ?? DEFAULT_SETTINGS.numCtx,
        numPredict: parsed.numPredict ?? DEFAULT_SETTINGS.numPredict,
        temperature: parsed.temperature ?? DEFAULT_SETTINGS.temperature,
        topP: parsed.topP ?? DEFAULT_SETTINGS.topP,
      });
    } catch {
      return raw;
    }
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
      normalizeOptionsFingerprint(ctx.optionsFingerprint) !==
        normalizeOptionsFingerprint(currentOptionsFingerprint)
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
    const data = await localStorage.get([CACHE_STORAGE_KEY, LEGACY_CACHE_STORAGE_KEY]);
    if (
      data &&
      Object.prototype.hasOwnProperty.call(data, LEGACY_CACHE_STORAGE_KEY) &&
      data[LEGACY_CACHE_STORAGE_KEY] !== undefined
    ) {
      await localStorage.remove(LEGACY_CACHE_STORAGE_KEY);
    }
    const storedCache = data?.[CACHE_STORAGE_KEY];
    if (!storedCache || typeof storedCache !== 'object') return;

    for (const [key, value] of Object.entries(storedCache as Record<string, unknown>)) {
      if (
        typeof key === 'string' &&
        typeof value === 'string' &&
        !translationCache.has(key)
      ) {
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
      setCachedTranslation(
        originalText,
        translatedText,
        options.cacheContext,
        options.syncSession !== false,
      );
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
    options: ApplyCachedOptions = {},
  ): number {
    if (translationCache.size === 0) return 0;
    if (!(context || getCacheContext?.())?.translationProfile) return 0;
    if (nodes.length === 0) return 0;

    // Two-phase Read -> Write to prevent forced synchronous layout reflow thrashing.
    const matched: Array<{ node: Text; originalText: string; cachedTranslation: string }> = [];
    const skipValidation = Boolean(options.skipValidation);

    for (const node of nodes) {
      if (originalTextMap.has(node)) continue;
      const originalText = node.nodeValue ?? '';
      const cachedTranslation = getCachedTranslation(originalText, context);
      if (!cachedTranslation) continue;
      if (skipValidation) {
        if (isElementFrozen(node.parentElement)) continue;
      } else if (!isTranslatableNode(node)) {
        continue;
      }
      matched.push({ node, originalText, cachedTranslation });
    }

    if (matched.length === 0) return 0;

    let appliedCount = 0;
    beginApplying();
    try {
      for (const entry of matched) {
        if (
          applyTranslation(entry.node, entry.originalText, entry.cachedTranslation, {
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

  function releaseInMemoryCache(): void {
    if (cacheSaveTimer) {
      clearTimeout(cacheSaveTimer);
      cacheSaveTimer = null;
    }
    if (cacheIdleSaveId !== null && typeof cancelIdleCallback === 'function') {
      cancelIdleCallback(cacheIdleSaveId);
      cacheIdleSaveId = null;
    }
    if (sessionSyncTimer) {
      clearTimeout(sessionSyncTimer);
      sessionSyncTimer = null;
    }
    flushPendingSessionSync();
    if (cacheDirty) {
      const localStorage = getLocalStorageArea();
      if (localStorage && translationCache.size > 0) {
        cacheDirty = false;
        trimTranslationCache();
        const snapshot = Object.fromEntries(translationCache);
        localStorage.set({ [CACHE_STORAGE_KEY]: snapshot }).catch((error) => {
          console.warn('Mars Translator gagal menyimpan cache sebelum pelepasan memori:', error);
        });
      } else {
        cacheDirty = false;
      }
    }
    translationCache.clear();
    lastKeyProfile = '';
    lastKeyModel = '';
    lastKeyOptions = '';
    lastKeyPrefix = '';
  }

  function dispose(): void {
    if (cacheSaveTimer) {
      clearTimeout(cacheSaveTimer);
      cacheSaveTimer = null;
    }
    if (cacheIdleSaveId !== null && typeof cancelIdleCallback === 'function') {
      cancelIdleCallback(cacheIdleSaveId);
      cacheIdleSaveId = null;
    }
    if (sessionSyncTimer) {
      clearTimeout(sessionSyncTimer);
      sessionSyncTimer = null;
    }
    cacheDirty = false;
    pendingSessionEntries = {};
    pendingSessionContext = null;
    translationCache.clear();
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
    releaseInMemoryCache,
    restoreOriginalText,
    dispose,
  };
}
