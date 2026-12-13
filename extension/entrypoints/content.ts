import type { WxtBrowser } from 'wxt/browser';
import { browser as wxtBrowser } from 'wxt/browser';
import { defineContentScript } from 'wxt/utils/define-content-script';
import { domScanner } from '~/lib/content/dom_scanner';
import { clearSubtitleCache, initSubtitleTranslator } from '~/lib/content/subtitle_translator';
import { createTextReplacer } from '~/lib/content/text_replacer';
import {
  isAiChatBlocked,
  isHostMatched,
  isMarsUiNode,
  removeTooltip,
  showTranslationTooltip,
} from '~/lib/content/tooltip';
import {
  createViewportTranslator,
  type ContentTranslationState,
} from '~/lib/content/viewport_translator';
import { api } from '~/utils/api';
import {
  API_BASE_URL,
  MAX_BATCH_SIZE,
  SETTINGS_STORAGE_KEY,
} from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type { BadgeState, MarsSettings, SessionCacheContext } from '~/utils/types';

interface ContentRuntimeMessage {
  type?: string;
  model?: string | null;
  text?: string;
  mode?: string;
}

function getExtensionBrowser(): Partial<WxtBrowser> {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser ?? wxtBrowser;
}

export default defineContentScript({
  matches: ['<all_urls>'],
  runAt: 'document_start',
  main(ctx) {
    console.log('Mars Translator content script aktif');

    const state: ContentTranslationState = {
      originalTextMap: new Map(),
      translationCache: new Map(),
      priorityQueue: [],
      backgroundQueue: [],
      queuedNodeSet: new Set(),
      priorityNodeSet: new Set(),
      backgroundNodeSet: new Set(),
      autoTranslatePreference: true,
      autoTranslateEnabled: false,
      disabledHosts: [],
      maxBatchSize: MAX_BATCH_SIZE,
      activeModel: null,
      translationProfile: null,
      optionsFingerprint: '',
      cacheContext: null,
      apiBaseUrl: API_BASE_URL,
      priorityTimer: null,
      backgroundTimer: null,
      navigationRetryTimers: [],
      isProcessingQueue: false,
      isApplyingTranslations: false,
      activePageToken: 0,
    };

    function isCurrentPageBlocked(): boolean {
      return (
        isAiChatBlocked(location.hostname, location.pathname) ||
        isHostMatched(location.hostname, state.disabledHosts ?? [])
      );
    }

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
    let lastKnownHref = location.href;
    let lastKnownPathname = location.pathname;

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

    function prefillCache(originalText: string, translatedText: string): void {
      textReplacer.setCachedTranslation(
        originalText,
        translatedText,
        state.cacheContext,
      );
    }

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
      onPrefillCache: prefillCache,
    });

    function getBadgeState(): BadgeState {
      if (isCurrentPageBlocked()) return 'paused';
      if (state.autoTranslateEnabled) return 'active';
      return 'idle';
    }

    function sendBadgeUpdate(explicitState: BadgeState | null = null): void {
      const badgeState = explicitState || getBadgeState();
      try {
        const maybePromise = getExtensionBrowser().runtime?.sendMessage({
          type: MESSAGE_TYPES.UPDATE_BADGE,
          state: badgeState,
        }) as Promise<unknown> | undefined;
        if (maybePromise && typeof maybePromise.catch === 'function') {
          maybePromise.catch(() => {});
        }
      } catch {
        // Abaikan jika context ekstensi tidak aktif.
      }
    }

    function clearNavigationRetries(): void {
      for (const timerId of state.navigationRetryTimers ?? []) {
        clearTimeout(timerId);
      }
      state.navigationRetryTimers = [];
    }

    function scheduleNavigationRetries(): void {
      clearNavigationRetries();
      const pageToken = state.activePageToken;
      for (const delay of [0, 250, 800, 1500, 3000]) {
        const timerId = setTimeout(() => {
          if (
            ctx.isInvalid ||
            pageToken !== state.activePageToken ||
            isCurrentPageBlocked() ||
            !state.autoTranslatePreference ||
            !state.autoTranslateEnabled
          ) {
            return;
          }
          viewportTranslator.scheduleViewportTranslate(0);
          viewportTranslator.scheduleBackgroundTranslate(250);
        }, delay);
        state.navigationRetryTimers?.push(timerId);
      }
    }

    function handleNavigationChange(): void {
      lastKnownHref = location.href;
      lastKnownPathname = location.pathname;
      clearNavigationRetries();
      textReplacer.resetFlickerTracking();
      if (isCurrentPageBlocked()) {
        state.autoTranslateEnabled = false;
        viewportTranslator.clearTimers();
        sendBadgeUpdate('paused');
        return;
      }

      viewportTranslator.handlePageChange();
      sendBadgeUpdate();
      if (state.autoTranslateEnabled) {
        scheduleNavigationRetries();
      }
    }

    function applyRuntimeSettings(settings: Partial<MarsSettings>): void {
      const requestedBatchSize = Number.parseInt(
        String(settings.maxBatchSize ?? ''),
        10,
      );
      state.maxBatchSize = Number.isFinite(requestedBatchSize)
        ? Math.max(1, Math.min(requestedBatchSize, MAX_BATCH_SIZE))
        : MAX_BATCH_SIZE;
      state.disabledHosts = Array.isArray(settings.disabledHosts)
        ? settings.disabledHosts
            .map((host) => String(host || '').trim().toLowerCase())
            .filter(Boolean)
        : [];
      state.autoTranslatePreference = settings.autoTranslate !== false;
      state.autoTranslateEnabled =
        state.autoTranslatePreference && !isCurrentPageBlocked();
      state.activeModel = settings.selectedModel || state.activeModel;
      state.apiBaseUrl = settings.apiBaseUrl || API_BASE_URL;

      const profileOptions: Record<string, unknown> = {};
      if (settings.numCtx != null) profileOptions.numCtx = settings.numCtx;
      if (settings.numPredict != null) profileOptions.numPredict = settings.numPredict;
      if (settings.temperature != null) profileOptions.temperature = settings.temperature;
      if (settings.topP != null) profileOptions.topP = settings.topP;
      state.optionsFingerprint = JSON.stringify(profileOptions);
    }

    async function loadRuntimeSettings(): Promise<void> {
      try {
        const syncStorage = getExtensionBrowser().storage?.sync;
        const data = (await syncStorage?.get(SETTINGS_STORAGE_KEY)) as
          | Record<string, unknown>
          | undefined;
        applyRuntimeSettings(
          (data?.[SETTINGS_STORAGE_KEY] as Partial<MarsSettings> | undefined) || {},
        );
      } catch (error) {
        console.warn('Mars Translator gagal memuat pengaturan:', error);
        applyRuntimeSettings({});
      }
    }

    let bodyObserver: MutationObserver | null = null;

    function setupAutoTranslate(): void {
      if (ctx.isInvalid) return;
      if (!document.body) {
        window.addEventListener('DOMContentLoaded', setupAutoTranslate, { once: true });
        return;
      }

      bodyObserver = new MutationObserver((mutations) => {
        if (isCurrentPageBlocked() || !state.autoTranslateEnabled) return;
        if (state.isApplyingTranslations) return;

        let hasRelevantMutation = false;
        const immediateNodes: Text[] = [];
        for (const mutation of mutations) {
          if (isMarsUiNode(mutation.target)) continue;

          if (mutation.type === 'characterData') {
            const textNode = mutation.target as Text;
            const appliedTranslation = textReplacer.getAppliedTranslation(textNode);
            if (
              appliedTranslation !== undefined &&
              textNode.nodeValue === appliedTranslation
            ) {
              continue;
            }

            if (state.originalTextMap.has(textNode)) {
              state.originalTextMap.delete(textNode);
              const frozen = textReplacer.recordExternalRevert(textNode);
              if (!frozen) {
                hasRelevantMutation = true;
                immediateNodes.push(textNode);
              }
            } else if (!textReplacer.isElementFrozen(textNode.parentElement)) {
              hasRelevantMutation = true;
              immediateNodes.push(textNode);
            }
          } else if (mutation.type === 'childList' && mutation.addedNodes?.length) {
            const targetElement =
              mutation.target.nodeType === 1
                ? (mutation.target as Element)
                : mutation.target.parentElement;
            if (textReplacer.isElementFrozen(targetElement)) continue;

            for (const added of mutation.addedNodes) {
              if (isMarsUiNode(added)) continue;
              const addedElement =
                added.nodeType === 1
                  ? (added as Element)
                  : added.parentElement ?? targetElement;
              if (textReplacer.isElementFrozen(addedElement)) continue;
              hasRelevantMutation = true;

              if (state.cacheContext?.translationProfile) {
                if (added.nodeType === 3) {
                  immediateNodes.push(added as Text);
                } else if (added.nodeType === 1) {
                  const walker = document.createTreeWalker(added, NodeFilter.SHOW_TEXT);
                  let currentNode = walker.nextNode();
                  while (currentNode) {
                    if (
                      !isMarsUiNode(currentNode) &&
                      !textReplacer.isElementFrozen(currentNode.parentElement)
                    ) {
                      immediateNodes.push(currentNode as Text);
                    }
                    currentNode = walker.nextNode();
                  }
                }
              }
            }
          }
        }

        if (!hasRelevantMutation) return;

        if (immediateNodes.length > 0 && state.cacheContext?.translationProfile) {
          textReplacer.applyCachedTranslations(immediateNodes, state.cacheContext);
        }

        viewportTranslator.scheduleViewportTranslate();
        viewportTranslator.scheduleBackgroundTranslate();
      });

      bodyObserver.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
      });

      const originalPushState = history.pushState;
      const originalReplaceState = history.replaceState;

      history.pushState = function (...args: Parameters<History['pushState']>): void {
        originalPushState.apply(this, args);
        if (location.href !== lastKnownHref) {
          lastKnownHref = location.href;
          lastKnownPathname = location.pathname;
          handleNavigationChange();
        }
      };

      history.replaceState = function (
        ...args: Parameters<History['replaceState']>
      ): void {
        originalReplaceState.apply(this, args);
        const pathnameChanged = location.pathname !== lastKnownPathname;
        lastKnownHref = location.href;
        lastKnownPathname = location.pathname;
        if (pathnameChanged) {
          handleNavigationChange();
        }
      };

      const onPopState = (): void => {
        if (location.href !== lastKnownHref) {
          lastKnownHref = location.href;
          lastKnownPathname = location.pathname;
          handleNavigationChange();
        }
      };

      const onScroll = (): void => {
        if (!isCurrentPageBlocked()) {
          viewportTranslator.scheduleViewportTranslate();
        }
      };

      const onLoad = (): void => {
        if (!isCurrentPageBlocked()) {
          viewportTranslator.scheduleViewportTranslate(0);
          viewportTranslator.scheduleBackgroundTranslate();
        }
      };

      window.addEventListener('popstate', onPopState);
      window.addEventListener('hashchange', handleNavigationChange);
      window.addEventListener('scroll', onScroll, { passive: true });
      window.addEventListener('load', onLoad, { once: true });

      ctx.onInvalidated(() => {
        window.removeEventListener('popstate', onPopState);
        window.removeEventListener('hashchange', handleNavigationChange);
        window.removeEventListener('scroll', onScroll);
        window.removeEventListener('load', onLoad);
        history.pushState = originalPushState;
        history.replaceState = originalReplaceState;
      });

      if (!isCurrentPageBlocked() && state.autoTranslateEnabled) {
        viewportTranslator.scheduleViewportTranslate(0);
        viewportTranslator.scheduleBackgroundTranslate();
        scheduleNavigationRetries();
      }
    }

    type RuntimeOnMessageListener = Parameters<
      WxtBrowser['runtime']['onMessage']['addListener']
    >[0];
    const onRuntimeMessage: RuntimeOnMessageListener = (
      rawMessage,
      _sender,
      sendResponse,
    ) => {
      const message = rawMessage as ContentRuntimeMessage | undefined;
      if (message?.type === MESSAGE_TYPES.TRANSLATE_VISIBLE_TEXT) {
        if (isAiChatBlocked(location.hostname, location.pathname)) {
          sendBadgeUpdate('paused');
          sendResponse({
            ok: false,
            message: 'Halaman AI chat dilewati agar tidak diterjemahkan',
          });
          return false;
        }

        state.autoTranslateEnabled = true;
        sendBadgeUpdate('active');
        viewportTranslator
          .translateViewportNow()
          .then((results) => sendResponse(results))
          .catch((error: unknown) =>
            sendResponse({
              ok: false,
              error: error instanceof Error ? error.message : String(error),
            }),
          );
        return true;
      }

      if (message?.type === MESSAGE_TYPES.RESTORE_ORIGINAL_TEXT) {
        clearNavigationRetries();
        viewportTranslator.restoreOriginalText();
        sendBadgeUpdate(isCurrentPageBlocked() ? 'paused' : 'idle');
        sendResponse({ ok: true, message: 'Teks asli telah dipulihkan' });
        return false;
      }

      if (message?.type === MESSAGE_TYPES.MODEL_CHANGED) {
        clearSubtitleCache();
        viewportTranslator.handleModelChange(message.model);
        sendResponse({
          ok: true,
          message: 'Cache halaman disesuaikan dengan model aktif',
        });
        return false;
      }

      if (message?.type === MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP) {
        showTranslationTooltip(String(message.text ?? ''), message.mode);
        sendResponse({ ok: true });
        return false;
      }

      return false;
    };

    const extBrowser = getExtensionBrowser();
    extBrowser.runtime?.onMessage?.addListener(onRuntimeMessage);

    type StorageOnChangedListener = Parameters<
      WxtBrowser['storage']['onChanged']['addListener']
    >[0];
    const onStorageChanged: StorageOnChangedListener = (changes, areaName) => {
      const settingsChange = changes[SETTINGS_STORAGE_KEY];
      if (areaName !== 'sync' || !settingsChange) return;

      const previousModel = state.activeModel;
      const previousOptions = state.optionsFingerprint;
      const previousApiBase = state.apiBaseUrl;
      applyRuntimeSettings(
        (settingsChange.newValue as Partial<MarsSettings> | undefined) || {},
      );

      if (isCurrentPageBlocked()) {
        clearNavigationRetries();
        viewportTranslator.restoreOriginalText();
        sendBadgeUpdate('paused');
        return;
      }

      const profileInputsChanged =
        state.activeModel !== previousModel ||
        state.optionsFingerprint !== previousOptions ||
        state.apiBaseUrl !== previousApiBase;
      if (profileInputsChanged) {
        state.translationProfile = null;
        state.cacheContext = null;
        clearSubtitleCache();
        viewportTranslator.handleModelChange(state.activeModel);
      } else if (state.autoTranslateEnabled) {
        viewportTranslator.scheduleViewportTranslate(0);
        viewportTranslator.scheduleBackgroundTranslate();
      } else {
        clearNavigationRetries();
        viewportTranslator.clearTimers();
      }
      sendBadgeUpdate();
    };

    extBrowser.storage?.onChanged?.addListener(onStorageChanged);

    ctx.onInvalidated(() => {
      clearNavigationRetries();
      viewportTranslator.dispose();
      bodyObserver?.disconnect();
      extBrowser.runtime?.onMessage?.removeListener(onRuntimeMessage);
      extBrowser.storage?.onChanged?.removeListener(onStorageChanged);
      disposeSubtitleTranslator();
      removeTooltip();
    });

    void Promise.all([
      textReplacer.initializePersistentCache().catch((error) => {
        console.warn('Mars Translator gagal memuat cache:', error);
      }),
      loadRuntimeSettings(),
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
        if (isCurrentPageBlocked()) {
          console.log('Mars Translator melewati halaman:', location.hostname);
        }

        setupAutoTranslate();
        sendBadgeUpdate();
      });
  },
});
