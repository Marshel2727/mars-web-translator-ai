import type { WxtBrowser } from 'wxt/browser';
import {
  MAX_SESSION_CACHE_ITEMS,
  SESSION_CACHE_STORAGE_KEY,
  SESSION_PROFILE_STORAGE_KEY,
} from '../../utils/constants';
import type {
  OllamaInferenceOptions,
  SessionCacheContext,
  SessionCacheSnapshot,
} from '../../utils/types';

const SESSION_CACHE_SAVE_DELAY_MS = 1000;

type StorageNamespace = WxtBrowser['storage'];

interface SessionStorageArea {
  get?: (
    keys?: string | string[] | Record<string, unknown> | null,
  ) => Promise<Record<string, unknown>>;
  set?: (items: Record<string, unknown>) => Promise<void>;
  remove?: (keys: string | string[]) => Promise<void>;
}

const sessionCacheMap = new Map<string, string>();
let sessionProfileContext: SessionCacheContext | null = null;
let sessionCacheHydrated = false;
let sessionCacheHydratePromise: Promise<void> | null = null;
let sessionCacheSaveTimer: ReturnType<typeof setTimeout> | null = null;
let sessionCacheDirty = false;
let sessionCacheEpoch = 0;

/**
 * Resolves the active WebExtension browser namespace (`chrome` or `browser`).
 */
export function getExtensionBrowser(): Partial<WxtBrowser> | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser;
}

function getSessionStorageArea(): SessionStorageArea | undefined {
  const storage = getExtensionBrowser()?.storage as
    | (Partial<StorageNamespace> & { session?: SessionStorageArea })
    | undefined;
  return storage?.session;
}

function normalizeCacheText(text: unknown): string {
  return String(text ?? '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .trim();
}

/**
 * Builds a stable JSON fingerprint for Ollama inference options used in session cache keys.
 */
export function buildOptionsFingerprint(options?: OllamaInferenceOptions): string {
  const profileOptions: Record<string, unknown> = {};
  if (options?.num_ctx != null) profileOptions.numCtx = options.num_ctx;
  if (options?.num_predict != null) profileOptions.numPredict = options.num_predict;
  if (options?.temperature != null) profileOptions.temperature = options.temperature;
  if (options?.top_p != null) profileOptions.topP = options.top_p;
  return JSON.stringify(profileOptions);
}

function isSameSessionContext(
  a: SessionCacheContext | null,
  b: SessionCacheContext | null,
): boolean {
  if (!a || !b) return false;
  return (
    a.translationProfile === b.translationProfile &&
    a.model === b.model &&
    (a.optionsFingerprint || '') === (b.optionsFingerprint || '')
  );
}

function setSessionCacheEntry(key: string, value: string): boolean {
  if (sessionCacheMap.get(key) === value) {
    return false;
  }
  if (sessionCacheMap.has(key)) {
    sessionCacheMap.delete(key);
  }
  sessionCacheMap.set(key, value);
  while (sessionCacheMap.size > MAX_SESSION_CACHE_ITEMS) {
    const oldestKey = sessionCacheMap.keys().next().value;
    if (oldestKey === undefined) break;
    sessionCacheMap.delete(oldestKey);
  }
  sessionCacheDirty = true;
  return true;
}

async function persistSessionCache(): Promise<void> {
  if (!sessionCacheDirty) return;
  const sessionStorage = getSessionStorageArea();
  if (typeof sessionStorage?.set !== 'function') return;
  sessionCacheDirty = false;
  try {
    await sessionStorage.set({
      [SESSION_PROFILE_STORAGE_KEY]: sessionProfileContext,
      [SESSION_CACHE_STORAGE_KEY]: Object.fromEntries(sessionCacheMap),
    });
  } catch {
    sessionCacheDirty = true;
    // Abaikan kegagalan storage.session agar tidak mengganggu worker.
  }
}

function scheduleSessionCacheSave(): void {
  if (!sessionCacheDirty || typeof getSessionStorageArea()?.set !== 'function') return;
  if (sessionCacheSaveTimer) {
    clearTimeout(sessionCacheSaveTimer);
  }
  sessionCacheSaveTimer = setTimeout(() => {
    sessionCacheSaveTimer = null;
    void persistSessionCache();
  }, SESSION_CACHE_SAVE_DELAY_MS);
}

/**
 * Clears in-memory L1.5 session cache state and removes persisted session storage entries.
 */
export function clearSessionCacheState(markHydrated = true): void {
  sessionCacheEpoch += 1;
  sessionCacheMap.clear();
  sessionProfileContext = null;
  sessionCacheHydrated = markHydrated;
  sessionCacheHydratePromise = null;
  sessionCacheDirty = false;
  if (sessionCacheSaveTimer) {
    clearTimeout(sessionCacheSaveTimer);
    sessionCacheSaveTimer = null;
  }
  const sessionStorage = getSessionStorageArea();
  if (typeof sessionStorage?.remove === 'function') {
    Promise.resolve(
      sessionStorage.remove([SESSION_CACHE_STORAGE_KEY, SESSION_PROFILE_STORAGE_KEY]),
    ).catch(() => {});
  }
}

async function ensureSessionCacheHydrated(): Promise<void> {
  if (sessionCacheHydrated) return;
  if (sessionCacheHydratePromise) {
    await sessionCacheHydratePromise;
    return;
  }

  const startEpoch = sessionCacheEpoch;
  sessionCacheHydratePromise = (async () => {
    const sessionStorage = getSessionStorageArea();
    if (typeof sessionStorage?.get !== 'function') {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydrated = true;
      }
      return;
    }

    try {
      const data = await sessionStorage.get([
        SESSION_CACHE_STORAGE_KEY,
        SESSION_PROFILE_STORAGE_KEY,
      ]);
      if (startEpoch !== sessionCacheEpoch) return;

      const rawContext = data?.[SESSION_PROFILE_STORAGE_KEY] as
        | Partial<SessionCacheContext>
        | null
        | undefined;
      let storedContext: SessionCacheContext | null = null;
      if (
        rawContext &&
        typeof rawContext === 'object' &&
        typeof rawContext.translationProfile === 'string' &&
        typeof rawContext.model === 'string'
      ) {
        storedContext = {
          translationProfile: rawContext.translationProfile,
          model: rawContext.model,
          optionsFingerprint:
            typeof rawContext.optionsFingerprint === 'string'
              ? rawContext.optionsFingerprint
              : '',
        };
      }

      if (sessionProfileContext === null && storedContext !== null) {
        sessionProfileContext = storedContext;
      }

      const canMergeEntries =
        storedContext === null ||
        sessionProfileContext === null ||
        isSameSessionContext(sessionProfileContext, storedContext);

      const rawEntries = data?.[SESSION_CACHE_STORAGE_KEY];
      const wasDirtyBeforeMerge = sessionCacheDirty;
      if (canMergeEntries && rawEntries && typeof rawEntries === 'object') {
        for (const [key, value] of Object.entries(rawEntries as Record<string, unknown>)) {
          if (typeof key === 'string' && typeof value === 'string' && !sessionCacheMap.has(key)) {
            setSessionCacheEntry(key, value);
          }
        }
      }
      sessionCacheDirty = wasDirtyBeforeMerge;
      sessionCacheHydrated = true;
    } catch {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydrated = true;
      }
    } finally {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydratePromise = null;
      }
    }
  })();

  await sessionCacheHydratePromise;
}

/**
 * Stores a translated item in the L1.5 session cache when its context matches.
 */
export function cacheTranslatedItemInSession(
  context: SessionCacheContext,
  originalText: string,
  translatedText: string,
): void {
  const normalizedOriginal = normalizeCacheText(originalText);
  const normalizedTranslation = normalizeCacheText(translatedText);
  if (!normalizedOriginal || !normalizedTranslation) return;
  if (normalizedOriginal === normalizedTranslation) return;
  if (!context.translationProfile || !context.model) return;

  let contextChanged = false;
  if (sessionProfileContext !== null && !isSameSessionContext(sessionProfileContext, context)) {
    sessionCacheMap.clear();
    sessionProfileContext = {
      translationProfile: context.translationProfile,
      model: context.model,
      optionsFingerprint: context.optionsFingerprint || '',
    };
    sessionCacheDirty = true;
    contextChanged = true;
  } else if (sessionProfileContext === null) {
    sessionProfileContext = {
      translationProfile: context.translationProfile,
      model: context.model,
      optionsFingerprint: context.optionsFingerprint || '',
    };
    sessionCacheDirty = true;
    contextChanged = true;
  }

  const cacheKey = JSON.stringify([
    'translate',
    context.translationProfile,
    context.model,
    context.optionsFingerprint || '',
    normalizedOriginal,
  ]);
  const entryChanged = setSessionCacheEntry(cacheKey, translatedText);
  if (entryChanged || contextChanged) {
    scheduleSessionCacheSave();
  }
}

/**
 * Returns the hydrated L1.5 session cache context and entries snapshot.
 */
export async function getSessionCacheSnapshotData(): Promise<SessionCacheSnapshot> {
  await ensureSessionCacheHydrated();
  return {
    context: sessionProfileContext ? { ...sessionProfileContext } : null,
    entries: Object.fromEntries(sessionCacheMap),
  };
}

/**
 * Merges session cache entries from a content script, invalidating if context changed.
 */
export async function putSessionCacheData(
  context: SessionCacheContext | null,
  entries: Record<string, string>,
): Promise<void> {
  await ensureSessionCacheHydrated();

  let changed = false;
  if (context && context.translationProfile && context.model) {
    const normalizedCtx: SessionCacheContext = {
      translationProfile: context.translationProfile,
      model: context.model,
      optionsFingerprint: context.optionsFingerprint || '',
    };
    if (sessionProfileContext !== null && !isSameSessionContext(sessionProfileContext, normalizedCtx)) {
      sessionCacheMap.clear();
      changed = true;
    } else if (sessionProfileContext === null) {
      changed = true;
    }
    sessionProfileContext = normalizedCtx;
  }

  if (entries && typeof entries === 'object') {
    for (const [key, value] of Object.entries(entries)) {
      if (typeof key === 'string' && typeof value === 'string' && value.length > 0) {
        if (setSessionCacheEntry(key, value)) {
          changed = true;
        }
      }
    }
  }
  if (changed) {
    sessionCacheDirty = true;
    scheduleSessionCacheSave();
  }
}
