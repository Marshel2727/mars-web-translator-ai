import type {
  OllamaInferenceOptions,
  TranslateBatchResponse,
  TranslateItem,
  TranslationMode,
} from '../../utils/types';
import {
  abortActiveHttpRequest,
  clearRequestCancelled,
  isRequestCancelled,
  markRequestCancelled,
  requestBackend,
  trackActiveHttpRequest,
  untrackActiveHttpRequest,
  WorkerApiError,
} from './backend_http';
import { getConnectionConfig } from './connection_config';
import { serializeError } from './native_and_badge';
import { buildOptionsFingerprint, cacheTranslatedItemInSession } from './session_cache';

const WS_AUTH_TIMEOUT_MS = 5000;

export interface PortLike {
  name: string;
  postMessage: (message: unknown) => void;
  disconnect?: () => void;
  onMessage: { addListener: (cb: (message: unknown) => void) => void };
  onDisconnect: { addListener: (cb: () => void) => void };
}

interface StreamTranslatePayload {
  mode?: TranslationMode | 'subtitle';
  items?: TranslateItem[];
  options?: OllamaInferenceOptions;
  micro_batch_size?: number;
}

interface WsTranslatedItemFrame {
  event: 'translated_item';
  id: string;
  original_text?: string;
  translated_text: string;
  cached?: boolean;
  model?: string;
  translation_profile?: string;
  request_id?: string;
}

interface WsBatchDoneFrame {
  event: 'batch_done';
  request_id?: string;
  model?: string;
  translation_profile?: string;
  count?: number;
}

interface WsFrame {
  event?: string;
  request_id?: string;
  code?: string;
  detail?: string;
  message?: string;
  id?: string;
  original_text?: string;
  translated_text?: string;
  cached?: boolean;
  model?: string;
  translation_profile?: string;
  count?: number;
}

interface PendingWsRequest {
  port?: PortLike;
  onItem: (data: WsTranslatedItemFrame) => void;
  onDone: (data: WsBatchDoneFrame) => void;
  onError: (err: WorkerApiError) => void;
  onCancelled: () => void;
  receivedAnyItem: boolean;
}

let wsSocket: WebSocket | null = null;
let wsBaseUrl: string | null = null;
let wsToken: string | null = null;
let wsAuthenticated = false;
let wsConnectPromise: Promise<WebSocket> | null = null;
let wsRejectPendingConnect: ((error: WorkerApiError) => void) | null = null;
let wsConnectionGeneration = 0;
const pendingWsRequests = new Map<string, PendingWsRequest>();
const knownStreamRequestIds = new Set<string>();

function resetWsConnection(closeReason = 'Reset WebSocket', rejectPending = true): void {
  wsConnectionGeneration += 1;
  const socketToClose = wsSocket;
  const rejectConnect = wsRejectPendingConnect;
  wsSocket = null;
  wsBaseUrl = null;
  wsToken = null;
  wsAuthenticated = false;
  wsConnectPromise = null;
  wsRejectPendingConnect = null;

  if (socketToClose) {
    try {
      socketToClose.close(1000, closeReason);
    } catch {
      // Abaikan error saat menutup socket lama.
    }
  }

  if (rejectPending) {
    if (rejectConnect) {
      rejectConnect(new WorkerApiError('WS_CLOSED', closeReason, 0));
    }
    rejectAllPendingWsRequests(new WorkerApiError('WS_CLOSED', closeReason, 0));
  }
}

/**
 * Resets persistent WebSocket connection and pending stream requests for tests.
 */
export function resetWsStateForTests(): void {
  resetWsConnection('Test reset', false);
  pendingWsRequests.clear();
  knownStreamRequestIds.clear();
}

function handleWsMessage(rawData: unknown): void {
  let frame: WsFrame;
  try {
    frame = JSON.parse(String(rawData ?? '')) as WsFrame;
  } catch {
    return;
  }
  if (!frame || typeof frame !== 'object') return;

  const event = frame.event;
  const reqId = typeof frame.request_id === 'string' ? frame.request_id : '';

  if (event === 'translated_item') {
    const pending = reqId ? pendingWsRequests.get(reqId) : undefined;
    if (pending) {
      pending.receivedAnyItem = true;
      pending.onItem(frame as WsTranslatedItemFrame);
    }
    return;
  }

  if (event === 'batch_done') {
    const pending = reqId ? pendingWsRequests.get(reqId) : undefined;
    if (pending) {
      pendingWsRequests.delete(reqId);
      pending.onDone(frame as WsBatchDoneFrame);
    }
    return;
  }

  if (event === 'cancelled') {
    const pending = reqId ? pendingWsRequests.get(reqId) : undefined;
    if (pending) {
      pendingWsRequests.delete(reqId);
      pending.onCancelled();
    }
    return;
  }

  if (event === 'error') {
    const err = new WorkerApiError(
      frame.code || 'WS_ERROR',
      frame.detail || frame.message || 'Terjadi kesalahan pada WebSocket.',
      0,
      frame,
    );
    if (reqId) {
      const pending = pendingWsRequests.get(reqId);
      if (pending) {
        pendingWsRequests.delete(reqId);
        pending.onError(err);
      }
    } else {
      const entries = Array.from(pendingWsRequests.values());
      pendingWsRequests.clear();
      for (const pending of entries) {
        pending.onError(err);
      }
    }
  }
}

function rejectAllPendingWsRequests(error: WorkerApiError): void {
  if (pendingWsRequests.size === 0) return;
  const entries = Array.from(pendingWsRequests.values());
  pendingWsRequests.clear();
  for (const pending of entries) {
    pending.onError(error);
  }
}

async function ensureAuthenticatedWs(): Promise<WebSocket> {
  if (typeof globalThis.WebSocket !== 'function') {
    throw new WorkerApiError('WS_UNAVAILABLE', 'WebSocket tidak tersedia.', 0);
  }

  const { baseUrl, token } = await getConnectionConfig();
  if (
    wsSocket &&
    wsAuthenticated &&
    wsSocket.readyState === 1 &&
    wsBaseUrl === baseUrl &&
    wsToken === token
  ) {
    return wsSocket;
  }

  if (
    (wsSocket || wsConnectPromise) &&
    (wsBaseUrl !== baseUrl || wsToken !== token || (wsSocket && wsSocket.readyState > 1))
  ) {
    resetWsConnection('Reconnecting WebSocket');
  }

  if (wsConnectPromise && wsBaseUrl === baseUrl && wsToken === token) {
    return wsConnectPromise;
  }

  const wsUrl = `${baseUrl.replace(/^http(s?):\/\//i, 'ws$1://')}/api/v1/ws/translate`;
  const generation = ++wsConnectionGeneration;
  wsBaseUrl = baseUrl;
  wsToken = token;
  wsAuthenticated = false;

  wsConnectPromise = new Promise<WebSocket>((resolve, reject) => {
    let settled = false;
    let socket: WebSocket;
    try {
      socket = new globalThis.WebSocket(wsUrl);
    } catch (err) {
      wsSocket = null;
      wsBaseUrl = null;
      wsToken = null;
      wsAuthenticated = false;
      wsConnectPromise = null;
      wsRejectPendingConnect = null;
      reject(
        new WorkerApiError(
          'WS_ERROR',
          err instanceof Error ? err.message : 'Gagal membuka koneksi WebSocket.',
          0,
        ),
      );
      return;
    }

    wsSocket = socket;

    const authTimer = setTimeout(() => {
      if (settled || generation !== wsConnectionGeneration) return;
      settled = true;
      wsRejectPendingConnect = null;
      resetWsConnection('WS auth timeout', false);
      reject(new WorkerApiError('WS_AUTH_TIMEOUT', 'Autentikasi WebSocket timeout.', 504));
      rejectAllPendingWsRequests(new WorkerApiError('WS_AUTH_TIMEOUT', 'Autentikasi WebSocket timeout.', 504));
    }, WS_AUTH_TIMEOUT_MS);

    const failConnect = (error: WorkerApiError): void => {
      if (settled) return;
      settled = true;
      clearTimeout(authTimer);
      if (generation === wsConnectionGeneration) {
        wsSocket = null;
        wsAuthenticated = false;
        wsConnectPromise = null;
        wsRejectPendingConnect = null;
      }
      reject(error);
    };

    wsRejectPendingConnect = failConnect;

    socket.onopen = () => {
      if (generation !== wsConnectionGeneration) return;
      try {
        socket.send(JSON.stringify({ action: 'auth', token }));
      } catch {
        failConnect(new WorkerApiError('WS_ERROR', 'Gagal mengirim autentikasi WebSocket.', 0));
      }
    };

    socket.onmessage = (event: MessageEvent) => {
      if (generation !== wsConnectionGeneration) return;
      if (!wsAuthenticated) {
        let authFrame: WsFrame;
        try {
          authFrame = JSON.parse(String(event.data ?? '')) as WsFrame;
        } catch {
          return;
        }
        if (authFrame.event === 'authenticated') {
          settled = true;
          clearTimeout(authTimer);
          wsAuthenticated = true;
          wsConnectPromise = null;
          wsRejectPendingConnect = null;
          resolve(socket);
          return;
        }
        if (authFrame.event === 'error') {
          const authErr = new WorkerApiError(
            authFrame.code || 'AUTH_INVALID',
            authFrame.detail || authFrame.message || 'Autentikasi WebSocket gagal.',
            401,
            authFrame,
          );
          try {
            socket.close(4401, 'Auth failed');
          } catch {
            // Abaikan error close.
          }
          failConnect(authErr);
          return;
        }
        return;
      }

      handleWsMessage(event.data);
    };

    socket.onerror = () => {
      if (generation !== wsConnectionGeneration) return;
      if (!wsAuthenticated) {
        try {
          socket.close();
        } catch {
          // Abaikan error close.
        }
        failConnect(new WorkerApiError('WS_ERROR', 'Koneksi WebSocket gagal.', 0));
      }
    };

    socket.onclose = () => {
      if (generation !== wsConnectionGeneration) return;
      clearTimeout(authTimer);
      const wasAuthenticated = wsAuthenticated;
      wsSocket = null;
      wsAuthenticated = false;
      wsConnectPromise = null;
      wsRejectPendingConnect = null;

      if (!wasAuthenticated && !settled) {
        settled = true;
        reject(new WorkerApiError('WS_CLOSED', 'Koneksi WebSocket ditutup sebelum autentikasi.', 0));
      }
      rejectAllPendingWsRequests(
        new WorkerApiError('WS_CLOSED', 'Koneksi WebSocket terputus.', 0),
      );
    };
  });

  return wsConnectPromise;
}

/**
 * Cancels an active WebSocket or HTTP fallback translation request by ID.
 */
export function cancelActiveRequest(requestId: string): void {
  if (!requestId) return;
  const pendingWs = pendingWsRequests.get(requestId);
  if (knownStreamRequestIds.has(requestId) || pendingWs) {
    markRequestCancelled(requestId);
  }

  if (pendingWs) {
    pendingWsRequests.delete(requestId);
    if (wsSocket && wsAuthenticated && wsSocket.readyState === 1) {
      try {
        wsSocket.send(JSON.stringify({ action: 'cancel', request_id: requestId }));
      } catch {
        // Abaikan jika socket sudah terputus.
      }
    }
    pendingWs.onCancelled();
  }

  abortActiveHttpRequest(requestId);
}

/**
 * Attaches message and disconnect listeners to a content-script translation stream port.
 */
export function handleStreamPort(port: PortLike): void {
  let portDisconnected = false;
  const portRequestIds = new Set<string>();

  const safePost = (msg: unknown): void => {
    if (portDisconnected) return;
    try {
      port.postMessage(msg);
    } catch {
      portDisconnected = true;
    }
  };

  const cleanupRequest = (requestId: string): void => {
    portRequestIds.delete(requestId);
    knownStreamRequestIds.delete(requestId);
    clearRequestCancelled(requestId);
    untrackActiveHttpRequest(requestId);
  };

  const startStreamTranslate = async (
    requestId: string,
    payload: StreamTranslatePayload,
  ): Promise<void> => {
    const mode = payload.mode ?? 'translate';
    const items = Array.isArray(payload.items) ? payload.items : [];
    const options = payload.options;
    const microBatchSize = payload.micro_batch_size;
    const reqOptionsFingerprint = buildOptionsFingerprint(options);
    const itemsById = new Map<string, string>(items.map((item) => [item.id, item.text]));

    const maybeCacheItem = (
      item: {
        id: string;
        original_text?: string;
        translated_text: string;
        model?: string;
        translation_profile?: string;
      },
    ): void => {
      if (mode !== 'translate') return;
      if (!item.translation_profile || !item.model) return;
      const originalText = item.original_text ?? itemsById.get(item.id) ?? '';
      cacheTranslatedItemInSession(
        {
          translationProfile: item.translation_profile,
          model: item.model,
          optionsFingerprint: reqOptionsFingerprint,
        },
        originalText,
        item.translated_text,
      );
    };

    const runHttpFallback = async (): Promise<void> => {
      if (isRequestCancelled(requestId) || portDisconnected) {
        if (!portDisconnected) {
          safePost({ event: 'cancelled', request_id: requestId });
        }
        cleanupRequest(requestId);
        return;
      }

      const abortController = new AbortController();
      trackActiveHttpRequest(requestId, abortController);

      try {
        const body: {
          mode: TranslationMode | 'subtitle';
          items: TranslateItem[];
          options?: OllamaInferenceOptions;
        } = { mode, items };
        if (options && Object.keys(options).length > 0) {
          body.options = options;
        }

        const response = await requestBackend<TranslateBatchResponse>(
          'translate',
          body,
          abortController.signal,
        );

        if (isRequestCancelled(requestId) || portDisconnected) {
          if (!portDisconnected) {
            safePost({ event: 'cancelled', request_id: requestId });
          }
          return;
        }

        for (const result of response.results ?? []) {
          const originalText = itemsById.get(result.id) ?? '';
          const itemFrame: WsTranslatedItemFrame = {
            event: 'translated_item',
            request_id: requestId,
            id: result.id,
            original_text: originalText,
            translated_text: result.translated_text,
            cached: Boolean(result.cached),
            model: response.model,
            translation_profile: response.translation_profile,
          };
          maybeCacheItem(itemFrame);
          safePost(itemFrame);
        }

        safePost({
          event: 'batch_done',
          request_id: requestId,
          model: response.model,
          translation_profile: response.translation_profile,
          count: items.length,
        });
      } catch (error) {
        if (
          (error instanceof WorkerApiError && error.code === 'ABORTED') ||
          isRequestCancelled(requestId)
        ) {
          safePost({ event: 'cancelled', request_id: requestId });
        } else {
          safePost({
            event: 'error',
            request_id: requestId,
            ...serializeError(error),
          });
        }
      } finally {
        cleanupRequest(requestId);
      }
    };

    if (typeof globalThis.WebSocket !== 'function') {
      await runHttpFallback();
      return;
    }

    let socket: WebSocket;
    try {
      socket = await ensureAuthenticatedWs();
    } catch {
      if (isRequestCancelled(requestId) || portDisconnected) {
        if (!portDisconnected) {
          safePost({ event: 'cancelled', request_id: requestId });
        }
        cleanupRequest(requestId);
        return;
      }
      await runHttpFallback();
      return;
    }

    if (isRequestCancelled(requestId) || portDisconnected) {
      if (!portDisconnected) {
        safePost({ event: 'cancelled', request_id: requestId });
      }
      cleanupRequest(requestId);
      return;
    }

    const pendingEntry: PendingWsRequest = {
      port,
      receivedAnyItem: false,
      onItem: (data) => {
        maybeCacheItem(data);
        safePost(data);
      },
      onDone: (data) => {
        safePost(data);
        cleanupRequest(requestId);
      },
      onCancelled: () => {
        safePost({ event: 'cancelled', request_id: requestId });
        cleanupRequest(requestId);
      },
      onError: (err) => {
        const canFallback =
          !pendingEntry.receivedAnyItem &&
          !isRequestCancelled(requestId) &&
          !portDisconnected &&
          (err.code === 'WS_CLOSED' || err.code === 'WS_ERROR');
        if (canFallback) {
          void runHttpFallback();
          return;
        }
        safePost({
          event: 'error',
          request_id: requestId,
          ...serializeError(err),
        });
        cleanupRequest(requestId);
      },
    };

    pendingWsRequests.set(requestId, pendingEntry);

    try {
      const wsFrame: Record<string, unknown> = {
        action: 'translate',
        request_id: requestId,
        mode,
        items,
      };
      if (options && Object.keys(options).length > 0) {
        wsFrame.options = options;
      }
      if (microBatchSize != null) {
        wsFrame.micro_batch_size = microBatchSize;
      }
      socket.send(JSON.stringify(wsFrame));
    } catch {
      pendingWsRequests.delete(requestId);
      await runHttpFallback();
    }
  };

  port.onMessage.addListener((rawMessage) => {
    const msg = rawMessage as
      | {
          type?: string;
          requestId?: string;
          payload?: StreamTranslatePayload;
        }
      | undefined;
    if (!msg || typeof msg.requestId !== 'string' || !msg.requestId) return;

    if (msg.type === 'cancel') {
      cancelActiveRequest(msg.requestId);
      return;
    }

    if (msg.type === 'translate_stream') {
      portRequestIds.add(msg.requestId);
      knownStreamRequestIds.add(msg.requestId);
      clearRequestCancelled(msg.requestId);
      void startStreamTranslate(msg.requestId, msg.payload ?? {});
    }
  });

  port.onDisconnect.addListener(() => {
    portDisconnected = true;
    for (const reqId of Array.from(portRequestIds)) {
      cancelActiveRequest(reqId);
    }
    portRequestIds.clear();
  });
}
