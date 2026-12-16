import type { BadgeState } from '~/utils/types';
import type { TextReplacer } from './text_replacer';
import { isMarsUiNode } from './tooltip';
import type { ContentTranslationState, ViewportTranslator } from './viewport_translator';

export interface CreateObserverAndSpaDeps {
  state: ContentTranslationState;
  textReplacer: TextReplacer;
  viewportTranslator: ViewportTranslator;
  isInvalidated: () => boolean;
  isCurrentPageBlocked: () => boolean;
  sendBadgeUpdate: (explicitState?: BadgeState | null) => void;
}

export interface ObserverAndSpaController {
  clearNavigationRetries: () => void;
  scheduleNavigationRetries: () => void;
  setupAutoTranslate: () => void;
  dispose: () => void;
}

/**
 * Coordinates the body MutationObserver, anti-flicker revert detection,
 * SPA history/route hooks, and navigation retry scheduling.
 */
export function createObserverAndSpa({
  state,
  textReplacer,
  viewportTranslator,
  isInvalidated,
  isCurrentPageBlocked,
  sendBadgeUpdate,
}: CreateObserverAndSpaDeps): ObserverAndSpaController {
  let lastKnownHref = location.href;
  let lastKnownPathname = location.pathname;
  let bodyObserver: MutationObserver | null = null;
  let teardownSpaHooks: (() => void) | null = null;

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
          isInvalidated() ||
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

  function setupAutoTranslate(): void {
    if (isInvalidated()) return;
    if (bodyObserver || teardownSpaHooks) return;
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

    teardownSpaHooks = () => {
      window.removeEventListener('popstate', onPopState);
      window.removeEventListener('hashchange', handleNavigationChange);
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('load', onLoad);
      history.pushState = originalPushState;
      history.replaceState = originalReplaceState;
    };

    if (!isCurrentPageBlocked() && state.autoTranslateEnabled) {
      viewportTranslator.scheduleViewportTranslate(0);
      viewportTranslator.scheduleBackgroundTranslate();
      scheduleNavigationRetries();
    }
  }

  function dispose(): void {
    clearNavigationRetries();
    window.removeEventListener('DOMContentLoaded', setupAutoTranslate);
    teardownSpaHooks?.();
    teardownSpaHooks = null;
    bodyObserver?.disconnect();
    bodyObserver = null;
  }

  return {
    clearNavigationRetries,
    scheduleNavigationRetries,
    setupAutoTranslate,
    dispose,
  };
}
