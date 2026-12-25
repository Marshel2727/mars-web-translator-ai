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
  ensureCacheHydrated?: () => Promise<void>;
  releaseCache?: () => void;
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
  ensureCacheHydrated,
  releaseCache,
}: CreateObserverAndSpaDeps): ObserverAndSpaController {
  let lastKnownHref = location.href;
  let lastKnownPathname = location.pathname;
  let bodyObserver: MutationObserver | null = null;
  let teardownSpaHooks: (() => void) | null = null;
  let scrollThrottleTimer: ReturnType<typeof setTimeout> | null = null;
  let lastScrollScheduleAt = 0;

  const SCROLL_THROTTLE_MS = 150;
  const SCROLL_VIEWPORT_DELAY_MS = 50;
  const MAX_IMMEDIATE_MUTATION_NODES = 200;
  const SKIP_IMMEDIATE_TAGS = new Set([
    'SCRIPT',
    'STYLE',
    'NOSCRIPT',
    'SVG',
    'CODE',
    'PRE',
    'TEXTAREA',
    'INPUT',
    'SELECT',
    'OPTION',
  ]);

  function clearNavigationRetries(): void {
    for (const timerId of state.navigationRetryTimers ?? []) {
      clearTimeout(timerId);
    }
    state.navigationRetryTimers = [];
  }

  function scheduleNavigationRetries(): void {
    clearNavigationRetries();
    const pageToken = state.activePageToken;
    for (const delay of [0, 600, 2000]) {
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
        if (delay >= 600) {
          viewportTranslator.scheduleBackgroundTranslate();
        }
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
      releaseCache?.();
      sendBadgeUpdate('paused');
      return;
    }

    viewportTranslator.handlePageChange();
    sendBadgeUpdate();
    if (state.autoTranslateEnabled) {
      if (ensureCacheHydrated) {
        void ensureCacheHydrated().then(() => {
          if (isInvalidated() || isCurrentPageBlocked() || !state.autoTranslateEnabled) return;
          scheduleNavigationRetries();
        });
      } else {
        scheduleNavigationRetries();
      }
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

            if (
              state.cacheContext?.translationProfile &&
              state.translationCache.size > 0 &&
              immediateNodes.length < MAX_IMMEDIATE_MUTATION_NODES
            ) {
              if (added.nodeType === 3) {
                immediateNodes.push(added as Text);
              } else if (
                added.nodeType === 1 &&
                !SKIP_IMMEDIATE_TAGS.has((added as Element).tagName)
              ) {
                const walker = document.createTreeWalker(added, NodeFilter.SHOW_TEXT);
                let currentNode = walker.nextNode();
                while (currentNode && immediateNodes.length < MAX_IMMEDIATE_MUTATION_NODES) {
                  const parentEl = currentNode.parentElement;
                  if (
                    parentEl &&
                    !SKIP_IMMEDIATE_TAGS.has(parentEl.tagName) &&
                    !textReplacer.isElementFrozen(parentEl)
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
      if (isCurrentPageBlocked()) return;
      const now = Date.now();
      const elapsed = now - lastScrollScheduleAt;
      if (elapsed >= SCROLL_THROTTLE_MS) {
        lastScrollScheduleAt = now;
        if (scrollThrottleTimer) {
          clearTimeout(scrollThrottleTimer);
          scrollThrottleTimer = null;
        }
        viewportTranslator.scheduleViewportTranslate(SCROLL_VIEWPORT_DELAY_MS);
      } else if (!scrollThrottleTimer) {
        scrollThrottleTimer = setTimeout(() => {
          scrollThrottleTimer = null;
          lastScrollScheduleAt = Date.now();
          if (!isCurrentPageBlocked()) {
            viewportTranslator.scheduleViewportTranslate(SCROLL_VIEWPORT_DELAY_MS);
          }
        }, SCROLL_THROTTLE_MS - elapsed);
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
      if (scrollThrottleTimer) {
        clearTimeout(scrollThrottleTimer);
        scrollThrottleTimer = null;
      }
      window.removeEventListener('popstate', onPopState);
      window.removeEventListener('hashchange', handleNavigationChange);
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('load', onLoad);
      history.pushState = originalPushState;
      history.replaceState = originalReplaceState;
    };

    if (!isCurrentPageBlocked() && state.autoTranslateEnabled) {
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
