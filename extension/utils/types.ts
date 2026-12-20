export type TranslationMode = 'translate' | 'explain';

export type BackendOperationName =
  | 'translate'
  | 'health'
  | 'models'
  | 'activateModel'
  | 'cacheStats'
  | 'clearServerCache';

export type BadgeState = 'active' | 'paused' | 'idle' | '';

export type PresetKey = 'subtitle' | 'balanced' | 'quality';

export interface MarsSettings {
  apiBaseUrl: string;
  maxBatchSize: number;
  autoTranslate: boolean;
  disabledHosts: string[];
  selectedModel: string;
  numCtx: number;
  numPredict: number;
  temperature: number;
  topP: number;
  keepAlive: string;
}

export interface OllamaInferenceOptions {
  num_ctx?: number;
  num_predict?: number;
  temperature?: number;
  top_p?: number;
  keep_alive?: string;
}

export interface TranslateItem {
  id: string;
  text: string;
}

export interface TranslateResultItem {
  id: string;
  translated_text: string;
  cached?: boolean;
}

export interface TranslateBatchResponse {
  results: TranslateResultItem[];
  translation_profile?: string;
  model?: string;
  [key: string]: unknown;
}

export interface SessionCacheContext {
  translationProfile: string;
  model: string;
  optionsFingerprint: string;
}

export interface SessionCacheSnapshot {
  context: SessionCacheContext | null;
  entries: Record<string, string>;
}

export interface TranslateStreamItemEvent {
  id: string;
  translated_text: string;
  cached?: boolean;
  model?: string;
  translation_profile?: string;
}

export interface TranslateStreamOptions {
  mode?: TranslationMode | 'subtitle';
  microBatchSize?: number;
  signal?: AbortSignal;
  onItem?: (item: TranslateStreamItemEvent) => void;
  onProfile?: (profile: string, model: string) => void;
}

export interface HealthActiveModelInfo {
  name?: string;
  vram_bytes?: number;
  gpu_percent?: number;
  [key: string]: unknown;
}

export interface HealthResponse {
  status: string;
  message?: string;
  active_model?: HealthActiveModelInfo;
  ollama?: {
    detail?: string;
    [key: string]: unknown;
  };
  [key: string]: unknown;
}

export interface ModelsResponse {
  models: string[];
  active_model?: string;
  [key: string]: unknown;
}

export interface ActivateModelResponse {
  active_model: string;
  [key: string]: unknown;
}

export interface CacheStatsResponse {
  total_entries?: number;
  [key: string]: unknown;
}

export interface SerializedWorkerError {
  code: string;
  message: string;
  status: number;
  data: unknown;
}

export type BackendResponse<T = unknown> =
  | { ok: true; data: T }
  | { ok: false; error: SerializedWorkerError };

export interface VideoSubtitleTrackInfo {
  lang: string;
  kind: string;
  label: string;
  src: string;
  isTranslated: boolean;
  format: string;
}

export interface VideoSubtitleInfo {
  platform: string;
  videoCount: number;
  subtitleDetected: boolean;
  subtitleFormat: string | null;
  subtitleLoadMethod: string | null;
  subtitleStatus: string;
  tracks: VideoSubtitleTrackInfo[];
  interceptorPresent: boolean;
  subtitleEnabled?: boolean;
  isVideoPage?: boolean;
  detected?: boolean;
  type?: string;
}

export interface LanguageDetectionResult {
  language: 'id' | 'en' | 'unknown';
  confidence: number;
}

export interface BlockedPathRule {
  host: string;
  pathPrefix: string;
}

export type NativeHostAction = 'status' | 'start' | 'stop';

export type NativeHostStatus = 'running' | 'starting' | 'stopping' | 'stopped' | 'error';

export type NativeHostPhase =
  | 'starting_ollama'
  | 'loading_model'
  | 'starting_backend'
  | 'unloading_model'
  | 'stopping_backend'
  | 'stopping_ollama'
  | string
  | null;

export interface NativeHostResponse {
  ok: boolean;
  status: NativeHostStatus;
  phase: NativeHostPhase;
  backend_pid: number | null;
  ollama_pid: number | null;
  message: string;
}
