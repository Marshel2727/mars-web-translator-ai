import { OPERATIONS, type BackendOperationSpec } from '../../utils/constants';
import type { BackendOperationName } from '../../utils/types';
import { getConnectionConfig } from './connection_config';
import { clearSessionCacheState } from './session_cache';

/**
 * Structured error thrown by service worker backend, WebSocket, and native host operations.
 */
export class WorkerApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly data: unknown;

  constructor(code: string, message: string, status = 0, data: unknown = null) {
    super(message);
    this.name = 'WorkerApiError';
    this.code = code;
    this.status = status;
    this.data = data;
  }
}

const activeHttpRequests = new Map<string, AbortController>();
const cancelledRequestIds = new Set<string>();

function formatBackendErrorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') {
    const trimmed = detail.trim();
    return trimmed || fallback;
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((entry) => {
        if (typeof entry === 'string') return entry.trim();
        if (!entry || typeof entry !== 'object') return '';
        const item = entry as { loc?: unknown; msg?: unknown; message?: unknown };
        const msg =
          typeof item.msg === 'string'
            ? item.msg.trim()
            : typeof item.message === 'string'
              ? item.message.trim()
              : '';
        const loc = Array.isArray(item.loc)
          ? item.loc
              .map((segment) => String(segment ?? '').trim())
              .filter(Boolean)
              .join('.')
          : '';
        if (loc && msg) return `${loc}: ${msg}`;
        return msg || loc;
      })
      .filter(Boolean);
    if (parts.length > 0) {
      return parts.join('; ');
    }
  } else if (detail && typeof detail === 'object') {
    const obj = detail as { msg?: unknown; message?: unknown; detail?: unknown };
    const candidate = obj.message ?? obj.msg ?? obj.detail;
    if (typeof candidate === 'string' && candidate.trim()) {
      return candidate.trim();
    }
  }
  return fallback;
}

/**
 * Marks a stream/HTTP request ID as cancelled.
 */
export function markRequestCancelled(requestId: string): void {
  cancelledRequestIds.add(requestId);
}

/**
 * Clears the cancelled marker for a request ID.
 */
export function clearRequestCancelled(requestId: string): void {
  cancelledRequestIds.delete(requestId);
}

/**
 * Returns whether a request ID has been marked cancelled.
 */
export function isRequestCancelled(requestId: string): boolean {
  return cancelledRequestIds.has(requestId);
}

/**
 * Registers an active HTTP fallback AbortController for cancellation tracking.
 */
export function trackActiveHttpRequest(requestId: string, controller: AbortController): void {
  activeHttpRequests.set(requestId, controller);
}

/**
 * Removes an active HTTP request controller from tracking.
 */
export function untrackActiveHttpRequest(requestId: string): void {
  activeHttpRequests.delete(requestId);
}

/**
 * Aborts an in-flight HTTP request for the given request ID, if present.
 */
export function abortActiveHttpRequest(requestId: string): void {
  const httpController = activeHttpRequests.get(requestId);
  if (httpController) {
    activeHttpRequests.delete(requestId);
    httpController.abort();
  }
}

/**
 * Aborts and clears all active HTTP requests and cancelled request IDs for test resets.
 */
export function resetHttpRequestsForTests(): void {
  for (const controller of activeHttpRequests.values()) {
    try {
      controller.abort();
    } catch {
      // Abaikan abort error saat reset test.
    }
  }
  activeHttpRequests.clear();
  cancelledRequestIds.clear();
}

/**
 * Dispatches an allowlisted HTTP request to the local FastAPI backend with auth and timeout.
 */
export async function requestBackend<T = unknown>(
  operationName: BackendOperationName | string,
  payload?: unknown,
  externalSignal?: AbortSignal,
): Promise<T> {
  const operation = (OPERATIONS as Record<string, BackendOperationSpec | undefined>)[operationName];
  if (!operation) {
    throw new WorkerApiError('OPERATION_FORBIDDEN', 'Operasi backend tidak diizinkan.');
  }

  if (externalSignal?.aborted) {
    throw new WorkerApiError('ABORTED', 'Permintaan dibatalkan.', 0);
  }

  const { baseUrl, token } = await getConnectionConfig();
  if (externalSignal?.aborted) {
    throw new WorkerApiError('ABORTED', 'Permintaan dibatalkan.', 0);
  }

  const controller = new AbortController();
  let abortedExternally = false;
  let timedOut = false;

  const onExternalAbort = (): void => {
    abortedExternally = true;
    controller.abort();
  };
  if (externalSignal) {
    externalSignal.addEventListener('abort', onExternalAbort, { once: true });
  }

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, operation.timeoutMs);

  try {
    const headers: Record<string, string> = { 'X-Mars-Token': token };
    const options: RequestInit = {
      method: operation.method,
      headers,
      signal: controller.signal,
    };
    if (payload !== undefined && operation.method !== 'GET') {
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(payload);
    }

    const response = await fetch(`${baseUrl}${operation.path}`, options);
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      throw new WorkerApiError(
        typeof data?.code === 'string' && data.code ? data.code : `HTTP_${response.status}`,
        formatBackendErrorDetail(data?.detail, `Backend mengembalikan HTTP ${response.status}.`),
        response.status,
        data,
      );
    }

    if (operationName === 'clearServerCache' || operationName === 'activateModel') {
      clearSessionCacheState(true);
    }
    return data as T;
  } catch (error) {
    if (error instanceof WorkerApiError) throw error;
    if (abortedExternally || externalSignal?.aborted) {
      throw new WorkerApiError('ABORTED', 'Permintaan dibatalkan.', 0);
    }
    if ((error instanceof Error && error.name === 'AbortError') || timedOut) {
      throw new WorkerApiError(
        'REQUEST_TIMEOUT',
        `Request backend melewati batas ${Math.round(operation.timeoutMs / 1000)} detik.`,
        504,
      );
    }
    throw new WorkerApiError(
      'NETWORK_ERROR',
      'Backend lokal tidak dapat dihubungi. Pastikan Ollama dan FastAPI berjalan.',
      0,
    );
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener('abort', onExternalAbort);
    }
  }
}
