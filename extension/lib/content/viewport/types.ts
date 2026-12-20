import type {
  TranslateBatchResponse,
  TranslateItem,
  TranslateStreamOptions,
  TranslationMode,
} from '~/utils/types';
import type { DomScanner } from '../dom_scanner';
import type { CacheContext, TextReplacer } from '../text_replacer';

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
    signal?: AbortSignal,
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

export type QueueType = 'priority' | 'background';

export interface SavedTextEntry {
  node: Text;
  originalText: string;
}

export interface BatchExecutionContext {
  signal?: AbortSignal;
  microBatchSize?: number;
  appliedNodes?: Set<Text>;
}
