import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeBrowser } from 'wxt/testing/fake-browser';
import { createTextReplacer, type CacheContext } from '~/lib/content/text_replacer';
import { CACHE_STORAGE_KEY, LEGACY_CACHE_STORAGE_KEY } from '~/utils/constants';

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
});
