import {
  BADGE_MESSAGE,
  CANCEL_REQUEST_MESSAGE,
  NATIVE_HOST_NAME,
  NATIVE_HOST_REQUEST_MESSAGE,
  OPERATIONS,
  REQUEST_MESSAGE,
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
  WS_PORT_NAME,
} from '../../utils/constants';
import type { BadgeState, SessionCacheContext } from '../../utils/types';
import {
  clearRequestCancelled,
  requestBackend,
  resetHttpRequestsForTests,
  trackActiveHttpRequest,
  untrackActiveHttpRequest,
  WorkerApiError,
} from './backend_http';
import {
  ensureStorageListener,
  invalidateLocalToken,
  invalidateSyncConfig,
  normalizeApiBase,
  resetConnectionConfigForTests,
} from './connection_config';
import {
  callNativeHost,
  registerContextMenuListener,
  serializeError,
  setupContextMenusAndStorage,
  updateTabBadge,
} from './native_and_badge';
import {
  clearSessionCacheState,
  getExtensionBrowser,
  getSessionCacheSnapshotData,
  putSessionCacheData,
} from './session_cache';
import {
  cancelActiveRequest,
  handleStreamPort,
  resetWsStateForTests,
  type PortLike,
} from './ws_stream_client';

export {
  callNativeHost,
  ensureStorageListener,
  invalidateLocalToken,
  invalidateSyncConfig,
  NATIVE_HOST_NAME,
  NATIVE_HOST_REQUEST_MESSAGE,
  normalizeApiBase,
  OPERATIONS,
  REQUEST_MESSAGE,
  requestBackend,
  serializeError,
  updateTabBadge,
  WorkerApiError,
};
export type { PortLike };

/**
 * Resets all background worker caches, WebSocket/HTTP state, and session cache for tests.
 */
export function resetWorkerStateForTests(): void {
  resetConnectionConfigForTests();
  resetWsStateForTests();
  resetHttpRequestsForTests();
  clearSessionCacheState(false);
}

/**
 * Initializes extension storage cleanup and selection context menus on install/update.
 */
export async function initializeExtension(): Promise<void> {
  await setupContextMenusAndStorage();
}

/**
 * Registers all background service worker event listeners (install, stream port, messages, menus).
 */
export function registerBackgroundListeners(): void {
  const extBrowser = getExtensionBrowser();
  if (!extBrowser?.runtime) return;

  ensureStorageListener(extBrowser.storage);

  extBrowser.runtime.onInstalled?.addListener(() => {
    initializeExtension().catch((error) => console.error('Mars init error:', error));
  });

  try {
    extBrowser.runtime.onConnect?.addListener((port) => {
      if (port?.name === WS_PORT_NAME) {
        handleStreamPort(port as unknown as PortLike);
      }
    });
  } catch {
    // Abaikan jika environment mock belum mengimplementasikan runtime.onConnect.
  }

  extBrowser.runtime.onMessage?.addListener((rawMessage, sender, sendResponse) => {
    const message = rawMessage as
      | {
          type?: string;
          state?: BadgeState | string;
          operation?: string;
          payload?: unknown;
          action?: string;
          requestId?: string;
          context?: SessionCacheContext | null;
          entries?: Record<string, string>;
        }
      | undefined;

    if (message?.type === BADGE_MESSAGE) {
      updateTabBadge(sender?.tab?.id, message.state ?? '');
      return;
    }
    if (message?.type === SESSION_CACHE_GET_MESSAGE) {
      getSessionCacheSnapshotData()
        .then((data) => sendResponse({ ok: true, data }))
        .catch((error) => sendResponse({ ok: false, error: serializeError(error) }));
      return true;
    }
    if (message?.type === SESSION_CACHE_PUT_MESSAGE) {
      putSessionCacheData(message.context ?? null, message.entries ?? {})
        .then(() => sendResponse({ ok: true, data: null }))
        .catch((error) => sendResponse({ ok: false, error: serializeError(error) }));
      return true;
    }
    if (message?.type === CANCEL_REQUEST_MESSAGE) {
      const reqId = typeof message.requestId === 'string' ? message.requestId : '';
      if (reqId) {
        cancelActiveRequest(reqId);
      }
      sendResponse({ ok: true, data: { cancelled: Boolean(reqId) } });
      return;
    }
    if (message?.type === NATIVE_HOST_REQUEST_MESSAGE) {
      callNativeHost(String(message.action ?? ''))
        .then((data) => sendResponse({ ok: true, data }))
        .catch((error) => sendResponse({ ok: false, error: serializeError(error) }));
      return true;
    }
    if (message?.type !== REQUEST_MESSAGE) return;

    const reqId = typeof message.requestId === 'string' && message.requestId ? message.requestId : '';
    let controller: AbortController | undefined;
    if (reqId) {
      controller = new AbortController();
      clearRequestCancelled(reqId);
      trackActiveHttpRequest(reqId, controller);
    }

    requestBackend(message.operation ?? '', message.payload, controller?.signal)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: serializeError(error) }))
      .finally(() => {
        if (reqId) {
          untrackActiveHttpRequest(reqId);
          clearRequestCancelled(reqId);
        }
      });
    return true;
  });

  registerContextMenuListener(extBrowser);
}
