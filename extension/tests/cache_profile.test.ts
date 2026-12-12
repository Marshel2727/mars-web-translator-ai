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
});
