import {
  BACKGROUND_BATCH_PAUSE_MS,
  BACKGROUND_TRANSLATE_DELAY_MS,
  MAX_BACKGROUND_NODES_PER_SCAN,
  MAX_BATCH_SIZE,
  MAX_PRIORITY_NODES_PER_SCAN,
  PRIORITY_TRANSLATE_DELAY_MS,
} from '~/utils/constants';
import type {
  TranslateBatchResponse,
  TranslateItem,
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

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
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

      if (queueSet.has(node)) continue;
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
    const batchSize = Math.max(1, Math.min(configuredBatchSize, MAX_BATCH_SIZE));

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

  function enqueueViewportText(): number {
    if (!document.body) return 0;

    cleanupState();
    const nodes = domScanner.collectTextNodes(
      {
        visibleOnly: true,
        limit: MAX_PRIORITY_NODES_PER_SCAN,
        isElementFrozen: getFrozenChecker(),
      },
      state.originalTextMap,
    );
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext);
    const queuedCount = enqueueNodes(nodes, 'priority');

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
    const cachedCount = textReplacer.applyCachedTranslations(nodes, state.cacheContext);
    const queuedCount = enqueueNodes(nodes, 'background');

    return cachedCount + queuedCount;
  }

  async function translateNodeBatch(
    batchNodes: Text[],
    pageToken: number,
  ): Promise<number> {
    const nodesById = new Map<string, SavedTextEntry[]>();
    const idByTrimmedText = new Map<string, string>();
    const uniqueItems: TranslateItem[] = [];
    const timestamp = Date.now();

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

    const data = await api.translateBatch(uniqueItems);

    if (pageToken !== state.activePageToken) {
      return 0;
    }

    const dataModel = typeof data.model === 'string' ? data.model : undefined;
    if (dataModel) {
      state.activeModel = dataModel;
    }
    if (data.translation_profile && dataModel) {
      if (onTranslationProfile) {
        onTranslationProfile(data.translation_profile, dataModel);
      } else {
        state.translationProfile = data.translation_profile;
        state.activeModel = dataModel;
        state.cacheContext = {
          translationProfile: data.translation_profile,
          model: dataModel,
          optionsFingerprint: state.optionsFingerprint,
        };
      }
    }

    let translatedCount = 0;
    if (textReplacer.beginApplying) {
      textReplacer.beginApplying();
    } else {
      state.isApplyingTranslations = true;
    }

    try {
      for (const result of data.results || []) {
        const entries = nodesById.get(result.id);
        if (!entries) continue;

        for (const saved of entries) {
          if (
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
            result.translated_text,
            {
              cacheContext: state.cacheContext,
              markProcessed: true,
            },
          );
          if (applied) translatedCount += 1;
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
    setTimeout(() => {
      processQueues(pageToken).catch((error) => {
        console.error('Mars Translator gagal menerjemahkan antrean:', error);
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

        try {
          translatedCount += await translateNodeBatch(batchNodes, pageToken);
        } finally {
          releaseQueuedNodes(batchNodes);
        }

        if (queueType === 'background') {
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
      scheduleQueueProcessing(0);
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
  }

  function restoreOriginalText(): void {
    state.autoTranslateEnabled = false;
    clearTimers();
    resetQueues();
    textReplacer.restoreOriginalText();
  }

  function handlePageChange(): void {
    state.activePageToken += 1;
    state.autoTranslateEnabled = state.autoTranslatePreference;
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
    clearTimers();
    resetQueues();
    textReplacer.restoreOriginalText();
    state.autoTranslateEnabled = shouldTranslate;

    if (shouldTranslate) {
      scheduleViewportTranslate(0);
      scheduleBackgroundTranslate(BACKGROUND_TRANSLATE_DELAY_MS);
    }
  }

  return {
    clearTimers,
    handleModelChange,
    handlePageChange,
    restoreOriginalText,
    scheduleBackgroundTranslate,
    scheduleViewportTranslate,
    translateNodeBatch,
    translateViewportNow,
  };
}
