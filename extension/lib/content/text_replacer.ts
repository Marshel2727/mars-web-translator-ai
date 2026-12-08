import type { WxtBrowser } from 'wxt/browser';
import {
  CACHE_SAVE_DELAY_MS,
  CACHE_STORAGE_KEY,
  LEGACY_CACHE_STORAGE_KEY,
  MAX_PERSISTENT_CACHE_ITEMS,
} from '~/utils/constants';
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
}

export interface TextReplacer {
  applyCachedTranslations: (nodes: Text[], context?: CacheContext | null) => number;
  applyTranslation: (
    node: Text,
    originalText: string,
    translatedText: string | null | undefined,
    options?: ApplyTranslationOptions,
  ) => boolean;
  getCachedTranslation: (
    text: string | null | undefined,
    context?: CacheContext | null,
  ) => string | undefined;
  setCachedTranslation: (
    text: string | null | undefined,
    translatedText: string | null | undefined,
    context?: CacheContext | null,
  ) => void;
  initializePersistentCache: () => Promise<void>;
  restoreOriginalText: () => void;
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
}: CreateTextReplacerDeps): TextReplacer {
  let cacheSaveTimer: ReturnType<typeof setTimeout> | null = null;

  function normalizeCacheText(text: unknown): string {
    return String(text ?? '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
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
  }

  async function initializePersistentCache(): Promise<void> {
    const localStorage = getLocalStorageArea();
    if (!localStorage) return;
    await localStorage.remove(LEGACY_CACHE_STORAGE_KEY);
    const data = await localStorage.get(CACHE_STORAGE_KEY);
    const storedCache = data[CACHE_STORAGE_KEY];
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
    if (normalizeCacheText(originalText) === normalizeCacheText(translatedText)) {
      if (options.markProcessed && !originalTextMap.has(node)) {
        originalTextMap.set(node, originalText);
      }
      return false;
    }

    const leadingSpace = originalText.match(/^\s*/)?.[0] || '';
    const trailingSpace = originalText.match(/\s*$/)?.[0] || '';
    if (options.saveToCache !== false) {
      setCachedTranslation(originalText, translatedText, options.cacheContext);
    }
    if (!originalTextMap.has(node)) originalTextMap.set(node, originalText);
    node.nodeValue = `${leadingSpace}${translatedText}${trailingSpace}`;
    return true;
  }

  function applyCachedTranslations(
    nodes: Text[],
    context?: CacheContext | null,
  ): number {
    if (!(context || getCacheContext?.())?.translationProfile) return 0;
    let appliedCount = 0;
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
    return appliedCount;
  }

  function restoreOriginalText(): void {
    setApplyingState(true);
    originalTextMap.forEach((originalText, node) => {
      if (node.parentElement && document.body.contains(node.parentElement)) {
        node.nodeValue = originalText;
      }
    });
    originalTextMap.clear();
    setTimeout(() => setApplyingState(false), 0);
  }

  return {
    applyCachedTranslations,
    applyTranslation,
    getCachedTranslation,
    setCachedTranslation,
    initializePersistentCache,
    restoreOriginalText,
  };
}
