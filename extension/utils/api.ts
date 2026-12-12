import type { WxtBrowser } from 'wxt/browser';
import {
  NATIVE_HOST_REQUEST_MESSAGE,
  REQUEST_MESSAGE,
  SETTINGS_STORAGE_KEY,
} from './constants';
import type {
  ActivateModelResponse,
  BackendOperationName,
  BackendResponse,
  CacheStatsResponse,
  HealthResponse,
  MarsSettings,
  ModelsResponse,
  NativeHostAction,
  NativeHostResponse,
  OllamaInferenceOptions,
  SerializedWorkerError,
  TranslateBatchResponse,
  TranslateItem,
  TranslationMode,
} from './types';

type StorageNamespace = WxtBrowser['storage'];

let cachedSyncRef: StorageNamespace['sync'] | null = null;
let cachedOnChangedRef: StorageNamespace['onChanged'] | null = null;
let cachedOptions: OllamaInferenceOptions | null = null;
let cacheEpoch = 0;

function getExtensionBrowser(): Partial<WxtBrowser> | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser;
}

export function invalidateOptionsCache(): void {
  cachedOptions = null;
  cacheEpoch += 1;
}

function ensureStorageListener(storage: Partial<StorageNamespace> | undefined): boolean {
  const onChanged = storage?.onChanged;
  if (typeof onChanged?.addListener !== 'function') {
    cachedOnChangedRef = null;
    return false;
  }

  if (cachedOnChangedRef !== onChanged) {
    cachedOnChangedRef = onChanged;
    invalidateOptionsCache();
    onChanged.addListener((changes, areaName) => {
      if (areaName !== 'sync') return;
      if (changes && !Object.prototype.hasOwnProperty.call(changes, SETTINGS_STORAGE_KEY)) return;
      invalidateOptionsCache();
    });
  }

  return true;
}

export function extractOllamaOptions(
  settings: Partial<MarsSettings> = {},
): OllamaInferenceOptions {
  const options: OllamaInferenceOptions = {};
  if (settings.numCtx != null) options.num_ctx = settings.numCtx;
  if (settings.numPredict != null) options.num_predict = settings.numPredict;
  if (settings.temperature != null) options.temperature = settings.temperature;
  if (settings.topP != null) options.top_p = settings.topP;
  if (settings.keepAlive != null) options.keep_alive = settings.keepAlive;
  return options;
}

export class MarsExtensionApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly data: unknown;

  constructor(error: Partial<SerializedWorkerError> = {}) {
    super(error?.message || 'Request backend gagal.');
    this.name = 'MarsExtensionApiError';
    this.code = error?.code || 'INTERNAL_ERROR';
    this.status = Number(error?.status || 0);
    this.data = error?.data ?? null;
  }
}

export async function workerRequest<T = unknown>(
  operation: BackendOperationName,
  payload?: unknown,
): Promise<T> {
  const runtime = getExtensionBrowser()?.runtime;
  if (!runtime?.sendMessage) {
    throw new MarsExtensionApiError({
      code: 'RUNTIME_UNAVAILABLE',
      message: 'Extension runtime tidak tersedia.',
      status: 0,
    });
  }

  const response = (await runtime.sendMessage({
    type: REQUEST_MESSAGE,
    operation,
    payload,
  })) as BackendResponse<T> | undefined;

  if (!response?.ok) {
    throw new MarsExtensionApiError(response?.error);
  }
  return response.data;
}

export async function getOllamaOptions(): Promise<OllamaInferenceOptions> {
  const storage = getExtensionBrowser()?.storage;
  const syncStorage = storage?.sync;
  if (!syncStorage || typeof syncStorage.get !== 'function') {
    return {};
  }

  const canCache = ensureStorageListener(storage);
  if (!canCache || cachedSyncRef !== syncStorage) {
    cachedSyncRef = canCache ? syncStorage : null;
    invalidateOptionsCache();
  }

  if (canCache && cachedOptions !== null) {
    return { ...cachedOptions };
  }

  const readEpoch = cacheEpoch;
  const data = (await syncStorage.get(SETTINGS_STORAGE_KEY)) as Record<string, unknown> | undefined;
  const settings = (data?.[SETTINGS_STORAGE_KEY] ?? {}) as Partial<MarsSettings>;
  const options = extractOllamaOptions(settings);

  if (
    canCache &&
    getExtensionBrowser()?.storage?.sync === syncStorage &&
    readEpoch === cacheEpoch
  ) {
    cachedOptions = options;
  }

  return { ...options };
}

export async function translateBatch(
  items: TranslateItem[],
  mode: TranslationMode | 'subtitle' = 'translate',
): Promise<TranslateBatchResponse> {
  const options = await getOllamaOptions();
  const body: {
    mode: TranslationMode | 'subtitle';
    items: TranslateItem[];
    options?: OllamaInferenceOptions;
  } = { mode, items };
  if (Object.keys(options).length > 0) {
    body.options = options;
  }
  return workerRequest<TranslateBatchResponse>('translate', body);
}

export function clearServerCache(): Promise<unknown> {
  return workerRequest('clearServerCache');
}

export function getHealth(): Promise<HealthResponse> {
  return workerRequest<HealthResponse>('health');
}

export function getModels(): Promise<ModelsResponse> {
  return workerRequest<ModelsResponse>('models');
}

export function getServerCacheStats(): Promise<CacheStatsResponse> {
  return workerRequest<CacheStatsResponse>('cacheStats');
}

export function setActiveModel(model: string): Promise<ActivateModelResponse> {
  return workerRequest<ActivateModelResponse>('activateModel', { model });
}

export async function nativeHostRequest(
  action: NativeHostAction,
): Promise<NativeHostResponse> {
  const runtime = getExtensionBrowser()?.runtime;
  if (!runtime?.sendMessage) {
    throw new MarsExtensionApiError({
      code: 'RUNTIME_UNAVAILABLE',
      message: 'Extension runtime tidak tersedia.',
      status: 0,
    });
  }

  const response = (await runtime.sendMessage({
    type: NATIVE_HOST_REQUEST_MESSAGE,
    action,
  })) as BackendResponse<NativeHostResponse> | undefined;

  if (!response?.ok) {
    throw new MarsExtensionApiError(response?.error);
  }
  return response.data;
}

export function getServerControlStatus(): Promise<NativeHostResponse> {
  return nativeHostRequest('status');
}

export function startLocalServer(): Promise<NativeHostResponse> {
  return nativeHostRequest('start');
}

export function stopLocalServer(): Promise<NativeHostResponse> {
  return nativeHostRequest('stop');
}

export const api = {
  MarsExtensionApiError,
  clearServerCache,
  getHealth,
  getModels,
  getServerCacheStats,
  getServerControlStatus,
  nativeHostRequest,
  setActiveModel,
  startLocalServer,
  stopLocalServer,
  translateBatch,
  workerRequest,
};
