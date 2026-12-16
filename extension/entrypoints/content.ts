import { defineContentScript } from 'wxt/utils/define-content-script';
import { domScanner } from '~/lib/content/dom_scanner';
import { createObserverAndSpa } from '~/lib/content/observer_and_spa';
import {
  createInitialContentState,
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
      onPrefillCache: (originalText, translatedText) => {
        textReplacer.setCachedTranslation(
          originalText,
          translatedText,
          state.cacheContext,
        );
      },
    });

    const observerAndSpa = createObserverAndSpa({
      state,
      textReplacer,
      viewportTranslator,
      isInvalidated: () => ctx.isInvalid,
      isCurrentPageBlocked: () => isPageBlocked(state.disabledHosts ?? []),
      sendBadgeUpdate: (explicitState) => sendBadgeUpdate(state, explicitState),
    });

    const disposeRuntimeListeners = registerRuntimeListeners({
      state,
      viewportTranslator,
      clearNavigationRetries: observerAndSpa.clearNavigationRetries,
    });

    ctx.onInvalidated(() => {
      observerAndSpa.dispose();
      viewportTranslator.dispose();
      textReplacer.dispose?.();
      disposeRuntimeListeners();
      disposeSubtitleTranslator();
      removeTooltip();
    });

    void Promise.all([
      textReplacer.initializePersistentCache().catch((error) => {
        console.warn('Mars Translator gagal memuat cache:', error);
      }),
      loadRuntimeSettings(state),
      api.getSessionCacheSnapshot?.().catch(() => null) ?? Promise.resolve(null),
    ])
      .then(([, , sessionSnapshot]) => {
        if (ctx.isInvalid) return;
        if (sessionSnapshot && textReplacer.hydrateFromSessionSnapshot) {
          const hydratedContext = textReplacer.hydrateFromSessionSnapshot(
            sessionSnapshot,
            state.optionsFingerprint,
          );
          if (
            hydratedContext &&
            (!state.activeModel || hydratedContext.model === state.activeModel)
          ) {
            updateTranslationProfile(
              hydratedContext.translationProfile ?? '',
              hydratedContext.model ?? '',
            );
          }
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
