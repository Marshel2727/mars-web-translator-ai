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
const WS_LOOPBACK_AUTH_TIMEOUT_MS = 2000;
const WS_REQUEST_IDLE_TIMEOUT_MS = 30000;
const MAX_PERF_SAMPLES = 50;

export interface WsPerfSample {
  requestId: string;
  transport: 'ws' | 'http';
  ttftMs: number | null;
  totalMs: number;
  itemCount: number;
  cachedCount: number;
  status: 'done' | 'cancelled' | 'error' | 'timeout';
}

export interface WsPerfMetrics {
  wsConnectCount: number;
  lastWsHandshakeMs: number | null;
  totalWsHandshakeMs: number;
  wsRequestCount: number;
  httpFallbackCount: number;
  wsIdleTimeoutCount: number;
  recentSamples: WsPerfSample[];
}

const wsPerfMetrics: WsPerfMetrics = {
  wsConnectCount: 0,
  lastWsHandshakeMs: null,
  totalWsHandshakeMs: 0,
  wsRequestCount: 0,
  httpFallbackCount: 0,
  wsIdleTimeoutCount: 0,
  recentSamples: [],
};

function nowMs(): number {
  return typeof performance !== 'undefined' && typeof performance.now === 'function'
    ? performance.now()
    : Date.now();
}

function recordWsPerfSample(sample: WsPerfSample): void {
  wsPerfMetrics.recentSamples.push(sample);
  if (wsPerfMetrics.recentSamples.length > MAX_PERF_SAMPLES) {
    wsPerfMetrics.recentSamples.shift();
  }
  const g = globalThis as typeof globalThis & {
    __marsPerfMetrics?: { ws?: WsPerfMetrics; batches?: unknown };
  };
  g.__marsPerfMetrics = { ...(g.__marsPerfMetrics ?? {}), ws: wsPerfMetrics };
}

/**
 * Returns a read-only snapshot of lightweight WebSocket/HTTP transport timing metrics.
 */
export function getWsPerfMetrics(): WsPerfMetrics {
  return {
    ...wsPerfMetrics,
    recentSamples: wsPerfMetrics.recentSamples.map((sample) => ({ ...sample })),
  };
}

function isLoopbackUrl(rawUrl: string): boolean {
  try {
    const { hostname } = new URL(rawUrl);
    return hostname === '127.0.0.1' || hostname === 'localhost' || hostname === '::1' || hostname === '[::1]';
  } catch {
    return false;
  }
}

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
  idleTimer: ReturnType<typeof setTimeout> | null;
  startedAt: number;
  firstItemAt: number | null;
  itemCount: number;
  cachedCount: number;
  expectedCount: number;
}

function clearPendingIdleTimer(pending: PendingWsRequest): void {
  if (pending.idleTimer !== null) {
    clearTimeout(pending.idleTimer);
    pending.idleTimer = null;
  }
}

function armPendingIdleTimer(requestId: string, pending: PendingWsRequest): void {
  clearPendingIdleTimer(pending);
  pending.idleTimer = setTimeout(() => {
    pending.idleTimer = null;
    if (pendingWsRequests.get(requestId) !== pending) return;
    pendingWsRequests.delete(requestId);
    wsPerfMetrics.wsIdleTimeoutCount += 1;
    recordWsPerfSample({
      requestId,
      transport: 'ws',
      ttftMs: pending.firstItemAt !== null ? Math.round((pending.firstItemAt - pending.startedAt) * 100) / 100 : null,
      totalMs: Math.round((nowMs() - pending.startedAt) * 100) / 100,
      itemCount: pending.itemCount,
      cachedCount: pending.cachedCount,
      status: 'timeout',
    });
    if (wsSocket && wsAuthenticated && wsSocket.readyState === 1) {
      try {
        wsSocket.send(JSON.stringify({ action: 'cancel', request_id: requestId }));
      } catch {
        // Abaikan jika socket sudah terputus.
      }
    }
    pending.onError(
      new WorkerApiError(
        'WS_REQUEST_TIMEOUT',
        `Permintaan WebSocket melewati batas idle ${Math.round(WS_REQUEST_IDLE_TIMEOUT_MS / 1000)} detik.`,
        504,
      ),
    );
  }, WS_REQUEST_IDLE_TIMEOUT_MS);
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
  for (const pending of pendingWsRequests.values()) {
    clearPendingIdleTimer(pending);
  }
  pendingWsRequests.clear();
  knownStreamRequestIds.clear();
  wsPerfMetrics.wsConnectCount = 0;
  wsPerfMetrics.lastWsHandshakeMs = null;
  wsPerfMetrics.totalWsHandshakeMs = 0;
  wsPerfMetrics.wsRequestCount = 0;
  wsPerfMetrics.httpFallbackCount = 0;
  wsPerfMetrics.wsIdleTimeoutCount = 0;
  wsPerfMetrics.recentSamples = [];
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
      if (!pending.receivedAnyItem) {
        pending.receivedAnyItem = true;
        pending.firstItemAt = nowMs();
      }
      pending.itemCount += 1;
      if (frame.cached) {
        pending.cachedCount += 1;
      }
      armPendingIdleTimer(reqId, pending);
      pending.onItem(frame as WsTranslatedItemFrame);
    }
    return;
  }

  if (event === 'batch_done') {
    const pending = reqId ? pendingWsRequests.get(reqId) : undefined;
    if (pending) {
      pendingWsRequests.delete(reqId);
      clearPendingIdleTimer(pending);
      recordWsPerfSample({
        requestId: reqId,
        transport: 'ws',
        ttftMs: pending.firstItemAt !== null ? Math.round((pending.firstItemAt - pending.startedAt) * 100) / 100 : null,
        totalMs: Math.round((nowMs() - pending.startedAt) * 100) / 100,
        itemCount: pending.itemCount,
        cachedCount: pending.cachedCount,
        status: 'done',
      });
      pending.onDone(frame as WsBatchDoneFrame);
    }
    return;
  }

  if (event === 'cancelled') {
    const pending = reqId ? pendingWsRequests.get(reqId) : undefined;
    if (pending) {
      pendingWsRequests.delete(reqId);
      clearPendingIdleTimer(pending);
      recordWsPerfSample({
        requestId: reqId,
        transport: 'ws',
        ttftMs: pending.firstItemAt !== null ? Math.round((pending.firstItemAt - pending.startedAt) * 100) / 100 : null,
        totalMs: Math.round((nowMs() - pending.startedAt) * 100) / 100,
        itemCount: pending.itemCount,
        cachedCount: pending.cachedCount,
        status: 'cancelled',
      });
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
        clearPendingIdleTimer(pending);
        recordWsPerfSample({
          requestId: reqId,
          transport: 'ws',
          ttftMs: pending.firstItemAt !== null ? Math.round((pending.firstItemAt - pending.startedAt) * 100) / 100 : null,
          totalMs: Math.round((nowMs() - pending.startedAt) * 100) / 100,
          itemCount: pending.itemCount,
          cachedCount: pending.cachedCount,
          status: 'error',
        });
        pending.onError(err);
      }
    } else {
      const entries = Array.from(pendingWsRequests.values());
      pendingWsRequests.clear();
      for (const pending of entries) {
        clearPendingIdleTimer(pending);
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
    clearPendingIdleTimer(pending);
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
  const authTimeoutMs = isLoopbackUrl(baseUrl) ? WS_LOOPBACK_AUTH_TIMEOUT_MS : WS_AUTH_TIMEOUT_MS;
  const handshakeStartedAt = nowMs();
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
    }, authTimeoutMs);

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
          const handshakeMs = Math.round((nowMs() - handshakeStartedAt) * 100) / 100;
          wsPerfMetrics.wsConnectCount += 1;
          wsPerfMetrics.lastWsHandshakeMs = handshakeMs;
          wsPerfMetrics.totalWsHandshakeMs =
            Math.round((wsPerfMetrics.totalWsHandshakeMs + handshakeMs) * 100) / 100;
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
    clearPendingIdleTimer(pendingWs);
    recordWsPerfSample({
      requestId,
      transport: 'ws',
      ttftMs: pendingWs.firstItemAt !== null ? Math.round((pendingWs.firstItemAt - pendingWs.startedAt) * 100) / 100 : null,
      totalMs: Math.round((nowMs() - pendingWs.startedAt) * 100) / 100,
      itemCount: pendingWs.itemCount,
      cachedCount: pendingWs.cachedCount,
      status: 'cancelled',
    });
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
      const httpStartedAt = nowMs();
      wsPerfMetrics.httpFallbackCount += 1;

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
          recordWsPerfSample({
            requestId,
            transport: 'http',
            ttftMs: null,
            totalMs: Math.round((nowMs() - httpStartedAt) * 100) / 100,
            itemCount: 0,
            cachedCount: 0,
            status: 'cancelled',
          });
          return;
        }

        let cachedCount = 0;
        for (const result of response.results ?? []) {
          const isCached = Boolean(result.cached);
          if (isCached) cachedCount += 1;
          const originalText = itemsById.get(result.id) ?? '';
          const itemFrame: WsTranslatedItemFrame = {
            event: 'translated_item',
            request_id: requestId,
            id: result.id,
            original_text: originalText,
            translated_text: result.translated_text,
            cached: isCached,
            model: response.model,
            translation_profile: response.translation_profile,
          };
          maybeCacheItem(itemFrame);
          safePost(itemFrame);
        }

        const totalMs = Math.round((nowMs() - httpStartedAt) * 100) / 100;
        recordWsPerfSample({
          requestId,
          transport: 'http',
          ttftMs: totalMs,
          totalMs,
          itemCount: (response.results ?? []).length,
          cachedCount,
          status: 'done',
        });

        safePost({
          event: 'batch_done',
          request_id: requestId,
          model: response.model,
          translation_profile: response.translation_profile,
          count: items.length,
        });
      } catch (error) {
        const isCancelled =
          (error instanceof WorkerApiError && error.code === 'ABORTED') ||
          isRequestCancelled(requestId);
        recordWsPerfSample({
          requestId,
          transport: 'http',
          ttftMs: null,
          totalMs: Math.round((nowMs() - httpStartedAt) * 100) / 100,
          itemCount: 0,
          cachedCount: 0,
          status: isCancelled ? 'cancelled' : 'error',
        });
        if (isCancelled) {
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
      idleTimer: null,
      startedAt: nowMs(),
      firstItemAt: null,
      itemCount: 0,
      cachedCount: 0,
      expectedCount: items.length,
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
        clearPendingIdleTimer(pendingEntry);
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
    armPendingIdleTimer(requestId, pendingEntry);
    wsPerfMetrics.wsRequestCount += 1;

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
      clearPendingIdleTimer(pendingEntry);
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
