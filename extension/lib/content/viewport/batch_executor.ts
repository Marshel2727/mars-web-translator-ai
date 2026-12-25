import {
  BACKGROUND_BATCH_PAUSE_MS,
  BACKGROUND_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_TRANSLATE_ITEM_CHARS,
  PRIORITY_MICRO_BATCH_SIZE,
} from '~/utils/constants';
import type { TranslateItem } from '~/utils/types';
import type { TextReplacer } from '../text_replacer';
import type {
  BatchExecutionContext,
  ContentTranslationState,
  QueueType,
  SavedTextEntry,
  ViewportTranslateResult,
  ViewportTranslatorApi,
} from './types';

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

const MAX_BATCH_PERF_SAMPLES = 50;

export interface BatchPerfSample {
  queueType: QueueType | 'direct';
  itemCount: number;
  microBatchSize: number;
  ttftMs: number | null;
  totalMs: number;
  cacheHits: number;
  appliedCount: number;
  aborted: boolean;
}

export interface BatchPerfMetrics {
  batchCount: number;
  totalItemsSent: number;
  totalCacheHits: number;
  totalAppliedItems: number;
  recentBatches: BatchPerfSample[];
}

const batchPerfMetrics: BatchPerfMetrics = {
  batchCount: 0,
  totalItemsSent: 0,
  totalCacheHits: 0,
  totalAppliedItems: 0,
  recentBatches: [],
};

function nowMs(): number {
  return typeof performance !== 'undefined' && typeof performance.now === 'function'
    ? performance.now()
    : Date.now();
}

function recordBatchPerfSample(sample: BatchPerfSample): void {
  batchPerfMetrics.batchCount += 1;
  batchPerfMetrics.totalItemsSent += sample.itemCount;
  batchPerfMetrics.totalCacheHits += sample.cacheHits;
  batchPerfMetrics.totalAppliedItems += sample.appliedCount;
  batchPerfMetrics.recentBatches.push(sample);
  if (batchPerfMetrics.recentBatches.length > MAX_BATCH_PERF_SAMPLES) {
    batchPerfMetrics.recentBatches.shift();
  }
  const g = globalThis as typeof globalThis & {
    __marsPerfMetrics?: { ws?: unknown; batches?: BatchPerfMetrics };
  };
  g.__marsPerfMetrics = { ...(g.__marsPerfMetrics ?? {}), batches: batchPerfMetrics };
}

/**
 * Returns a read-only snapshot of lightweight per-batch viewport translation metrics.
 */
export function getBatchPerfMetrics(): BatchPerfMetrics {
  return {
    ...batchPerfMetrics,
    recentBatches: batchPerfMetrics.recentBatches.map((sample) => ({ ...sample })),
  };
}

function isAbortError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const err = error as { name?: unknown; code?: unknown };
  return err.name === 'AbortError' || err.code === 'ABORTED';
}

export interface BatchExecutorDeps {
  state: ContentTranslationState;
  textReplacer: TextReplacer;
  api: ViewportTranslatorApi;
  onTranslationProfile?: (profile: string, model: string) => void;
  dequeueBatch: (queueType: QueueType) => Text[];
  releaseQueuedNodes: (nodes: Text[]) => void;
}

export interface BatchExecutor {
  isNodeInActiveBatch: (node: Text) => boolean;
  preemptIfNeeded: (
    isParentCurrentlyInViewport: (parent: Element | null) => boolean,
  ) => void;
  abortActiveBatch: (requeueToBackground: boolean) => void;
  translateNodeBatch: (
    batchNodes: Text[],
    pageToken: number,
    batchContext?: BatchExecutionContext,
  ) => Promise<number>;
  processQueues: (pageToken?: number) => Promise<ViewportTranslateResult>;
  scheduleQueueProcessing: (delay?: number, pageToken?: number) => void;
  clearQueueProcessTimer: () => void;
}

/**
 * Creates the batch deduplication, streaming/batch translation apply, and abort controller.
 */
export function createBatchExecutor({
  state,
  textReplacer,
  api,
  onTranslationProfile,
  dequeueBatch,
  releaseQueuedNodes,
}: BatchExecutorDeps): BatchExecutor {
  let activeBatchController: AbortController | null = null;
  let activeBatchType: QueueType | null = null;
  let activeBatchNodes: Text[] = [];
  let activeBatchNodeSet = new Set<Text>();
  let activeBatchAppliedNodes = new Set<Text>();
  const abortedControllers = new Set<AbortController>();
  let queueProcessTimer: ReturnType<typeof setTimeout> | null = null;

  function isNodeInActiveBatch(node: Text): boolean {
    return activeBatchNodeSet.has(node);
  }

  function abortActiveBatch(requeueToBackground: boolean): void {
    const controller = activeBatchController;
    if (!controller) return;
    const nodes = activeBatchNodes;
    const applied = activeBatchAppliedNodes;

    abortedControllers.add(controller);
    activeBatchController = null;
    activeBatchType = null;
    activeBatchNodes = [];
    activeBatchNodeSet = new Set();
    activeBatchAppliedNodes = new Set();

    controller.abort();
    releaseQueuedNodes(nodes);

    if (requeueToBackground && state.autoTranslateEnabled) {
      for (const node of nodes) {
        if (applied.has(node)) continue;
        if (state.originalTextMap.has(node)) continue;
        if (!node.parentElement || !document.body.contains(node.parentElement)) continue;
        if (!state.backgroundNodeSet.has(node) && !state.queuedNodeSet.has(node)) {
          state.backgroundQueue.push(node);
          state.backgroundNodeSet.add(node);
          state.queuedNodeSet.add(node);
        }
      }
    }
  }

  function preemptIfNeeded(
    isParentCurrentlyInViewport: (parent: Element | null) => boolean,
  ): void {
    if (!activeBatchController) return;
    if (activeBatchType === 'background') {
      abortActiveBatch(true);
    } else if (activeBatchType === 'priority' && activeBatchNodes.length > 0) {
      let offscreenCount = 0;
      for (const node of activeBatchNodes) {
        if (!isParentCurrentlyInViewport(node.parentElement)) {
          offscreenCount += 1;
        }
      }
      if (offscreenCount / activeBatchNodes.length >= 0.8) {
        abortActiveBatch(true);
      }
    }
  }

  function applyTranslationProfile(
    profile: string | undefined,
    model: string | undefined,
  ): void {
    if (model) {
      state.activeModel = model;
    }
    if (profile && model) {
      if (onTranslationProfile) {
        onTranslationProfile(profile, model);
      } else {
        state.translationProfile = profile;
        state.activeModel = model;
        state.cacheContext = {
          translationProfile: profile,
          model,
          optionsFingerprint: state.optionsFingerprint,
        };
      }
    }
  }

  async function translateNodeBatch(
    batchNodes: Text[],
    pageToken: number,
    batchContext?: BatchExecutionContext,
  ): Promise<number> {
    const nodesById = new Map<string, SavedTextEntry[]>();
    const idByTrimmedText = new Map<string, string>();
    const uniqueItems: TranslateItem[] = [];
    const timestamp = Date.now();
    const signal = batchContext?.signal;

    let totalChars = 0;
    for (const node of batchNodes) {
      const originalText = node.nodeValue ?? '';
      const trimmedText = originalText.trim();
      if (!trimmedText || trimmedText.length > MAX_TRANSLATE_ITEM_CHARS) continue;

      let id = idByTrimmedText.get(trimmedText);
      if (!id) {
        if (uniqueItems.length > 0 && totalChars + trimmedText.length > MAX_BATCH_TOTAL_CHARS) {
          continue;
        }
        id = `mars-${timestamp}-${uniqueItems.length}`;
        idByTrimmedText.set(trimmedText, id);
        nodesById.set(id, []);
        uniqueItems.push({
          id,
          text: trimmedText,
        });
        totalChars += trimmedText.length;
      }

      nodesById.get(id)?.push({
        node,
        originalText,
      });
    }

    if (uniqueItems.length === 0) {
      return 0;
    }

    const appliedItemIds = new Set<string>();
    let translatedCount = 0;

    function applyResultItems(
      results: Array<{ id: string; translated_text: string }>,
      syncSession = true,
    ): number {
      if (pageToken !== state.activePageToken || signal?.aborted) return 0;
      const pendingEntries: Array<{ entries: SavedTextEntry[]; translatedText: string }> =
        [];

      for (const result of results) {
        if (appliedItemIds.has(result.id)) continue;
        appliedItemIds.add(result.id);
        const entries = nodesById.get(result.id);
        if (entries && entries.length > 0) {
          pendingEntries.push({ entries, translatedText: result.translated_text });
        }
      }

      if (pendingEntries.length === 0) return 0;

      let count = 0;
      if (textReplacer.beginApplying) {
        textReplacer.beginApplying();
      } else {
        state.isApplyingTranslations = true;
      }

      try {
        for (const item of pendingEntries) {
          for (const saved of item.entries) {
            if (
              typeof document === 'undefined' ||
              !document.body ||
              !saved.node.parentElement ||
              !document.body.contains(saved.node.parentElement)
            ) {
              continue;
            }
            if (textReplacer.isElementFrozen?.(saved.node.parentElement)) continue;
            if (saved.node.nodeValue !== saved.originalText) continue;

            const applied = textReplacer.applyTranslation(
              saved.node,
              saved.originalText,
              item.translatedText,
              {
                cacheContext: state.cacheContext,
                markProcessed: true,
                syncSession,
              },
            );
            if (applied) {
              count += 1;
              batchContext?.appliedNodes?.add(saved.node);
            }
          }
        }
      } finally {
        if (textReplacer.endApplying) {
          textReplacer.endApplying();
        } else {
          setTimeout(() => {
            state.isApplyingTranslations = false;
          }, 0);
        }
      }

      return count;
    }

    if (typeof api.translateBatchStream === 'function') {
      const microBatchSize =
        batchContext?.microBatchSize ??
        (batchNodes.length <= PRIORITY_MICRO_BATCH_SIZE
          ? PRIORITY_MICRO_BATCH_SIZE
          : BACKGROUND_BATCH_SIZE);
      const startedAt = nowMs();
      let firstItemAt: number | null = null;
      let cacheHits = 0;

      try {
        const data = await api.translateBatchStream(uniqueItems, {
          mode: 'translate',
          microBatchSize,
          signal,
          onProfile: (profile, model) => {
            if (pageToken !== state.activePageToken || signal?.aborted) return;
            applyTranslationProfile(profile, model);
          },
          onItem: (item) => {
            if (firstItemAt === null) {
              firstItemAt = nowMs();
            }
            if (item.cached) {
              cacheHits += 1;
            }
            if (pageToken !== state.activePageToken || signal?.aborted) return;
            if (item.translation_profile && item.model) {
              applyTranslationProfile(item.translation_profile, item.model);
            }
            translatedCount += applyResultItems([item], false);
          },
        });

        if (pageToken !== state.activePageToken || signal?.aborted) {
          recordBatchPerfSample({
            queueType: activeBatchType ?? 'direct',
            itemCount: uniqueItems.length,
            microBatchSize,
            ttftMs: firstItemAt !== null ? Math.round((firstItemAt - startedAt) * 100) / 100 : null,
            totalMs: Math.round((nowMs() - startedAt) * 100) / 100,
            cacheHits,
            appliedCount: translatedCount,
            aborted: true,
          });
          return translatedCount;
        }

        const dataModel = typeof data?.model === 'string' ? data.model : undefined;
        applyTranslationProfile(data?.translation_profile, dataModel);
        translatedCount += applyResultItems(data?.results || [], false);
        recordBatchPerfSample({
          queueType: activeBatchType ?? 'direct',
          itemCount: uniqueItems.length,
          microBatchSize,
          ttftMs: firstItemAt !== null ? Math.round((firstItemAt - startedAt) * 100) / 100 : null,
          totalMs: Math.round((nowMs() - startedAt) * 100) / 100,
          cacheHits,
          appliedCount: translatedCount,
          aborted: false,
        });
        return translatedCount;
      } catch (error) {
        recordBatchPerfSample({
          queueType: activeBatchType ?? 'direct',
          itemCount: uniqueItems.length,
          microBatchSize,
          ttftMs: firstItemAt !== null ? Math.round((firstItemAt - startedAt) * 100) / 100 : null,
          totalMs: Math.round((nowMs() - startedAt) * 100) / 100,
          cacheHits,
          appliedCount: translatedCount,
          aborted: isAbortError(error) || Boolean(signal?.aborted),
        });
        throw error;
      }
    }

    const startedAt = nowMs();
    try {
      const data = signal
        ? await api.translateBatch(uniqueItems, 'translate', signal)
        : await api.translateBatch(uniqueItems);

      if (pageToken !== state.activePageToken || signal?.aborted) {
        recordBatchPerfSample({
          queueType: activeBatchType ?? 'direct',
          itemCount: uniqueItems.length,
          microBatchSize: uniqueItems.length,
          ttftMs: null,
          totalMs: Math.round((nowMs() - startedAt) * 100) / 100,
          cacheHits: 0,
          appliedCount: 0,
          aborted: true,
        });
        return 0;
      }

      const dataModel = typeof data.model === 'string' ? data.model : undefined;
      applyTranslationProfile(data.translation_profile, dataModel);
      const cacheHits = (data.results || []).reduce(
        (acc, item) => acc + (item.cached ? 1 : 0),
        0,
      );
      translatedCount += applyResultItems(data.results || []);
      const totalMs = Math.round((nowMs() - startedAt) * 100) / 100;
      recordBatchPerfSample({
        queueType: activeBatchType ?? 'direct',
        itemCount: uniqueItems.length,
        microBatchSize: uniqueItems.length,
        ttftMs: totalMs,
        totalMs,
        cacheHits,
        appliedCount: translatedCount,
        aborted: false,
      });
      return translatedCount;
    } catch (error) {
      recordBatchPerfSample({
        queueType: activeBatchType ?? 'direct',
        itemCount: uniqueItems.length,
        microBatchSize: uniqueItems.length,
        ttftMs: null,
        totalMs: Math.round((nowMs() - startedAt) * 100) / 100,
        cacheHits: 0,
        appliedCount: translatedCount,
        aborted: isAbortError(error) || Boolean(signal?.aborted),
      });
      throw error;
    }
  }

  function scheduleQueueProcessing(
    delay = 0,
    pageToken = state.activePageToken,
  ): void {
    if (queueProcessTimer) {
      clearTimeout(queueProcessTimer);
    }
    queueProcessTimer = setTimeout(() => {
      queueProcessTimer = null;
      processQueues(pageToken).catch((error) => {
        if (!isAbortError(error)) {
          console.error('Mars Translator gagal menerjemahkan antrean:', error);
        }
      });
    }, delay);
  }

  async function processQueues(
    pageToken = state.activePageToken,
  ): Promise<ViewportTranslateResult> {
    if (state.isProcessingQueue || !state.autoTranslateEnabled) {
      return {
        ok: true,
        message: 'Terjemahan sedang berjalan',
      };
    }

    state.isProcessingQueue = true;
    let translatedCount = 0;

    try {
      while (state.autoTranslateEnabled && pageToken === state.activePageToken) {
        const queueType: QueueType =
          state.priorityQueue.length > 0 ? 'priority' : 'background';

        if (queueType === 'background' && state.backgroundQueue.length === 0) break;
        if (queueType === 'priority' && state.priorityQueue.length === 0) break;

        const batchNodes = dequeueBatch(queueType);
        if (batchNodes.length === 0) continue;

        const controller = new AbortController();
        const appliedNodes = new Set<Text>();
        activeBatchController = controller;
        activeBatchType = queueType;
        activeBatchNodes = batchNodes;
        activeBatchNodeSet = new Set(batchNodes);
        activeBatchAppliedNodes = appliedNodes;

        const microBatchSize =
          queueType === 'priority' ? PRIORITY_MICRO_BATCH_SIZE : BACKGROUND_BATCH_SIZE;

        try {
          translatedCount += await translateNodeBatch(batchNodes, pageToken, {
            signal: controller.signal,
            microBatchSize,
            appliedNodes,
          });
        } catch (error) {
          if (!isAbortError(error)) {
            throw error;
          }
        } finally {
          if (activeBatchController === controller) {
            activeBatchController = null;
            activeBatchType = null;
            activeBatchNodes = [];
            activeBatchNodeSet = new Set();
            activeBatchAppliedNodes = new Set();
          }
          if (!abortedControllers.has(controller)) {
            releaseQueuedNodes(batchNodes);
          } else {
            abortedControllers.delete(controller);
          }
        }

        if (
          queueType === 'background' &&
          state.priorityQueue.length === 0 &&
          state.autoTranslateEnabled &&
          pageToken === state.activePageToken
        ) {
          await wait(BACKGROUND_BATCH_PAUSE_MS);
        }
      }
    } finally {
      state.isProcessingQueue = false;
    }

    if (
      state.autoTranslateEnabled &&
      pageToken === state.activePageToken &&
      (state.priorityQueue.length > 0 || state.backgroundQueue.length > 0)
    ) {
      scheduleQueueProcessing(0, pageToken);
    }

    return {
      ok: true,
      message: `${translatedCount} teks berhasil diterjemahkan`,
    };
  }

  function clearQueueProcessTimer(): void {
    if (queueProcessTimer) {
      clearTimeout(queueProcessTimer);
      queueProcessTimer = null;
    }
  }

  return {
    isNodeInActiveBatch,
    preemptIfNeeded,
    abortActiveBatch,
    translateNodeBatch,
    processQueues,
    scheduleQueueProcessing,
    clearQueueProcessTimer,
  };
}
