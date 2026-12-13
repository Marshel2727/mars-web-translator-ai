import type { WxtBrowser } from 'wxt/browser';
import {
  NATIVE_HOST_REQUEST_MESSAGE,
  REQUEST_MESSAGE,
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
  SETTINGS_STORAGE_KEY,
  WS_PORT_NAME,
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
  SessionCacheContext,
  SessionCacheSnapshot,
  TranslateBatchResponse,
  TranslateItem,
  TranslateResultItem,
  TranslateStreamItemEvent,
  TranslateStreamOptions,
  TranslationMode,
} from './types';

type StorageNamespace = WxtBrowser['storage'];

interface StreamPortLike {
  name?: string;
  postMessage: (message: unknown) => void;
  disconnect?: () => void;
  onMessage: { addListener: (cb: (message: unknown) => void) => void };
  onDisconnect: { addListener: (cb: () => void) => void };
}

interface StreamPortFrame {
  event?: string;
  request_id?: string;
  id?: string;
  translated_text?: string;
  cached?: boolean;
  model?: string;
  translation_profile?: string;
  code?: string;
  message?: string;
  detail?: string;
  status?: number;
  data?: unknown;
}

interface PendingStreamHandler {
  onFrame: (frame: StreamPortFrame) => void;
  onDisconnect: () => void;
}

let cachedSyncRef: StorageNamespace['sync'] | null = null;
let cachedOnChangedRef: StorageNamespace['onChanged'] | null = null;
let cachedOptions: OllamaInferenceOptions | null = null;
let cacheEpoch = 0;

let activeStreamPort: StreamPortLike | null = null;
let cachedRuntimeRef: Partial<WxtBrowser['runtime']> | null = null;
let cachedConnectRef: unknown = null;
let streamRequestSeq = 0;
const pendingStreamRequests = new Map<string, PendingStreamHandler>();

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

export function resetStreamPortForTests(): void {
  if (activeStreamPort?.disconnect) {
    try {
      activeStreamPort.disconnect();
    } catch {
      // Abaikan error saat menutup port uji.
    }
  }
  activeStreamPort = null;
  cachedRuntimeRef = null;
  cachedConnectRef = null;
  pendingStreamRequests.clear();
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

function getOrCreateStreamPort(
  runtime: Partial<WxtBrowser['runtime']>,
): StreamPortLike {
  if (cachedRuntimeRef !== runtime || cachedConnectRef !== runtime.connect) {
    activeStreamPort = null;
    cachedRuntimeRef = runtime;
    cachedConnectRef = runtime.connect;
  }

  if (activeStreamPort) {
    return activeStreamPort;
  }

  const connectFn = runtime.connect as (connectInfo?: { name?: string }) => unknown;
  const port = connectFn.call(runtime, { name: WS_PORT_NAME }) as StreamPortLike;
  if (!port || typeof port.postMessage !== 'function') {
    throw new Error('Port stream tidak valid.');
  }

  port.onMessage?.addListener((rawFrame) => {
    const frame = rawFrame as StreamPortFrame | undefined;
    const reqId = typeof frame?.request_id === 'string' ? frame.request_id : '';
    if (!reqId) return;
    const handler = pendingStreamRequests.get(reqId);
    handler?.onFrame(frame as StreamPortFrame);
  });

  port.onDisconnect?.addListener(() => {
    if (activeStreamPort === port) {
      activeStreamPort = null;
    }
    const entries = Array.from(pendingStreamRequests.values());
    pendingStreamRequests.clear();
    for (const handler of entries) {
      handler.onDisconnect();
    }
  });

  activeStreamPort = port;
  return port;
}

async function fallbackTranslateBatchWithCallbacks(
  items: TranslateItem[],
  mode: TranslationMode | 'subtitle',
  options: TranslateStreamOptions,
): Promise<TranslateBatchResponse> {
  const response = await translateBatch(items, mode);
  if (options.signal?.aborted) {
    throw new MarsExtensionApiError({
      code: 'ABORTED',
      message: 'Permintaan dibatalkan.',
      status: 0,
    });
  }

  if (response.translation_profile && response.model) {
    options.onProfile?.(response.translation_profile, response.model);
  }
  for (const item of response.results ?? []) {
    options.onItem?.({
      id: item.id,
      translated_text: item.translated_text,
      cached: item.cached,
      model: response.model,
      translation_profile: response.translation_profile,
    });
  }
  return response;
}

export async function translateBatchStream(
  items: TranslateItem[],
  options: TranslateStreamOptions = {},
): Promise<TranslateBatchResponse> {
  if (options.signal?.aborted) {
    throw new MarsExtensionApiError({
      code: 'ABORTED',
      message: 'Permintaan dibatalkan.',
      status: 0,
    });
  }

  const mode = options.mode ?? 'translate';
  const ollamaOptions = await getOllamaOptions();

  if (options.signal?.aborted) {
    throw new MarsExtensionApiError({
      code: 'ABORTED',
      message: 'Permintaan dibatalkan.',
      status: 0,
    });
  }

  const runtime = getExtensionBrowser()?.runtime;
  if (typeof runtime?.connect !== 'function') {
    return fallbackTranslateBatchWithCallbacks(items, mode, options);
  }

  const requestId = `mars-stream-${Date.now()}-${++streamRequestSeq}`;
  const payload: {
    mode: TranslationMode | 'subtitle';
    items: TranslateItem[];
    options?: OllamaInferenceOptions;
    micro_batch_size?: number;
  } = { mode, items };
  if (Object.keys(ollamaOptions).length > 0) {
    payload.options = ollamaOptions;
  }
  if (options.microBatchSize != null) {
    payload.micro_batch_size = options.microBatchSize;
  }

  let port: StreamPortLike;
  const connectAndSend = (): StreamPortLike => {
    const candidatePort = getOrCreateStreamPort(runtime);
    candidatePort.postMessage({
      type: 'translate_stream',
      requestId,
      payload,
    });
    return candidatePort;
  };

  return new Promise<TranslateBatchResponse>((resolve, reject) => {
    let settled = false;
    let profileEmitted = false;
    let resolvedProfile: string | undefined;
    let resolvedModel: string | undefined;
    const results: TranslateResultItem[] = [];
    const seenIds = new Set<string>();

    const cleanup = (): void => {
      pendingStreamRequests.delete(requestId);
      if (options.signal && onAbort) {
        options.signal.removeEventListener('abort', onAbort);
      }
    };

    const settleResolve = (response: TranslateBatchResponse): void => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(response);
    };

    const settleReject = (error: unknown): void => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(error);
    };

    const emitProfileOnce = (profile?: string, model?: string): void => {
      if (profileEmitted || !profile || !model) return;
      profileEmitted = true;
      resolvedProfile = profile;
      resolvedModel = model;
      options.onProfile?.(profile, model);
    };

    const onAbort = (): void => {
      try {
        if (activeStreamPort === port) {
          port.postMessage({ type: 'cancel', requestId });
        }
      } catch {
        // Abaikan error saat mengirim cancel pada port yang sudah tertutup.
      }
      settleReject(
        new MarsExtensionApiError({
          code: 'ABORTED',
          message: 'Permintaan dibatalkan.',
          status: 0,
        }),
      );
    };

    pendingStreamRequests.set(requestId, {
      onFrame: (frame) => {
        if (settled) return;

        if (frame.event === 'translated_item') {
          emitProfileOnce(frame.translation_profile, frame.model);
          const id = String(frame.id ?? '');
          const translatedText = String(frame.translated_text ?? '');
          const itemEvent: TranslateStreamItemEvent = {
            id,
            translated_text: translatedText,
            cached: frame.cached,
            model: frame.model,
            translation_profile: frame.translation_profile,
          };
          if (!seenIds.has(id)) {
            seenIds.add(id);
            results.push({
              id,
              translated_text: translatedText,
              cached: frame.cached,
            });
          }
          options.onItem?.(itemEvent);
          return;
        }

        if (frame.event === 'batch_done') {
          emitProfileOnce(frame.translation_profile, frame.model);
          settleResolve({
            results,
            translation_profile: resolvedProfile ?? frame.translation_profile,
            model: resolvedModel ?? frame.model,
          });
          return;
        }

        if (frame.event === 'cancelled') {
          settleReject(
            new MarsExtensionApiError({
              code: 'ABORTED',
              message: 'Permintaan dibatalkan.',
              status: 0,
            }),
          );
          return;
        }

        if (frame.event === 'error') {
          settleReject(
            new MarsExtensionApiError({
              code: frame.code || 'INTERNAL_ERROR',
              message: frame.message || frame.detail || 'Request backend gagal.',
              status: Number(frame.status || 0),
              data: frame.data ?? null,
            }),
          );
        }
      },
      onDisconnect: () => {
        settleReject(
          new MarsExtensionApiError({
            code: 'PORT_DISCONNECTED',
            message: 'Koneksi stream ke service worker terputus.',
            status: 0,
          }),
        );
      },
    });

    if (options.signal) {
      options.signal.addEventListener('abort', onAbort, { once: true });
    }

    const hadExistingPort = activeStreamPort !== null;
    try {
      port = connectAndSend();
    } catch {
      activeStreamPort = null;
      if (hadExistingPort) {
        try {
          port = connectAndSend();
          return;
        } catch {
          activeStreamPort = null;
        }
      }
      cleanup();
      settled = true;
      fallbackTranslateBatchWithCallbacks(items, mode, options).then(resolve, reject);
    }
  });
}

export async function getSessionCacheSnapshot(): Promise<SessionCacheSnapshot> {
  const runtime = getExtensionBrowser()?.runtime;
  if (!runtime?.sendMessage) {
    return { context: null, entries: {} };
  }

  try {
    const response = (await runtime.sendMessage({
      type: SESSION_CACHE_GET_MESSAGE,
    })) as BackendResponse<SessionCacheSnapshot> | undefined;

    if (response?.ok && response.data) {
      return {
        context: response.data.context ?? null,
        entries: response.data.entries ?? {},
      };
    }
  } catch {
    // Abaikan error session cache agar tidak menghambat startup content script.
  }

  return { context: null, entries: {} };
}

export async function putSessionCacheEntries(
  context: SessionCacheContext | null,
  entries: Record<string, string>,
): Promise<void> {
  const runtime = getExtensionBrowser()?.runtime;
  if (!runtime?.sendMessage || !entries || Object.keys(entries).length === 0) {
    return;
  }

  try {
    await runtime.sendMessage({
      type: SESSION_CACHE_PUT_MESSAGE,
      context,
      entries,
    });
  } catch {
    // Best-effort sync ke service worker session cache.
  }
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
  getSessionCacheSnapshot,
  nativeHostRequest,
  putSessionCacheEntries,
  setActiveModel,
  startLocalServer,
  stopLocalServer,
  translateBatch,
  translateBatchStream,
  workerRequest,
};
