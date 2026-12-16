import type { WxtBrowser } from 'wxt/browser';
import { REQUEST_MESSAGE, SETTINGS_STORAGE_KEY } from '../constants';
import type {
  BackendOperationName,
  BackendResponse,
  MarsSettings,
  OllamaInferenceOptions,
  SerializedWorkerError,
} from '../types';

type StorageNamespace = WxtBrowser['storage'];

let cachedSyncRef: StorageNamespace['sync'] | null = null;
let cachedOnChangedRef: StorageNamespace['onChanged'] | null = null;
let cachedOptions: OllamaInferenceOptions | null = null;
let cacheEpoch = 0;

/**
 * Resolves the active WebExtension browser namespace (`chrome` or `browser`).
 */
export function getExtensionBrowser(): Partial<WxtBrowser> | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser;
}

/**
 * Invalidates cached Ollama inference options loaded from `storage.sync`.
 */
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

/**
 * Extracts Ollama inference parameters from user settings.
 */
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

/**
 * Structured error returned to UI/content callers from service worker RPC calls.
 */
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

/**
 * Sends an allowlisted backend operation request to the background service worker.
 */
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

/**
 * Reads and caches Ollama inference options from `storage.sync`.
 */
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
