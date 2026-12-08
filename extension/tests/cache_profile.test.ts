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
});
