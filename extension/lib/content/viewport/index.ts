import {
  BACKGROUND_TRANSLATE_DELAY_MS,
  PRIORITY_TRANSLATE_DELAY_MS,
} from '~/utils/constants';
import { createBatchExecutor, type BatchExecutor } from './batch_executor';
import { createQueueScheduler, type QueueScheduler } from './queue_scheduler';
import type {
  ContentTranslationState,
  CreateViewportTranslatorDeps,
  ViewportTranslateResult,
  ViewportTranslator,
  ViewportTranslatorApi,
} from './types';

export type {
  ContentTranslationState,
  CreateViewportTranslatorDeps,
  ViewportTranslateResult,
  ViewportTranslator,
  ViewportTranslatorApi,
};

/**
 * Creates a viewport-first, queued DOM translator controller.
 */
export function createViewportTranslator({
  state,
  domScanner,
  textReplacer,
  api,
  onTranslationProfile,
}: CreateViewportTranslatorDeps): ViewportTranslator {
  let executor!: BatchExecutor;
  const scheduler: QueueScheduler = createQueueScheduler({
    state,
    domScanner,
    textReplacer,
    isNodeInActiveBatch: (node) => executor.isNodeInActiveBatch(node),
    onViewportNodesQueued: (isParentInViewport) =>
      executor.preemptIfNeeded(isParentInViewport),
    onScheduleQueueProcessing: (delay, pageToken) =>
      executor.scheduleQueueProcessing(delay, pageToken),
  });

  executor = createBatchExecutor({
    state,
    textReplacer,
    api,
    onTranslationProfile,
    dequeueBatch: (queueType) => scheduler.dequeueBatch(queueType),
    releaseQueuedNodes: (nodes) => scheduler.releaseQueuedNodes(nodes),
  });

  async function translateViewportNow(): Promise<ViewportTranslateResult> {
    const queuedOrCachedCount = scheduler.enqueueViewportText();

    if (queuedOrCachedCount === 0) {
      return {
        ok: false,
        message: 'Tidak ada teks yang memenuhi syarat untuk diterjemahkan',
      };
    }

    return executor.processQueues(state.activePageToken);
  }

  function clearTimers(): void {
    scheduler.clearTimers();
    executor.clearQueueProcessTimer();
  }

  function restoreOriginalText(): void {
    state.autoTranslateEnabled = false;
    executor.abortActiveBatch(false);
    clearTimers();
    scheduler.resetQueues();
    textReplacer.restoreOriginalText();
  }

  function handlePageChange(): void {
    state.activePageToken += 1;
    state.autoTranslateEnabled = state.autoTranslatePreference;
    executor.abortActiveBatch(false);
    clearTimers();
    scheduler.resetQueues();
    scheduler.scheduleViewportTranslate(PRIORITY_TRANSLATE_DELAY_MS);
    scheduler.scheduleBackgroundTranslate(BACKGROUND_TRANSLATE_DELAY_MS);
  }

  function handleModelChange(model?: string | null): void {
    const shouldTranslate = state.autoTranslateEnabled;
    state.activePageToken += 1;
    state.activeModel = model || null;
    state.translationProfile = null;
    state.cacheContext = null;
    executor.abortActiveBatch(false);
    clearTimers();
    scheduler.resetQueues();
    textReplacer.restoreOriginalText();
    state.autoTranslateEnabled = shouldTranslate;

    if (shouldTranslate) {
      scheduler.scheduleViewportTranslate(0);
      scheduler.scheduleBackgroundTranslate(BACKGROUND_TRANSLATE_DELAY_MS);
    }
  }

  function dispose(): void {
    executor.abortActiveBatch(false);
    clearTimers();
    scheduler.resetQueues();
    scheduler.dispose();
  }

  return {
    clearTimers,
    dispose,
    handleModelChange,
    handlePageChange,
    restoreOriginalText,
    scheduleBackgroundTranslate: scheduler.scheduleBackgroundTranslate,
    scheduleViewportTranslate: scheduler.scheduleViewportTranslate,
    translateNodeBatch: executor.translateNodeBatch,
    translateViewportNow,
  };
}
