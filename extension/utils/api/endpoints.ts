import {
  NATIVE_HOST_REQUEST_MESSAGE,
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
} from '../constants';
import type {
  ActivateModelResponse,
  BackendResponse,
  CacheStatsResponse,
  HealthResponse,
  ModelsResponse,
  NativeHostAction,
  NativeHostResponse,
  OllamaInferenceOptions,
  SessionCacheContext,
  SessionCacheSnapshot,
  TranslateBatchResponse,
  TranslateItem,
  TranslationMode,
} from '../types';
import {
  getExtensionBrowser,
  getOllamaOptions,
  MarsExtensionApiError,
  workerRequest,
} from './rpc_client';

/**
 * Translates a batch of items via HTTP through the background service worker.
 */
export async function translateBatch(
  items: TranslateItem[],
  mode: TranslationMode | 'subtitle' = 'translate',
  signal?: AbortSignal,
): Promise<TranslateBatchResponse> {
  if (signal?.aborted) {
    throw new MarsExtensionApiError({
      code: 'ABORTED',
      message: 'Permintaan dibatalkan.',
      status: 0,
    });
  }
  const options = await getOllamaOptions();
  if (signal?.aborted) {
    throw new MarsExtensionApiError({
      code: 'ABORTED',
      message: 'Permintaan dibatalkan.',
      status: 0,
    });
  }
  const body: {
    mode: TranslationMode | 'subtitle';
    items: TranslateItem[];
    options?: OllamaInferenceOptions;
  } = { mode, items };
  if (Object.keys(options).length > 0) {
    body.options = options;
  }
  return workerRequest<TranslateBatchResponse>('translate', body, signal ? { signal } : undefined);
}

/**
 * Fetches the current L1.5 session cache snapshot from the service worker.
 */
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

/**
 * Pushes translated session cache entries to the service worker (best-effort).
 */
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

/**
 * Clears the backend SQLite translation cache.
 */
export function clearServerCache(): Promise<unknown> {
  return workerRequest('clearServerCache');
}

/**
 * Fetches backend health and active GPU/model status.
 */
export function getHealth(): Promise<HealthResponse> {
  return workerRequest<HealthResponse>('health');
}

/**
 * Lists available Ollama models and the currently active model.
 */
export function getModels(): Promise<ModelsResponse> {
  return workerRequest<ModelsResponse>('models');
}

/**
 * Fetches backend cache entry statistics.
 */
export function getServerCacheStats(): Promise<CacheStatsResponse> {
  return workerRequest<CacheStatsResponse>('cacheStats');
}

/**
 * Switches the active translation model on the backend.
 */
export function setActiveModel(model: string): Promise<ActivateModelResponse> {
  return workerRequest<ActivateModelResponse>('activateModel', { model });
}

/**
 * Sends a lifecycle control action to the local native messaging host via service worker.
 */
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

/**
 * Queries the local server lifecycle status via native messaging.
 */
export function getServerControlStatus(): Promise<NativeHostResponse> {
  return nativeHostRequest('status');
}

/**
 * Starts the local Ollama + FastAPI backend via native messaging.
 */
export function startLocalServer(): Promise<NativeHostResponse> {
  return nativeHostRequest('start');
}

/**
 * Stops the local Ollama + FastAPI backend via native messaging.
 */
export function stopLocalServer(): Promise<NativeHostResponse> {
  return nativeHostRequest('stop');
}
