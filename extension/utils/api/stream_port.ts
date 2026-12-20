import type { WxtBrowser } from 'wxt/browser';
import { WS_PORT_NAME } from '../constants';
import type {
  OllamaInferenceOptions,
  TranslateBatchResponse,
  TranslateItem,
  TranslateResultItem,
  TranslateStreamItemEvent,
  TranslateStreamOptions,
  TranslationMode,
} from '../types';
import { translateBatch } from './endpoints';
import { getExtensionBrowser, getOllamaOptions, MarsExtensionApiError } from './rpc_client';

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
  port: StreamPortLike | null;
  onFrame: (frame: StreamPortFrame) => void;
  onDisconnect: () => void;
}

let activeStreamPort: StreamPortLike | null = null;
let cachedRuntimeRef: Partial<WxtBrowser['runtime']> | null = null;
let cachedConnectRef: unknown = null;
let streamRequestSeq = 0;
const pendingStreamRequests = new Map<string, PendingStreamHandler>();

/**
 * Disconnects and clears the cached stream port state for test isolation.
 */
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
    const matchingEntries: Array<[string, PendingStreamHandler]> = [];
    for (const [reqId, handler] of pendingStreamRequests.entries()) {
      if (handler.port === port) {
        matchingEntries.push([reqId, handler]);
      }
    }
    for (const [reqId, handler] of matchingEntries) {
      pendingStreamRequests.delete(reqId);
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
  const response = await translateBatch(items, mode, options.signal);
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

/**
 * Streams item translations over a persistent runtime port, falling back to batch HTTP if unavailable.
 */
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
  const connectAndSend = (handler: PendingStreamHandler): StreamPortLike => {
    const candidatePort = getOrCreateStreamPort(runtime);
    handler.port = candidatePort;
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

    const pendingHandler: PendingStreamHandler = {
      port: null,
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
    };
    pendingStreamRequests.set(requestId, pendingHandler);

    if (options.signal) {
      options.signal.addEventListener('abort', onAbort, { once: true });
    }

    const hadExistingPort = activeStreamPort !== null;
    try {
      port = connectAndSend(pendingHandler);
    } catch {
      activeStreamPort = null;
      if (hadExistingPort) {
        try {
          port = connectAndSend(pendingHandler);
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
