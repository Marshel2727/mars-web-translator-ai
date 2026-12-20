import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import {
  applyRuntimeSettings,
  createInitialContentState,
  createLazyCacheHydrator,
  isPageBlocked,
  registerRuntimeListeners,
} from '~/lib/content/runtime_controller';
import { createTextReplacer, type CacheContext } from '~/lib/content/text_replacer';
import type { ViewportTranslator } from '~/lib/content/viewport_translator';
import {
  CACHE_STORAGE_KEY,
  LEGACY_CACHE_STORAGE_KEY,
  SETTINGS_STORAGE_KEY,
} from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';

function makeReplacer(
  context: CacheContext | null,
  translationCache: Map<string, string> = new Map(),
) {
  return createTextReplacer({
    originalTextMap: new Map(),
    translationCache,
    isTranslatableNode: () => true,
    getApplyingState: () => false,
    setApplyingState: () => {},
    getCacheContext: () => context,
  });
}

describe('cache profile and persistent cache', () => {
  beforeEach(() => {
    fakeBrowser.reset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('preserves case and whitespace but normalizes line endings', () => {
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const replacer = makeReplacer(context);
    replacer.setCachedTranslation('US', 'Amerika Serikat');
    replacer.setCachedTranslation('Line 1\r\nLine 2', 'Baris');

    expect(replacer.getCachedTranslation('US')).toBe('Amerika Serikat');
    expect(replacer.getCachedTranslation('us')).toBeUndefined();
    expect(replacer.getCachedTranslation('U  S')).toBeUndefined();
    expect(replacer.getCachedTranslation('Line 1\nLine 2')).toBe('Baris');
  });

  it('trims leading/trailing whitespace in cache keys while preserving node whitespace', () => {
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const replacer = makeReplacer(context);
    replacer.setCachedTranslation('Hello', 'Halo');

    expect(replacer.getCachedTranslation('  Hello  ')).toBe('Halo');
    expect(replacer.getCachedTranslation('\n\tHello\t\n')).toBe('Halo');

    const node = { nodeType: 3, nodeValue: '  Hello\n' } as unknown as Text;
    const applied = replacer.applyCachedTranslations([node]);
    expect(applied).toBe(1);
    expect(node.nodeValue).toBe('  Halo\n');
  });

  it('requires verified profile and separates model/options/profile', () => {
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const replacer = makeReplacer(context);
    replacer.setCachedTranslation('Hello', 'Halo');

    expect(
      replacer.getCachedTranslation('Hello', { ...context, translationProfile: 'p2' }),
    ).toBeUndefined();
    expect(
      replacer.getCachedTranslation('Hello', { ...context, model: 'm2' }),
    ).toBeUndefined();
    expect(
      replacer.getCachedTranslation('Hello', { ...context, optionsFingerprint: 'o2' }),
    ).toBeUndefined();
    expect(replacer.getCachedTranslation('Hello', { model: 'm1' })).toBeUndefined();
  });

  it('deletes V1 and loads V2 during initialization', async () => {
    await fakeBrowser.storage.local.set({
      [LEGACY_CACHE_STORAGE_KEY]: { stale: 'old' },
      [CACHE_STORAGE_KEY]: { key: 'value' },
    });
    const removeSpy = vi.spyOn(fakeBrowser.storage.local, 'remove');

    const map = new Map<string, string>();
    const replacer = makeReplacer(null, map);
    await replacer.initializePersistentCache();

    expect(removeSpy).toHaveBeenCalledWith(LEGACY_CACHE_STORAGE_KEY);
    expect(map.get('key')).toBe('value');
    const storedAfter = await fakeBrowser.storage.local.get(LEGACY_CACHE_STORAGE_KEY);
    expect(storedAfter[LEGACY_CACHE_STORAGE_KEY]).toBeUndefined();

    // Subsequent page load without V1 key must not trigger a redundant remove() write
    removeSpy.mockClear();
    const map2 = new Map<string, string>();
    const replacer2 = makeReplacer(null, map2);
    await replacer2.initializePersistentCache();
    expect(removeSpy).not.toHaveBeenCalled();
    expect(map2.get('key')).toBe('value');
  });

  it('skips redundant persistent save and session sync when setting identical cached translation', () => {
    vi.useFakeTimers();
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const setSpy = vi.spyOn(fakeBrowser.storage.local, 'set');
    const syncCalls: number[] = [];

    const replacer = createTextReplacer({
      originalTextMap: new Map(),
      translationCache: new Map(),
      isTranslatableNode: () => true,
      getApplyingState: () => false,
      setApplyingState: () => {},
      getCacheContext: () => context,
      onCacheUpdated: (_ctx, entries) => {
        syncCalls.push(Object.keys(entries).length);
      },
    });

    replacer.setCachedTranslation('Hello world', 'Halo dunia');
    vi.advanceTimersByTime(3000);
    expect(setSpy).toHaveBeenCalledTimes(1);
    expect(syncCalls).toEqual([1]);

    // Writing the exact same translation again must be a no-op
    replacer.setCachedTranslation('Hello world', 'Halo dunia');
    vi.advanceTimersByTime(3000);
    expect(setSpy).toHaveBeenCalledTimes(1);
    expect(syncCalls).toEqual([1]);
    replacer.dispose?.();
  });

  it('applyCachedTranslations sets applying state before mutating nodeValue and releases asynchronously', () => {
    vi.useFakeTimers();
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    let isApplying = false;
    const applyingStatesSeen: boolean[] = [];
    let applyingDuringWrite: boolean | undefined;

    const replacer = createTextReplacer({
      originalTextMap: new Map(),
      translationCache: new Map(),
      isTranslatableNode: () => true,
      getApplyingState: () => isApplying,
      setApplyingState: (val) => {
        isApplying = val;
        applyingStatesSeen.push(val);
      },
      getCacheContext: () => context,
    });
    replacer.setCachedTranslation('Hello world', 'Halo dunia');

    let currentValue = '  Hello world  ';
    const node = {
      nodeType: 3,
      get nodeValue() {
        return currentValue;
      },
      set nodeValue(next: string) {
        applyingDuringWrite = isApplying;
        currentValue = next;
      },
    } as unknown as Text;

    const applied = replacer.applyCachedTranslations([node]);
    expect(applied).toBe(1);
    expect(applyingDuringWrite).toBe(true);
    expect(isApplying).toBe(true);
    expect(applyingStatesSeen).toEqual([true]);

    vi.runAllTimers();
    expect(isApplying).toBe(false);
    expect(applyingStatesSeen).toEqual([true, false]);
  });

  it('getAppliedTranslation tracks exact applied nodeValue with preserved whitespace', () => {
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const replacer = makeReplacer(context);
    replacer.setCachedTranslation('Hello', 'Halo');

    const cachedNode = { nodeType: 3, nodeValue: '\n  Hello\t' } as unknown as Text;
    expect(replacer.applyCachedTranslations([cachedNode])).toBe(1);
    expect(replacer.getAppliedTranslation(cachedNode)).toBe('\n  Halo\t');

    const directNode = { nodeType: 3, nodeValue: '  Save changes  ' } as unknown as Text;
    expect(
      replacer.applyTranslation(directNode, '  Save changes  ', 'Simpan perubahan', {
        saveToCache: false,
      }),
    ).toBe(true);
    expect(replacer.getAppliedTranslation(directNode)).toBe('  Simpan perubahan  ');

    expect(replacer.recordExternalRevert(directNode)).toBe(false);
    expect(replacer.getAppliedTranslation(directNode)).toBeUndefined();
  });

  it('hydrates L1 cache from SessionCacheSnapshot on cold start and rejects mismatched optionsFingerprint', () => {
    const map = new Map<string, string>();
    const replacer = makeReplacer(null, map);

    const cacheKey = JSON.stringify([
      'translate',
      'p-session',
      'qwen3:8b',
      '{"numCtx":4096}',
      'Submit form',
    ]);

    const snapshot = {
      context: {
        translationProfile: 'p-session',
        model: 'qwen3:8b',
        optionsFingerprint: '{"numCtx":4096}',
      },
      entries: {
        [cacheKey]: 'Kirim formulir',
      },
    };

    // Mismatched optionsFingerprint must not hydrate
    expect(
      replacer.hydrateFromSessionSnapshot?.(snapshot, '{"numCtx":2048}'),
    ).toBeNull();
    expect(map.size).toBe(0);

    // Matching optionsFingerprint hydrates L1 cache and returns CacheContext
    const hydratedContext = replacer.hydrateFromSessionSnapshot?.(
      snapshot,
      '{"numCtx":4096}',
    );
    expect(hydratedContext).toEqual(snapshot.context);
    expect(
      replacer.getCachedTranslation('Submit form', hydratedContext),
    ).toBe('Kirim formulir');

    // Immediately applies at 0ms on DOM nodes without backend call
    const node = { nodeType: 3, nodeValue: '  Submit form  ' } as unknown as Text;
    expect(replacer.applyCachedTranslations([node], hydratedContext)).toBe(1);
    expect(node.nodeValue).toBe('  Kirim formulir  ');
  });

  it('debounces onCacheUpdated and re-applies cached translations at 0ms after React external revert', () => {
    vi.useFakeTimers();
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const originalTextMap = new Map<Text, string>();
    const syncedBatches: Array<{
      context: CacheContext | null;
      entries: Record<string, string>;
    }> = [];

    const replacer = createTextReplacer({
      originalTextMap,
      translationCache: new Map(),
      isTranslatableNode: (node) => !originalTextMap.has(node),
      getApplyingState: () => false,
      setApplyingState: () => {},
      getCacheContext: () => context,
      onCacheUpdated: (ctx, entries) => {
        syncedBatches.push({ context: ctx, entries });
      },
    });

    replacer.setCachedTranslation('Save changes', 'Simpan perubahan');
    replacer.setCachedTranslation('Cancel order', 'Batalkan pesanan');
    expect(syncedBatches).toHaveLength(0);

    vi.advanceTimersByTime(260);
    expect(syncedBatches).toHaveLength(1);
    expect(syncedBatches[0]?.context).toEqual(context);
    expect(Object.values(syncedBatches[0]?.entries ?? {})).toEqual([
      'Simpan perubahan',
      'Batalkan pesanan',
    ]);

    // Simulate initial translation then React re-render reverting nodeValue
    const parentEl = { nodeType: 1, parentElement: null } as unknown as Element;
    const node = {
      nodeType: 3,
      nodeValue: 'Save changes',
      parentElement: parentEl,
    } as unknown as Text;

    expect(replacer.applyCachedTranslations([node], context)).toBe(1);
    expect(node.nodeValue).toBe('Simpan perubahan');

    // React reverts DOM text back to original
    node.nodeValue = 'Save changes';
    originalTextMap.delete(node);
    expect(replacer.recordExternalRevert(node)).toBe(false);

    // 0ms immediate re-apply from L1 cache
    expect(replacer.applyCachedTranslations([node], context)).toBe(1);
    expect(node.nodeValue).toBe('Simpan perubahan');
  });

  it('releaseInMemoryCache flushes dirty entries and clears tab RAM without wiping chrome.storage.local', async () => {
    vi.useFakeTimers();
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const existingDiskKey = JSON.stringify(['translate', 'p1', 'm1', 'o1', 'Disk entry']);
    await fakeBrowser.storage.local.set({
      [CACHE_STORAGE_KEY]: { [existingDiskKey]: 'Entri disk' },
    });

    const map = new Map<string, string>();
    const syncedEntries: Array<Record<string, string>> = [];
    const replacer = createTextReplacer({
      originalTextMap: new Map(),
      translationCache: map,
      isTranslatableNode: () => true,
      getApplyingState: () => false,
      setApplyingState: () => {},
      getCacheContext: () => context,
      onCacheUpdated: (_ctx, entries) => {
        syncedEntries.push(entries);
      },
    });

    await replacer.initializePersistentCache();
    expect(map.size).toBe(1);

    // Release clean cache -> frees RAM with ZERO storage writes, disk intact
    const setSpy = vi.spyOn(fakeBrowser.storage.local, 'set');
    replacer.releaseInMemoryCache();
    expect(map.size).toBe(0);
    expect(setSpy).not.toHaveBeenCalled();
    const diskAfterCleanRelease = await fakeBrowser.storage.local.get(CACHE_STORAGE_KEY);
    expect(diskAfterCleanRelease[CACHE_STORAGE_KEY]).toEqual({
      [existingDiskKey]: 'Entri disk',
    });

    // Re-hydrate, write a new dirty entry, then release before debounce fires -> flushes dirty + session sync, then frees RAM
    await replacer.initializePersistentCache();
    expect(map.size).toBe(1);
    replacer.setCachedTranslation('Fresh line', 'Baris baru');
    expect(map.size).toBe(2);

    replacer.releaseInMemoryCache();
    expect(map.size).toBe(0);
    expect(syncedEntries).toHaveLength(1);
    expect(setSpy).toHaveBeenCalledTimes(1);

    const diskAfterDirtyRelease = await fakeBrowser.storage.local.get(CACHE_STORAGE_KEY);
    expect(Object.keys(diskAfterDirtyRelease[CACHE_STORAGE_KEY] as Record<string, string>)).toHaveLength(2);
    replacer.dispose?.();
  });

  it('lazily skips hydration on blocked/auto-off tabs, hydrates on demand on manual translate/unpause, and releases RAM on pause/auto-off', async () => {
    const cacheKey = JSON.stringify([
      'translate',
      'p-lazy',
      'mars-translator-gemma4',
      '{}',
      'Hello lazy cache',
    ]);
    await fakeBrowser.storage.local.set({
      [CACHE_STORAGE_KEY]: { [cacheKey]: 'Halo cache malas' },
    });

    const prevLocation = Object.getOwnPropertyDescriptor(globalThis, 'location');
    Object.defineProperty(globalThis, 'location', {
      value: { hostname: 'example.com', pathname: '/article' },
      writable: true,
      configurable: true,
    });

    const runtimeListeners: Array<
      (msg: unknown, sender: unknown, sendResponse: (res: unknown) => void) => unknown
    > = [];
    const storageListeners: Array<
      (changes: Record<string, { oldValue?: unknown; newValue?: unknown }>, area: string) => void
    > = [];

    vi.spyOn(fakeBrowser.runtime.onMessage, 'addListener').mockImplementation((fn) => {
      runtimeListeners.push(fn as (typeof runtimeListeners)[number]);
    });
    vi.spyOn(fakeBrowser.runtime.onMessage, 'removeListener').mockImplementation(() => {});
    vi.spyOn(fakeBrowser.storage.onChanged, 'addListener').mockImplementation((fn) => {
      storageListeners.push(fn as (typeof storageListeners)[number]);
    });
    vi.spyOn(fakeBrowser.storage.onChanged, 'removeListener').mockImplementation(() => {});
    vi.spyOn(fakeBrowser.runtime, 'sendMessage').mockResolvedValue(undefined as never);

    try {
      const state = createInitialContentState();
      applyRuntimeSettings(state, { autoTranslate: false, disabledHosts: [] });
      expect(state.autoTranslateEnabled).toBe(false);
      expect(isPageBlocked(state.disabledHosts)).toBe(false);

      const textReplacer = createTextReplacer({
        originalTextMap: state.originalTextMap,
        translationCache: state.translationCache,
        isTranslatableNode: () => true,
        getApplyingState: () => false,
        setApplyingState: () => {},
        getCacheContext: () => state.cacheContext,
      });

      const getLocalSpy = vi.spyOn(fakeBrowser.storage.local, 'get');
      const getSessionSnapshot = vi.fn(async () => ({
        context: {
          translationProfile: 'p-lazy',
          model: 'mars-translator-gemma4',
          optionsFingerprint: '{}',
        },
        entries: { [cacheKey]: 'Halo cache malas' },
      }));

      const hydrator = createLazyCacheHydrator({
        state,
        textReplacer,
        getSessionCacheSnapshot: getSessionSnapshot,
        updateTranslationProfile: (profile, model) => {
          state.translationProfile = profile;
          state.activeModel = model;
          state.cacheContext = {
            translationProfile: profile,
            model,
            optionsFingerprint: state.optionsFingerprint,
          };
        },
      });

      // Startup with autoTranslate=false does NOT hydrate cache into tab RAM
      expect(hydrator.isHydrated()).toBe(false);
      expect(state.translationCache.size).toBe(0);
      expect(getLocalSpy).not.toHaveBeenCalled();
      expect(getSessionSnapshot).not.toHaveBeenCalled();

      let cacheSizeDuringTranslate = -1;
      const viewportTranslator: ViewportTranslator = {
        clearTimers: vi.fn(),
        dispose: vi.fn(),
        handleModelChange: vi.fn(),
        handlePageChange: vi.fn(),
        restoreOriginalText: vi.fn(() => {
          state.autoTranslateEnabled = false;
        }),
        scheduleBackgroundTranslate: vi.fn(),
        scheduleViewportTranslate: vi.fn(),
        translateNodeBatch: vi.fn(),
        translateViewportNow: vi.fn(async () => {
          cacheSizeDuringTranslate = state.translationCache.size;
          return { ok: true, message: 'ok', translated: 1 };
        }),
      };

      const cleanup = registerRuntimeListeners({
        state,
        viewportTranslator,
        clearNavigationRetries: vi.fn(),
        ensureCacheHydrated: hydrator.ensureCacheHydrated,
        releaseCache: hydrator.releaseCache,
      });

      try {
        // 1. User clicks "Terjemahkan Halaman" -> hydrates cache on-demand BEFORE translating!
        const manualResp = await new Promise<unknown>((resolve) => {
          runtimeListeners[0]?.(
            { type: MESSAGE_TYPES.TRANSLATE_VISIBLE_TEXT },
            {},
            resolve,
          );
        });
        expect(manualResp).toEqual({ ok: true, message: 'ok', translated: 1 });
        expect(hydrator.isHydrated()).toBe(true);
        expect(cacheSizeDuringTranslate).toBe(1);
        expect(state.translationCache.size).toBe(1);
        expect(getLocalSpy).toHaveBeenCalledTimes(1);
        expect(getSessionSnapshot).toHaveBeenCalledTimes(1);

        // Idempotent second call does NOT re-read storage or session cache
        await hydrator.ensureCacheHydrated();
        expect(getLocalSpy).toHaveBeenCalledTimes(1);
        expect(getSessionSnapshot).toHaveBeenCalledTimes(1);

        // 2. Site is paused via disabledHosts -> releases tab RAM without wiping disk storage
        storageListeners[0]?.(
          {
            [SETTINGS_STORAGE_KEY]: {
              newValue: { autoTranslate: true, disabledHosts: ['example.com'] },
            },
          },
          'sync',
        );
        expect(hydrator.isHydrated()).toBe(false);
        expect(state.translationCache.size).toBe(0);
        const stored = await fakeBrowser.storage.local.get(CACHE_STORAGE_KEY);
        expect(stored[CACHE_STORAGE_KEY]).toEqual({ [cacheKey]: 'Halo cache malas' });

        // 3. Site is unpaused with autoTranslate=true -> re-hydrates on demand before scheduling
        storageListeners[0]?.(
          {
            [SETTINGS_STORAGE_KEY]: {
              newValue: { autoTranslate: true, disabledHosts: [] },
            },
          },
          'sync',
        );
        await vi.waitFor(() => expect(hydrator.isHydrated()).toBe(true));
        expect(state.translationCache.size).toBe(1);
        expect(viewportTranslator.scheduleViewportTranslate).toHaveBeenCalledWith(0);

        // 4. Auto-translate turned OFF -> releases tab RAM immediately
        storageListeners[0]?.(
          {
            [SETTINGS_STORAGE_KEY]: {
              newValue: { autoTranslate: false, disabledHosts: [] },
            },
          },
          'sync',
        );
        expect(hydrator.isHydrated()).toBe(false);
        expect(state.translationCache.size).toBe(0);
      } finally {
        cleanup();
      }
    } finally {
      if (prevLocation) {
        Object.defineProperty(globalThis, 'location', prevLocation);
      } else {
        delete (globalThis as Record<string, unknown>).location;
      }
    }
  });

  it('initializePersistentCache does not overwrite fresher in-memory entries written before hydration completes', async () => {
    const context: CacheContext = {
      translationProfile: 'p1',
      model: 'm1',
      optionsFingerprint: 'o1',
    };
    const key = JSON.stringify(['translate', 'p1', 'm1', 'o1', 'Shared phrase']);
    const oldKey = JSON.stringify(['translate', 'p1', 'm1', 'o1', 'Disk only phrase']);
    await fakeBrowser.storage.local.set({
      [CACHE_STORAGE_KEY]: {
        [key]: 'Versi lama dari disk',
        [oldKey]: 'Hanya di disk',
      },
    });

    const map = new Map<string, string>();
    const replacer = makeReplacer(context, map);
    replacer.setCachedTranslation('Shared phrase', 'Versi segar di memori');

    await replacer.initializePersistentCache();
    expect(replacer.getCachedTranslation('Shared phrase')).toBe('Versi segar di memori');
    expect(replacer.getCachedTranslation('Disk only phrase')).toBe('Hanya di disk');
    replacer.dispose?.();
  });
});
