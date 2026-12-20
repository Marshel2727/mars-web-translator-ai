import { defineContentScript } from 'wxt/utils/define-content-script';
import { domScanner } from '~/lib/content/dom_scanner';
import { createObserverAndSpa } from '~/lib/content/observer_and_spa';
import {
  createInitialContentState,
  createLazyCacheHydrator,
  isPageBlocked,
  loadRuntimeSettings,
  registerRuntimeListeners,
  sendBadgeUpdate,
} from '~/lib/content/runtime_controller';
import { initSubtitleTranslator } from '~/lib/content/subtitle_translator';
import { createTextReplacer } from '~/lib/content/text_replacer';
import { removeTooltip } from '~/lib/content/tooltip';
import { createViewportTranslator } from '~/lib/content/viewport_translator';
import { api } from '~/utils/api';
import type { SessionCacheContext } from '~/utils/types';

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_start',
  main(ctx) {
    console.log('Mars Translator content script aktif');

    const state = createInitialContentState();

    function updateTranslationProfile(profile: string, model: string): void {
      if (!profile || !model) return;
      state.translationProfile = profile;
      state.activeModel = model;
      state.cacheContext = {
        translationProfile: profile,
        model,
        optionsFingerprint: state.optionsFingerprint,
      };
    }

    let applyingRefCount = 0;
    const textReplacer = createTextReplacer({
      originalTextMap: state.originalTextMap,
      translationCache: state.translationCache,
      isTranslatableNode: (node, options = {}) =>
        domScanner.isTranslatableNode(
          node,
          {
            ...options,
            isElementFrozen:
              options.isElementFrozen ?? ((el) => textReplacer.isElementFrozen(el)),
          },
          state.originalTextMap,
        ),
      getApplyingState: () => state.isApplyingTranslations,
      setApplyingState: (value) => {
        if (value) {
          applyingRefCount += 1;
          state.isApplyingTranslations = true;
        } else {
          applyingRefCount = Math.max(0, applyingRefCount - 1);
          state.isApplyingTranslations = applyingRefCount > 0;
        }
      },
      getCacheContext: () => state.cacheContext,
      onCacheUpdated: (context, entries) => {
        if (
          !context?.translationProfile ||
          !context?.model ||
          Object.keys(entries).length === 0
        ) {
          return;
        }
        const sessionContext: SessionCacheContext = {
          translationProfile: context.translationProfile,
          model: context.model,
          optionsFingerprint: context.optionsFingerprint ?? state.optionsFingerprint,
        };
        api.putSessionCacheEntries?.(sessionContext, entries).catch(() => {});
      },
    });

    const cacheHydrator = createLazyCacheHydrator({
      state,
      textReplacer,
      getSessionCacheSnapshot: () =>
        api.getSessionCacheSnapshot?.() ?? Promise.resolve(null),
      updateTranslationProfile,
      isInvalidated: () => ctx.isInvalid,
    });

    const viewportTranslator = createViewportTranslator({
      state,
      domScanner,
      textReplacer,
      api,
      onTranslationProfile: updateTranslationProfile,
    });

    const disposeSubtitleTranslator = initSubtitleTranslator({
      apiClient: api,
      onTranslationProfile: updateTranslationProfile,
      isAutoTranslateAllowed: () =>
        !isPageBlocked(state.disabledHosts ?? []) && state.autoTranslateEnabled,
      onPrefillCache: (originalText, translatedText) => {
        textReplacer.setCachedTranslation(
          originalText,
          translatedText,
          state.cacheContext,
        );
      },
      lookupLocalCache: (text) =>
        textReplacer.getCachedTranslation(text, state.cacheContext) ?? null,
      ensureCacheHydrated: cacheHydrator.ensureCacheHydrated,
    });

    const observerAndSpa = createObserverAndSpa({
      state,
      textReplacer,
      viewportTranslator,
      isInvalidated: () => ctx.isInvalid,
      isCurrentPageBlocked: () => isPageBlocked(state.disabledHosts ?? []),
      sendBadgeUpdate: (explicitState) => sendBadgeUpdate(state, explicitState),
      ensureCacheHydrated: cacheHydrator.ensureCacheHydrated,
      releaseCache: cacheHydrator.releaseCache,
    });

    const disposeRuntimeListeners = registerRuntimeListeners({
      state,
      viewportTranslator,
      clearNavigationRetries: observerAndSpa.clearNavigationRetries,
      ensureCacheHydrated: cacheHydrator.ensureCacheHydrated,
      releaseCache: cacheHydrator.releaseCache,
    });

    ctx.onInvalidated(() => {
      observerAndSpa.dispose();
      viewportTranslator.dispose();
      textReplacer.dispose?.();
      disposeRuntimeListeners();
      disposeSubtitleTranslator();
      removeTooltip();
    });

    void loadRuntimeSettings(state)
      .then(async () => {
        if (ctx.isInvalid) return;
        if (!isPageBlocked(state.disabledHosts ?? []) && state.autoTranslateEnabled) {
          await cacheHydrator.ensureCacheHydrated();
        }
      })
      .finally(() => {
        if (ctx.isInvalid) return;
        if (isPageBlocked(state.disabledHosts ?? [])) {
          console.log('Mars Translator melewati halaman:', location.hostname);
        }

        observerAndSpa.setupAutoTranslate();
        sendBadgeUpdate(state);
      });
  },
});
