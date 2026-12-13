import {
  BACKGROUND_BATCH_PAUSE_MS,
  BACKGROUND_BATCH_SIZE,
  BACKGROUND_TRANSLATE_DELAY_MS,
  MAX_BACKGROUND_NODES_PER_SCAN,
  MAX_BATCH_SIZE,
  MAX_PRIORITY_NODES_PER_SCAN,
  PRIORITY_MICRO_BATCH_SIZE,
  PRIORITY_TRANSLATE_DELAY_MS,
} from '~/utils/constants';
import type {
  TranslateBatchResponse,
  TranslateItem,
  TranslateStreamOptions,
  TranslationMode,
} from '~/utils/types';
import type { DomScanner } from './dom_scanner';
import type { CacheContext, TextReplacer } from './text_replacer';

export interface ContentTranslationState {
  originalTextMap: Map<Text, string>;
  translationCache: Map<string, string>;
  priorityQueue: Text[];
  backgroundQueue: Text[];
  queuedNodeSet: Set<Text>;
  priorityNodeSet: Set<Text>;
  backgroundNodeSet: Set<Text>;
  autoTranslatePreference: boolean;
  autoTranslateEnabled: boolean;
  disabledHosts?: string[];
  maxBatchSize: number;
  activeModel: string | null;
  translationProfile: string | null;
  optionsFingerprint: string;
  cacheContext: CacheContext | null;
  apiBaseUrl?: string;
  priorityTimer: ReturnType<typeof setTimeout> | null;
  backgroundTimer: ReturnType<typeof setTimeout> | null;
  navigationRetryTimers?: Array<ReturnType<typeof setTimeout>>;
  isProcessingQueue: boolean;
  isApplyingTranslations: boolean;
  activePageToken: number;
}

export interface ViewportTranslatorApi {
  translateBatch: (
    items: TranslateItem[],
    mode?: TranslationMode,
  ) => Promise<TranslateBatchResponse>;
  translateBatchStream?: (
    items: TranslateItem[],
    options?: TranslateStreamOptions,
  ) => Promise<TranslateBatchResponse>;
}

export interface CreateViewportTranslatorDeps {
  state: ContentTranslationState;
  domScanner: DomScanner;
  textReplacer: TextReplacer;
  api: ViewportTranslatorApi;
  onTranslationProfile?: (profile: string, model: string) => void;
}

export interface ViewportTranslateResult {
  ok: boolean;
  message: string;
}

export interface ViewportTranslator {
  clearTimers: () => void;
  dispose: () => void;
  handleModelChange: (model?: string | null) => void;
  handlePageChange: () => void;
  restoreOriginalText: () => void;
  scheduleBackgroundTranslate: (delay?: number) => void;
  scheduleViewportTranslate: (delay?: number) => void;
  translateNodeBatch: (batchNodes: Text[], pageToken: number) => Promise<number>;
  translateViewportNow: () => Promise<ViewportTranslateResult>;
}

type QueueType = 'priority' | 'background';

interface SavedTextEntry {
  node: Text;
  originalText: string;
}

interface BatchExecutionContext {
  signal?: AbortSignal;
  microBatchSize?: number;
  appliedNodes?: Set<Text>;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isAbortError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const err = error as { name?: unknown; code?: unknown };
  return err.name === 'AbortError' || err.code === 'ABORTED';
}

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
  const visibleElements = new Set<Element>();
  const trackedByObserver = new WeakSet<Element>();
  const ioKnownVisibility = new WeakMap<Element, boolean>();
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

  let activeBatchController: AbortController | null = null;
  let activeBatchType: QueueType | null = null;
  let activeBatchNodes: Text[] = [];
  let activeBatchNodeSet = new Set<Text>();
  let activeBatchAppliedNodes = new Set<Text>();
  const abortedControllers = new Set<AbortController>();
  let queueProcessTimer: ReturnType<typeof setTimeout> | null = null;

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

  function enqueueNodes(nodes: Text[], queueType: QueueType): number {
    const queue = queueType === 'priority' ? state.priorityQueue : state.backgroundQueue;
    const queueSet =
      queueType === 'priority' ? state.priorityNodeSet : state.backgroundNodeSet;
    const scanCache = new WeakMap<Element, { allowedParent: boolean; inViewport: boolean }>();
    const isElementFrozen = getFrozenChecker();
    let queuedCount = 0;

    for (const node of nodes) {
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

      if (queueSet.has(node) || activeBatchNodeSet.has(node)) continue;
      if (queueType === 'background' && state.queuedNodeSet.has(node)) continue;

      queue.push(node);
      queueSet.add(node);
      state.queuedNodeSet.add(node);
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
    const queueCap =
      queueType === 'priority' ? PRIORITY_MICRO_BATCH_SIZE : BACKGROUND_BATCH_SIZE;
    const batchSize = Math.max(
      1,
      Math.min(configuredBatchSize, MAX_BATCH_SIZE, queueCap),
    );

    while (queue.length > 0 && batch.length < batchSize) {
      const node = queue.shift();
      if (!node) continue;
      queueSet.delete(node);

      if (
        !domScanner.isTranslatableNode(
          node,
          { isElementFrozen },
          state.originalTextMap,
          scanCache,
        )
      ) {
        state.queuedNodeSet.delete(node);
        continue;
      }

      if (queueType === 'priority' && !isParentCurrentlyInViewport(node.parentElement)) {
        if (!state.backgroundNodeSet.has(node)) {
          state.backgroundQueue.push(node);
          state.backgroundNodeSet.add(node);
        }
        state.queuedNodeSet.add(node);
        continue;
      }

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
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext);
    const queuedCount = enqueueNodes(nodes, 'priority');

    if (queuedCount > 0 && activeBatchController) {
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
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext);
    const queuedCount = enqueueNodes(nodes, 'background');

    return cachedCount + queuedCount;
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

    for (const node of batchNodes) {
      const originalText = node.nodeValue ?? '';
      const trimmedText = originalText.trim();
      if (!trimmedText) continue;

      let id = idByTrimmedText.get(trimmedText);
      if (!id) {
        id = `mars-${timestamp}-${uniqueItems.length}`;
        idByTrimmedText.set(trimmedText, id);
        nodesById.set(id, []);
        uniqueItems.push({
          id,
          text: trimmedText,
        });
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

      const data = await api.translateBatchStream(uniqueItems, {
        mode: 'translate',
        microBatchSize,
        signal,
        onProfile: (profile, model) => {
          if (pageToken !== state.activePageToken || signal?.aborted) return;
          applyTranslationProfile(profile, model);
        },
        onItem: (item) => {
          if (pageToken !== state.activePageToken || signal?.aborted) return;
          if (item.translation_profile && item.model) {
            applyTranslationProfile(item.translation_profile, item.model);
          }
          translatedCount += applyResultItems([item]);
        },
      });

      if (pageToken !== state.activePageToken || signal?.aborted) {
        return translatedCount;
      }

      const dataModel = typeof data?.model === 'string' ? data.model : undefined;
      applyTranslationProfile(data?.translation_profile, dataModel);
      translatedCount += applyResultItems(data?.results || []);
      return translatedCount;
    }

    const data = await api.translateBatch(uniqueItems);

    if (pageToken !== state.activePageToken || signal?.aborted) {
      return 0;
    }

    const dataModel = typeof data.model === 'string' ? data.model : undefined;
    applyTranslationProfile(data.translation_profile, dataModel);
    translatedCount += applyResultItems(data.results || []);
    return translatedCount;
  }

  function releaseQueuedNodes(nodes: Text[]): void {
    for (const node of nodes) {
      state.queuedNodeSet.delete(node);
      state.priorityNodeSet.delete(node);
      state.backgroundNodeSet.delete(node);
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

  async function translateViewportNow(): Promise<ViewportTranslateResult> {
    const queuedOrCachedCount = enqueueViewportText();

    if (queuedOrCachedCount === 0) {
      return {
        ok: false,
        message: 'Tidak ada teks yang memenuhi syarat untuk diterjemahkan',
      };
    }

    return processQueues(state.activePageToken);
  }

  function scheduleViewportTranslate(delay = PRIORITY_TRANSLATE_DELAY_MS): void {
    if (!state.autoTranslateEnabled || !document.body) return;

    if (state.priorityTimer) {
      clearTimeout(state.priorityTimer);
    }

    const pageToken = state.activePageToken;

    state.priorityTimer = setTimeout(() => {
      state.priorityTimer = null;
      enqueueViewportText();
      scheduleQueueProcessing(0, pageToken);
    }, delay);
  }

  function scheduleBackgroundTranslate(delay = BACKGROUND_TRANSLATE_DELAY_MS): void {
    if (!state.autoTranslateEnabled || !document.body) return;

    if (state.backgroundTimer) {
      clearTimeout(state.backgroundTimer);
    }

    const pageToken = state.activePageToken;

    state.backgroundTimer = setTimeout(() => {
      state.backgroundTimer = null;
      enqueueBackgroundText();
      scheduleQueueProcessing(0, pageToken);
    }, delay);
  }

  function resetQueues(): void {
    state.priorityQueue = [];
    state.backgroundQueue = [];
    state.queuedNodeSet.clear();
    state.priorityNodeSet.clear();
    state.backgroundNodeSet.clear();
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

    if (queueProcessTimer) {
      clearTimeout(queueProcessTimer);
      queueProcessTimer = null;
    }
  }

  function restoreOriginalText(): void {
    state.autoTranslateEnabled = false;
    abortActiveBatch(false);
    clearTimers();
    resetQueues();
    textReplacer.restoreOriginalText();
  }

  function handlePageChange(): void {
    state.activePageToken += 1;
    state.autoTranslateEnabled = state.autoTranslatePreference;
    abortActiveBatch(false);
    clearTimers();
    resetQueues();
    scheduleViewportTranslate(PRIORITY_TRANSLATE_DELAY_MS);
    scheduleBackgroundTranslate(BACKGROUND_TRANSLATE_DELAY_MS);
  }

  function handleModelChange(model?: string | null): void {
    const shouldTranslate = state.autoTranslateEnabled;
    state.activePageToken += 1;
    state.activeModel = model || null;
    state.translationProfile = null;
    state.cacheContext = null;
    abortActiveBatch(false);
    clearTimers();
    resetQueues();
    textReplacer.restoreOriginalText();
    state.autoTranslateEnabled = shouldTranslate;

    if (shouldTranslate) {
      scheduleViewportTranslate(0);
      scheduleBackgroundTranslate(BACKGROUND_TRANSLATE_DELAY_MS);
    }
  }

  function dispose(): void {
    abortActiveBatch(false);
    clearTimers();
    resetQueues();
    if (intersectionObserver) {
      intersectionObserver.disconnect();
      intersectionObserver = null;
    }
    visibleElements.clear();
  }

  return {
    clearTimers,
    dispose,
    handleModelChange,
    handlePageChange,
    restoreOriginalText,
    scheduleBackgroundTranslate,
    scheduleViewportTranslate,
    translateNodeBatch,
    translateViewportNow,
  };
}
