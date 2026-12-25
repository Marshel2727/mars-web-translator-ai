import {
  BACKGROUND_TRANSLATE_DELAY_MS,
  MAX_BACKGROUND_NODES_PER_SCAN,
  MAX_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_PRIORITY_NODES_PER_SCAN,
  PRIORITY_TRANSLATE_DELAY_MS,
} from '~/utils/constants';
import type { DomScanner } from '../dom_scanner';
import type { TextReplacer } from '../text_replacer';
import type { ContentTranslationState, QueueType } from './types';

const PRIORITY_MAX_WAIT_MS = 500;
const BACKGROUND_MAX_WAIT_MS = 2500;

function isElementInViewportRect(el: Element): boolean {
  const rect = el.getBoundingClientRect();
  return (
    rect.width > 0 &&
    rect.height > 0 &&
    rect.bottom > 0 &&
    rect.right > 0 &&
    rect.top < window.innerHeight &&
    rect.left < window.innerWidth
  );
}

export interface QueueSchedulerDeps {
  state: ContentTranslationState;
  domScanner: DomScanner;
  textReplacer: TextReplacer;
  isNodeInActiveBatch: (node: Text) => boolean;
  onViewportNodesQueued: (isParentInViewport: (parent: Element | null) => boolean) => void;
  onScheduleQueueProcessing: (delay: number, pageToken: number) => void;
}

export interface QueueScheduler {
  isParentCurrentlyInViewport: (parent: Element | null) => boolean;
  enqueueNodes: (nodes: Text[], queueType: QueueType, skipValidation?: boolean) => number;
  dequeueBatch: (queueType: QueueType) => Text[];
  enqueueViewportText: () => number;
  enqueueBackgroundText: () => number;
  releaseQueuedNodes: (nodes: Text[]) => void;
  scheduleViewportTranslate: (delay?: number) => void;
  scheduleBackgroundTranslate: (delay?: number) => void;
  resetQueues: () => void;
  clearTimers: () => void;
  dispose: () => void;
}

/**
 * Creates the priority/background queue scheduler and IntersectionObserver tracker.
 */
export function createQueueScheduler({
  state,
  domScanner,
  textReplacer,
  isNodeInActiveBatch,
  onViewportNodesQueued,
  onScheduleQueueProcessing,
}: QueueSchedulerDeps): QueueScheduler {
  const visibleElements = new Set<Element>();
  const trackedByObserver = new WeakSet<Element>();
  const ioKnownVisibility = new WeakMap<Element, boolean>();
  const validatedNodeText = new WeakMap<Text, string>();
  let priorityFirstScheduleAt: number | null = null;
  let backgroundFirstScheduleAt: number | null = null;
  let intersectionObserver: IntersectionObserver | null =
    typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              ioKnownVisibility.set(entry.target, entry.isIntersecting);
              if (entry.isIntersecting) {
                visibleElements.add(entry.target);
              } else {
                visibleElements.delete(entry.target);
              }
            }
          },
          { rootMargin: '200px 0px', threshold: 0 },
        )
      : null;

  function observeCandidateElements(nodes: Text[]): void {
    if (!intersectionObserver) return;
    for (const node of nodes) {
      const parent = node.parentElement;
      if (!parent || trackedByObserver.has(parent)) continue;
      trackedByObserver.add(parent);
      intersectionObserver.observe(parent);
    }
  }

  function isParentCurrentlyInViewport(parent: Element | null): boolean {
    if (!parent || !document.body.contains(parent)) return false;
    if (visibleElements.has(parent)) return true;
    if (intersectionObserver && ioKnownVisibility.has(parent)) {
      return Boolean(ioKnownVisibility.get(parent));
    }
    return isElementInViewportRect(parent);
  }

  function getFrozenChecker(): ((el: Element) => boolean) | undefined {
    return textReplacer.isElementFrozen
      ? (el: Element) => textReplacer.isElementFrozen(el)
      : undefined;
  }

  function enqueueNodes(
    nodes: Text[],
    queueType: QueueType,
    skipValidation = false,
  ): number {
    const queue = queueType === 'priority' ? state.priorityQueue : state.backgroundQueue;
    const queueSet =
      queueType === 'priority' ? state.priorityNodeSet : state.backgroundNodeSet;
    const scanCache = skipValidation
      ? null
      : new WeakMap<Element, { allowedParent: boolean; inViewport: boolean }>();
    const isElementFrozen = getFrozenChecker();
    let queuedCount = 0;

    for (const node of nodes) {
      if (state.originalTextMap.has(node)) continue;
      if (queueSet.has(node) || isNodeInActiveBatch(node)) continue;
      if (queueType === 'background' && state.queuedNodeSet.has(node)) continue;

      if (!skipValidation) {
        if (
          !domScanner.isTranslatableNode(
            node,
            { isElementFrozen },
            state.originalTextMap,
            scanCache,
          )
        ) {
          continue;
        }
        const cachedTranslation = textReplacer.getCachedTranslation(
          node.nodeValue,
          state.cacheContext,
        );
        if (cachedTranslation) continue;
      }

      queue.push(node);
      queueSet.add(node);
      state.queuedNodeSet.add(node);
      validatedNodeText.set(node, (node.nodeValue ?? '').trim());
      queuedCount += 1;
    }

    return queuedCount;
  }

  function dequeueBatch(queueType: QueueType): Text[] {
    const queue = queueType === 'priority' ? state.priorityQueue : state.backgroundQueue;
    const queueSet =
      queueType === 'priority' ? state.priorityNodeSet : state.backgroundNodeSet;
    const scanCache = new WeakMap<Element, { allowedParent: boolean; inViewport: boolean }>();
    const isElementFrozen = getFrozenChecker();
    const batch: Text[] = [];
    const configuredBatchSize = Number.isFinite(state.maxBatchSize)
      ? state.maxBatchSize
      : MAX_BATCH_SIZE;
    const batchSize = Math.max(
      1,
      Math.min(configuredBatchSize, MAX_BATCH_SIZE),
    );

    let totalChars = 0;
    while (queue.length > 0 && batch.length < batchSize) {
      const node = queue.shift();
      if (!node) continue;
      queueSet.delete(node);

      const parentEl = node.parentElement;
      const nodeText = (node.nodeValue ?? '').trim();
      const alreadyValidated =
        Boolean(nodeText) && validatedNodeText.get(node) === nodeText;

      let inViewport = false;
      if (alreadyValidated) {
        const connected =
          parentEl &&
          (typeof parentEl.isConnected === 'boolean'
            ? parentEl.isConnected
            : Boolean(document.body?.contains(parentEl)));
        if (
          !parentEl ||
          !connected ||
          state.originalTextMap.has(node) ||
          isElementFrozen?.(parentEl)
        ) {
          state.queuedNodeSet.delete(node);
          validatedNodeText.delete(node);
          continue;
        }
        if (queueType === 'priority') {
          inViewport =
            intersectionObserver && ioKnownVisibility.has(parentEl)
              ? Boolean(ioKnownVisibility.get(parentEl))
              : isParentCurrentlyInViewport(parentEl);
        }
      } else {
        if (
          !domScanner.isTranslatableNode(
            node,
            {
              isElementFrozen,
              visibleElements: intersectionObserver ? visibleElements : undefined,
            },
            state.originalTextMap,
            scanCache,
          )
        ) {
          state.queuedNodeSet.delete(node);
          validatedNodeText.delete(node);
          continue;
        }
        validatedNodeText.set(node, nodeText);
        if (queueType === 'priority') {
          inViewport =
            parentEl && intersectionObserver && ioKnownVisibility.has(parentEl)
              ? Boolean(ioKnownVisibility.get(parentEl))
              : parentEl && scanCache.has(parentEl)
                ? Boolean(scanCache.get(parentEl)?.inViewport)
                : isParentCurrentlyInViewport(parentEl);
        }
      }

      if (queueType === 'priority' && !inViewport) {
        if (!state.backgroundNodeSet.has(node)) {
          state.backgroundQueue.push(node);
          state.backgroundNodeSet.add(node);
        }
        state.queuedNodeSet.add(node);
        continue;
      }

      const nodeCharLen = nodeText.length;
      if (batch.length > 0 && totalChars + nodeCharLen > MAX_BATCH_TOTAL_CHARS) {
        queue.unshift(node);
        queueSet.add(node);
        break;
      }

      totalChars += nodeCharLen;
      batch.push(node);
    }

    return batch;
  }

  function cleanupState(): void {
    domScanner.cleanupState(state.originalTextMap, {
      queuedNodeSet: state.queuedNodeSet,
      priorityNodeSet: state.priorityNodeSet,
      backgroundNodeSet: state.backgroundNodeSet,
    });
    if (visibleElements.size > 0 && typeof document !== 'undefined' && document.body) {
      for (const el of visibleElements) {
        const connected =
          typeof el.isConnected === 'boolean' ? el.isConnected : document.body.contains(el);
        if (!connected) {
          visibleElements.delete(el);
          intersectionObserver?.unobserve?.(el);
        }
      }
    }
  }

  function enqueueViewportText(): number {
    if (!document.body) return 0;

    cleanupState();
    const nodes = domScanner.collectTextNodes(
      {
        visibleOnly: true,
        limit: MAX_PRIORITY_NODES_PER_SCAN,
        isElementFrozen: getFrozenChecker(),
        visibleElements: intersectionObserver ? visibleElements : undefined,
      },
      state.originalTextMap,
    );
    observeCandidateElements(nodes);
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext, {
      skipValidation: true,
    });
    const queuedCount = enqueueNodes(nodes, 'priority', true);

    if (queuedCount > 0) {
      onViewportNodesQueued(isParentCurrentlyInViewport);
    }

    return cachedCount + queuedCount;
  }

  function enqueueBackgroundText(): number {
    if (!document.body) return 0;

    cleanupState();
    const nodes = domScanner.collectTextNodes(
      {
        visibleOnly: false,
        limit: MAX_BACKGROUND_NODES_PER_SCAN,
        isElementFrozen: getFrozenChecker(),
      },
      state.originalTextMap,
    );
    observeCandidateElements(nodes);
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext, {
      skipValidation: true,
    });
    const queuedCount = enqueueNodes(nodes, 'background', true);

    return cachedCount + queuedCount;
  }

  function releaseQueuedNodes(nodes: Text[]): void {
    for (const node of nodes) {
      state.queuedNodeSet.delete(node);
      state.priorityNodeSet.delete(node);
      state.backgroundNodeSet.delete(node);
    }
  }

  function scheduleViewportTranslate(delay = PRIORITY_TRANSLATE_DELAY_MS): void {
    if (!state.autoTranslateEnabled || !document.body) return;

    const now = Date.now();
    let effectiveDelay = delay;
    if (delay <= 0) {
      priorityFirstScheduleAt = null;
    } else {
      if (priorityFirstScheduleAt === null) {
        priorityFirstScheduleAt = now;
      }
      const remainingMaxWait = Math.max(
        0,
        PRIORITY_MAX_WAIT_MS - (now - priorityFirstScheduleAt),
      );
      if (state.priorityTimer && remainingMaxWait === 0) {
        return;
      }
      effectiveDelay = Math.min(delay, remainingMaxWait);
    }

    if (state.priorityTimer) {
      clearTimeout(state.priorityTimer);
    }

    const pageToken = state.activePageToken;

    state.priorityTimer = setTimeout(() => {
      state.priorityTimer = null;
      priorityFirstScheduleAt = null;
      enqueueViewportText();
      onScheduleQueueProcessing(0, pageToken);
    }, effectiveDelay);
  }

  function scheduleBackgroundTranslate(delay = BACKGROUND_TRANSLATE_DELAY_MS): void {
    if (!state.autoTranslateEnabled || !document.body) return;

    const now = Date.now();
    let effectiveDelay = delay;
    if (delay <= 0) {
      backgroundFirstScheduleAt = null;
    } else {
      if (backgroundFirstScheduleAt === null) {
        backgroundFirstScheduleAt = now;
      }
      const remainingMaxWait = Math.max(
        0,
        BACKGROUND_MAX_WAIT_MS - (now - backgroundFirstScheduleAt),
      );
      if (state.backgroundTimer && remainingMaxWait === 0) {
        return;
      }
      effectiveDelay = Math.min(delay, remainingMaxWait);
    }

    if (state.backgroundTimer) {
      clearTimeout(state.backgroundTimer);
    }

    const pageToken = state.activePageToken;

    state.backgroundTimer = setTimeout(() => {
      state.backgroundTimer = null;
      backgroundFirstScheduleAt = null;
      enqueueBackgroundText();
      onScheduleQueueProcessing(0, pageToken);
    }, effectiveDelay);
  }

  function resetQueues(): void {
    state.priorityQueue = [];
    state.backgroundQueue = [];
    state.queuedNodeSet.clear();
    state.priorityNodeSet.clear();
    state.backgroundNodeSet.clear();
    priorityFirstScheduleAt = null;
    backgroundFirstScheduleAt = null;
  }

  function clearTimers(): void {
    if (state.priorityTimer) {
      clearTimeout(state.priorityTimer);
      state.priorityTimer = null;
    }

    if (state.backgroundTimer) {
      clearTimeout(state.backgroundTimer);
      state.backgroundTimer = null;
    }

    priorityFirstScheduleAt = null;
    backgroundFirstScheduleAt = null;
  }

  function dispose(): void {
    if (intersectionObserver) {
      intersectionObserver.disconnect();
      intersectionObserver = null;
    }
    visibleElements.clear();
  }

  return {
    isParentCurrentlyInViewport,
    enqueueNodes,
    dequeueBatch,
    enqueueViewportText,
    enqueueBackgroundText,
    releaseQueuedNodes,
    scheduleViewportTranslate,
    scheduleBackgroundTranslate,
    resetQueues,
    clearTimers,
    dispose,
  };
}
