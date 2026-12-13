import type { WxtBrowser } from 'wxt/browser';
import { extractOllamaOptions } from '../../utils/api';
import {
  BADGE_MESSAGE,
  CANCEL_REQUEST_MESSAGE,
  DEFAULT_API_BASE,
  LEGACY_CACHE_STORAGE_KEY,
  MAX_SESSION_CACHE_ITEMS,
  NATIVE_HOST_NAME,
  NATIVE_HOST_REQUEST_MESSAGE,
  OPERATIONS,
  REQUEST_MESSAGE,
  SESSION_CACHE_GET_MESSAGE,
  SESSION_CACHE_PUT_MESSAGE,
  SESSION_CACHE_STORAGE_KEY,
  SESSION_PROFILE_STORAGE_KEY,
  SETTINGS_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
  WS_PORT_NAME,
  type BackendOperationSpec,
} from '../../utils/constants';
import { MESSAGE_TYPES } from '../../utils/message_types';
import type {
  BackendOperationName,
  BadgeState,
  MarsSettings,
  NativeHostAction,
  NativeHostResponse,
  OllamaInferenceOptions,
  SerializedWorkerError,
  SessionCacheContext,
  SessionCacheSnapshot,
  TranslateBatchResponse,
  TranslateItem,
  TranslationMode,
} from '../../utils/types';

export { NATIVE_HOST_NAME, NATIVE_HOST_REQUEST_MESSAGE, OPERATIONS, REQUEST_MESSAGE };

const ALLOWED_NATIVE_HOST_ACTIONS = new Set<string>(['status', 'start', 'stop']);
const WS_AUTH_TIMEOUT_MS = 5000;
const SESSION_CACHE_SAVE_DELAY_MS = 200;

type StorageNamespace = WxtBrowser['storage'];

interface SessionStorageArea {
  get?: (
    keys?: string | string[] | Record<string, unknown> | null,
  ) => Promise<Record<string, unknown>>;
  set?: (items: Record<string, unknown>) => Promise<void>;
  remove?: (keys: string | string[]) => Promise<void>;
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
}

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

let cachedSyncRef: StorageNamespace['sync'] | null = null;
let cachedLocalRef: StorageNamespace['local'] | null = null;
let cachedOnChangedRef: StorageNamespace['onChanged'] | null = null;
let cachedBaseUrl: string | null = null;
let cachedToken: string | null = null;
let syncCacheEpoch = 0;
let localCacheEpoch = 0;

// Persistent WebSocket state
let wsSocket: WebSocket | null = null;
let wsBaseUrl: string | null = null;
let wsToken: string | null = null;
let wsAuthenticated = false;
let wsConnectPromise: Promise<WebSocket> | null = null;
let wsConnectionGeneration = 0;
const pendingWsRequests = new Map<string, PendingWsRequest>();
const activeHttpRequests = new Map<string, AbortController>();
const cancelledRequestIds = new Set<string>();

// L1.5 Shared Session Cache state
const sessionCacheMap = new Map<string, string>();
let sessionProfileContext: SessionCacheContext | null = null;
let sessionCacheHydrated = false;
let sessionCacheHydratePromise: Promise<void> | null = null;
let sessionCacheSaveTimer: ReturnType<typeof setTimeout> | null = null;
let sessionCacheEpoch = 0;

function getExtensionBrowser(): Partial<WxtBrowser> | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser;
}

function getSessionStorageArea(): SessionStorageArea | undefined {
  const storage = getExtensionBrowser()?.storage as
    | (Partial<StorageNamespace> & { session?: SessionStorageArea })
    | undefined;
  return storage?.session;
}

function normalizeCacheText(text: unknown): string {
  return String(text ?? '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .trim();
}

function buildOptionsFingerprint(options?: OllamaInferenceOptions): string {
  const profileOptions: Record<string, unknown> = {};
  if (options?.num_ctx != null) profileOptions.numCtx = options.num_ctx;
  if (options?.num_predict != null) profileOptions.numPredict = options.num_predict;
  if (options?.temperature != null) profileOptions.temperature = options.temperature;
  if (options?.top_p != null) profileOptions.topP = options.top_p;
  return JSON.stringify(profileOptions);
}

function isSameSessionContext(
  a: SessionCacheContext | null,
  b: SessionCacheContext | null,
): boolean {
  if (!a || !b) return false;
  return (
    a.translationProfile === b.translationProfile &&
    a.model === b.model &&
    (a.optionsFingerprint || '') === (b.optionsFingerprint || '')
  );
}

function setSessionCacheEntry(key: string, value: string): void {
  if (sessionCacheMap.has(key)) {
    sessionCacheMap.delete(key);
  }
  sessionCacheMap.set(key, value);
  while (sessionCacheMap.size > MAX_SESSION_CACHE_ITEMS) {
    const oldestKey = sessionCacheMap.keys().next().value;
    if (oldestKey === undefined) break;
    sessionCacheMap.delete(oldestKey);
  }
}

async function persistSessionCache(): Promise<void> {
  const sessionStorage = getSessionStorageArea();
  if (typeof sessionStorage?.set !== 'function') return;
  try {
    await sessionStorage.set({
      [SESSION_PROFILE_STORAGE_KEY]: sessionProfileContext,
      [SESSION_CACHE_STORAGE_KEY]: Object.fromEntries(sessionCacheMap),
    });
  } catch {
    // Abaikan kegagalan storage.session agar tidak mengganggu worker.
  }
}

function scheduleSessionCacheSave(): void {
  if (typeof getSessionStorageArea()?.set !== 'function') return;
  if (sessionCacheSaveTimer) {
    clearTimeout(sessionCacheSaveTimer);
  }
  sessionCacheSaveTimer = setTimeout(() => {
    sessionCacheSaveTimer = null;
    void persistSessionCache();
  }, SESSION_CACHE_SAVE_DELAY_MS);
}

function clearSessionCacheState(markHydrated = true): void {
  sessionCacheEpoch += 1;
  sessionCacheMap.clear();
  sessionProfileContext = null;
  sessionCacheHydrated = markHydrated;
  sessionCacheHydratePromise = null;
  if (sessionCacheSaveTimer) {
    clearTimeout(sessionCacheSaveTimer);
    sessionCacheSaveTimer = null;
  }
  const sessionStorage = getSessionStorageArea();
  if (typeof sessionStorage?.remove === 'function') {
    Promise.resolve(
      sessionStorage.remove([SESSION_CACHE_STORAGE_KEY, SESSION_PROFILE_STORAGE_KEY]),
    ).catch(() => {});
  }
}

async function ensureSessionCacheHydrated(): Promise<void> {
  if (sessionCacheHydrated) return;
  if (sessionCacheHydratePromise) {
    await sessionCacheHydratePromise;
    return;
  }

  const startEpoch = sessionCacheEpoch;
  sessionCacheHydratePromise = (async () => {
    const sessionStorage = getSessionStorageArea();
    if (typeof sessionStorage?.get !== 'function') {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydrated = true;
      }
      return;
    }

    try {
      const data = await sessionStorage.get([
        SESSION_CACHE_STORAGE_KEY,
        SESSION_PROFILE_STORAGE_KEY,
      ]);
      if (startEpoch !== sessionCacheEpoch) return;

      const rawContext = data?.[SESSION_PROFILE_STORAGE_KEY] as
        | Partial<SessionCacheContext>
        | null
        | undefined;
      let storedContext: SessionCacheContext | null = null;
      if (
        rawContext &&
        typeof rawContext === 'object' &&
        typeof rawContext.translationProfile === 'string' &&
        typeof rawContext.model === 'string'
      ) {
        storedContext = {
          translationProfile: rawContext.translationProfile,
          model: rawContext.model,
          optionsFingerprint:
            typeof rawContext.optionsFingerprint === 'string'
              ? rawContext.optionsFingerprint
              : '',
        };
      }

      if (sessionProfileContext === null && storedContext !== null) {
        sessionProfileContext = storedContext;
      }

      const canMergeEntries =
        storedContext === null ||
        sessionProfileContext === null ||
        isSameSessionContext(sessionProfileContext, storedContext);

      const rawEntries = data?.[SESSION_CACHE_STORAGE_KEY];
      if (canMergeEntries && rawEntries && typeof rawEntries === 'object') {
        for (const [key, value] of Object.entries(rawEntries as Record<string, unknown>)) {
          if (typeof key === 'string' && typeof value === 'string' && !sessionCacheMap.has(key)) {
            setSessionCacheEntry(key, value);
          }
        }
      }
      sessionCacheHydrated = true;
    } catch {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydrated = true;
      }
    } finally {
      if (startEpoch === sessionCacheEpoch) {
        sessionCacheHydratePromise = null;
      }
    }
  })();

  await sessionCacheHydratePromise;
}

function cacheTranslatedItemInSession(
  context: SessionCacheContext,
  originalText: string,
  translatedText: string,
): void {
  const normalizedOriginal = normalizeCacheText(originalText);
  const normalizedTranslation = normalizeCacheText(translatedText);
  if (!normalizedOriginal || !normalizedTranslation) return;
  if (normalizedOriginal === normalizedTranslation) return;
  if (!context.translationProfile || !context.model) return;

  if (sessionProfileContext !== null && !isSameSessionContext(sessionProfileContext, context)) {
    return;
  }
  if (sessionProfileContext === null) {
    sessionProfileContext = {
      translationProfile: context.translationProfile,
      model: context.model,
      optionsFingerprint: context.optionsFingerprint || '',
    };
  }

  const cacheKey = JSON.stringify([
    'translate',
    context.translationProfile,
    context.model,
    context.optionsFingerprint || '',
    normalizedOriginal,
  ]);
  setSessionCacheEntry(cacheKey, translatedText);
  scheduleSessionCacheSave();
}

async function getSessionCacheSnapshotData(): Promise<SessionCacheSnapshot> {
  await ensureSessionCacheHydrated();
  return {
    context: sessionProfileContext ? { ...sessionProfileContext } : null,
    entries: Object.fromEntries(sessionCacheMap),
  };
}

async function putSessionCacheData(
  context: SessionCacheContext | null,
  entries: Record<string, string>,
): Promise<void> {
  await ensureSessionCacheHydrated();

  if (context && context.translationProfile && context.model) {
    const normalizedCtx: SessionCacheContext = {
      translationProfile: context.translationProfile,
      model: context.model,
      optionsFingerprint: context.optionsFingerprint || '',
    };
    if (sessionProfileContext !== null && !isSameSessionContext(sessionProfileContext, normalizedCtx)) {
      sessionCacheMap.clear();
    }
    sessionProfileContext = normalizedCtx;
  }

  if (entries && typeof entries === 'object') {
    for (const [key, value] of Object.entries(entries)) {
      if (typeof key === 'string' && typeof value === 'string' && value.length > 0) {
        setSessionCacheEntry(key, value);
      }
    }
  }
  scheduleSessionCacheSave();
}

function resetWsConnection(closeReason = 'Reset WebSocket'): void {
  wsConnectionGeneration += 1;
  const socketToClose = wsSocket;
  wsSocket = null;
  wsBaseUrl = null;
  wsToken = null;
  wsAuthenticated = false;
  wsConnectPromise = null;

  if (socketToClose) {
    try {
      socketToClose.close(1000, closeReason);
    } catch {
      // Abaikan error saat menutup socket lama.
    }
  }
}

export function invalidateSyncConfig(): void {
  cachedBaseUrl = null;
  syncCacheEpoch += 1;
}

export function invalidateLocalToken(): void {
  cachedToken = null;
  localCacheEpoch += 1;
}

export function resetWorkerStateForTests(): void {
  cachedSyncRef = null;
  cachedLocalRef = null;
  cachedOnChangedRef = null;
  invalidateSyncConfig();
  invalidateLocalToken();

  resetWsConnection('Test reset');
  pendingWsRequests.clear();
  for (const controller of activeHttpRequests.values()) {
    try {
      controller.abort();
    } catch {
      // Abaikan abort error saat reset test.
    }
  }
  activeHttpRequests.clear();
  cancelledRequestIds.clear();
  clearSessionCacheState(false);
}

export function ensureStorageListener(storage: Partial<StorageNamespace> | undefined): boolean {
  const onChanged = storage?.onChanged;
  if (typeof onChanged?.addListener !== 'function') {
    cachedOnChangedRef = null;
    return false;
  }

  if (cachedOnChangedRef !== onChanged) {
    cachedOnChangedRef = onChanged;
    invalidateSyncConfig();
    invalidateLocalToken();
    onChanged.addListener((changes, areaName) => {
      if (areaName === 'sync') {
        if (!changes || Object.prototype.hasOwnProperty.call(changes, SETTINGS_STORAGE_KEY)) {
          invalidateSyncConfig();
          clearSessionCacheState(true);
        }
      } else if (areaName === 'local') {
        if (!changes || Object.prototype.hasOwnProperty.call(changes, TOKEN_STORAGE_KEY)) {
          invalidateLocalToken();
        }
      }
    });
  }

  return true;
}

export function normalizeApiBase(value?: string | null): string {
  const candidate = String(value || DEFAULT_API_BASE).trim();
  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    throw new WorkerApiError('API_URL_INVALID', 'Server URL tidak valid.');
  }
  if (url.protocol !== 'http:' || !['127.0.0.1', 'localhost'].includes(url.hostname)) {
    throw new WorkerApiError(
      'API_URL_FORBIDDEN',
      'Server URL harus memakai HTTP pada localhost atau 127.0.0.1.',
    );
  }
  return url.origin;
}

async function getConnectionConfig(): Promise<{ baseUrl: string; token: string }> {
  const storage = getExtensionBrowser()?.storage;
  const syncStorage = storage?.sync;
  const localStorage = storage?.local;
  const canCache = ensureStorageListener(storage);

  if (!canCache || cachedSyncRef !== syncStorage) {
    cachedSyncRef = canCache && syncStorage ? syncStorage : null;
    invalidateSyncConfig();
  }
  if (!canCache || cachedLocalRef !== localStorage) {
    cachedLocalRef = canCache && localStorage ? localStorage : null;
    invalidateLocalToken();
  }

  const needBaseUrl = !canCache || cachedBaseUrl === null;
  const needToken = !canCache || cachedToken === null;
  const readSyncEpoch = syncCacheEpoch;
  const readLocalEpoch = localCacheEpoch;

  const [syncData, localData] = await Promise.all([
    needBaseUrl && syncStorage?.get
      ? (syncStorage.get(SETTINGS_STORAGE_KEY) as Promise<Record<string, unknown>>)
      : Promise.resolve(null),
    needToken && localStorage?.get
      ? (localStorage.get(TOKEN_STORAGE_KEY) as Promise<Record<string, unknown>>)
      : Promise.resolve(null),
  ]);

  let token = cachedToken ?? '';
  if (needToken) {
    token = String(localData?.[TOKEN_STORAGE_KEY] || '').trim();
    if (token.length < 32) {
      throw new WorkerApiError(
        'AUTH_MISSING',
        'Token API belum diisi. Buka Pengaturan ekstensi dan masukkan MARS_API_TOKEN.',
        401,
      );
    }
    if (
      canCache &&
      getExtensionBrowser()?.storage?.local === localStorage &&
      readLocalEpoch === localCacheEpoch
    ) {
      cachedToken = token;
    }
  }

  let baseUrl = cachedBaseUrl ?? DEFAULT_API_BASE;
  if (needBaseUrl) {
    const settings = (syncData?.[SETTINGS_STORAGE_KEY] ?? {}) as Partial<MarsSettings>;
    baseUrl = normalizeApiBase(settings.apiBaseUrl);
    if (
      canCache &&
      getExtensionBrowser()?.storage?.sync === syncStorage &&
      readSyncEpoch === syncCacheEpoch
    ) {
      cachedBaseUrl = baseUrl;
    }
  }

  return { baseUrl, token };
}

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
        data?.code || `HTTP_${response.status}`,
        data?.detail || `Backend mengembalikan HTTP ${response.status}.`,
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

  if (wsSocket && (wsBaseUrl !== baseUrl || wsToken !== token || wsSocket.readyState > 1)) {
    resetWsConnection('Reconnecting WebSocket');
  }

  if (wsConnectPromise && wsBaseUrl === baseUrl && wsToken === token) {
    return wsConnectPromise;
  }

  const wsUrl = `${baseUrl.replace(/^http:\/\//i, 'ws://')}/api/v1/ws/translate`;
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
      wsConnectPromise = null;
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
      resetWsConnection('WS auth timeout');
      reject(new WorkerApiError('WS_AUTH_TIMEOUT', 'Autentikasi WebSocket timeout.', 504));
    }, WS_AUTH_TIMEOUT_MS);

    const failConnect = (error: WorkerApiError): void => {
      if (settled) return;
      settled = true;
      clearTimeout(authTimer);
      if (generation === wsConnectionGeneration) {
        wsSocket = null;
        wsAuthenticated = false;
        wsConnectPromise = null;
      }
      reject(error);
    };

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

function cancelActiveRequest(requestId: string): void {
  if (!requestId) return;
  cancelledRequestIds.add(requestId);

  const pendingWs = pendingWsRequests.get(requestId);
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

  const httpController = activeHttpRequests.get(requestId);
  if (httpController) {
    activeHttpRequests.delete(requestId);
    httpController.abort();
  }
}

function handleStreamPort(port: PortLike): void {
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
    cancelledRequestIds.delete(requestId);
    activeHttpRequests.delete(requestId);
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
      if (cancelledRequestIds.has(requestId) || portDisconnected) {
        if (!portDisconnected) {
          safePost({ event: 'cancelled', request_id: requestId });
        }
        cleanupRequest(requestId);
        return;
      }

      const abortController = new AbortController();
      activeHttpRequests.set(requestId, abortController);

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

        if (cancelledRequestIds.has(requestId) || portDisconnected) {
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
          cancelledRequestIds.has(requestId)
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
      if (cancelledRequestIds.has(requestId) || portDisconnected) {
        if (!portDisconnected) {
          safePost({ event: 'cancelled', request_id: requestId });
        }
        cleanupRequest(requestId);
        return;
      }
      await runHttpFallback();
      return;
    }

    if (cancelledRequestIds.has(requestId) || portDisconnected) {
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
          !cancelledRequestIds.has(requestId) &&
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
      cancelledRequestIds.delete(msg.requestId);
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

export function serializeError(error: unknown): SerializedWorkerError {
  const err = error as Partial<WorkerApiError> | undefined;
  return {
    code: err?.code || 'INTERNAL_ERROR',
    message: err?.message || 'Terjadi kesalahan internal pada service worker.',
    status: Number(err?.status || 0),
    data: err?.data ?? null,
  };
}

function callBadgeMethod(
  action: NonNullable<WxtBrowser['action']>,
  methodName: 'setBadgeText' | 'setBadgeBackgroundColor' | 'setBadgeTextColor',
  payload: unknown,
): void {
  const fn = action[methodName] as ((details: unknown) => unknown) | undefined;
  if (typeof fn !== 'function') return;
  try {
    Promise.resolve(fn.call(action, payload)).catch(() => {});
  } catch {
    // Abaikan error jika tab sudah ditutup.
  }
}

export function updateTabBadge(
  tabId: number | null | undefined,
  badgeState: BadgeState | string,
): void {
  const action = getExtensionBrowser()?.action;
  if (!action?.setBadgeText || tabId == null) return;

  if (badgeState === 'active') {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: 'ON' });
    callBadgeMethod(action, 'setBadgeBackgroundColor', { tabId, color: '#10b981' });
    callBadgeMethod(action, 'setBadgeTextColor', { tabId, color: '#ffffff' });
  } else if (badgeState === 'paused') {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: 'OFF' });
    callBadgeMethod(action, 'setBadgeBackgroundColor', { tabId, color: '#64748b' });
    callBadgeMethod(action, 'setBadgeTextColor', { tabId, color: '#ffffff' });
  } else {
    callBadgeMethod(action, 'setBadgeText', { tabId, text: '' });
  }
}

export async function callNativeHost(action: string): Promise<NativeHostResponse> {
  if (!ALLOWED_NATIVE_HOST_ACTIONS.has(action)) {
    throw new WorkerApiError('ACTION_FORBIDDEN', 'Aksi native host tidak diizinkan.');
  }

  const runtime = getExtensionBrowser()?.runtime;
  if (typeof runtime?.sendNativeMessage !== 'function') {
    throw new WorkerApiError('NATIVE_HOST_ERROR', 'Native messaging runtime tidak tersedia.', 0);
  }

  try {
    const response = await runtime.sendNativeMessage(NATIVE_HOST_NAME, {
      action: action as NativeHostAction,
    });
    if (!response || typeof response !== 'object') {
      throw new WorkerApiError('NATIVE_HOST_ERROR', 'Respons native host tidak valid.', 0);
    }
    return response as NativeHostResponse;
  } catch (error) {
    if (error instanceof WorkerApiError) throw error;
    const message = error instanceof Error ? error.message : String(error ?? '');
    if (/specified native messaging host not found|native messaging host.*not found/i.test(message)) {
      throw new WorkerApiError(
        'NATIVE_HOST_NOT_INSTALLED',
        'Native host belum terpasang. Jalankan native_host\\install_host.bat terlebih dahulu.',
        0,
      );
    }
    throw new WorkerApiError(
      'NATIVE_HOST_ERROR',
      message || 'Gagal menghubungi native host lokal.',
      0,
    );
  }
}

export async function initializeExtension(): Promise<void> {
  const extBrowser = getExtensionBrowser();
  if (extBrowser?.storage?.local?.remove) {
    await extBrowser.storage.local.remove(LEGACY_CACHE_STORAGE_KEY);
  }
  if (extBrowser?.contextMenus) {
    await extBrowser.contextMenus.removeAll();
    extBrowser.contextMenus.create({
      id: 'mars-translate-selection',
      title: '🪐 Terjemahkan ke Indonesia',
      contexts: ['selection'],
    });
    extBrowser.contextMenus.create({
      id: 'mars-explain-selection',
      title: '🪐 Jelaskan dengan AI',
      contexts: ['selection'],
    });
  }
}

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

    requestBackend(message.operation ?? '', message.payload)
      .then((data) => sendResponse({ ok: true, data }))
      .catch((error) => sendResponse({ ok: false, error: serializeError(error) }));
    return true;
  });

  extBrowser.contextMenus?.onClicked?.addListener(async (info, tab) => {
    if (!info.selectionText || !tab?.id) return;
    const mode = info.menuItemId === 'mars-explain-selection' ? 'explain' : 'translate';
    const selectedText = info.selectionText.trim();
    if (selectedText.length < 3) return;

    let options: OllamaInferenceOptions = {};
    try {
      const syncStorage = extBrowser.storage?.sync;
      if (syncStorage && typeof syncStorage.get === 'function') {
        const syncData = (await syncStorage.get(SETTINGS_STORAGE_KEY)) as
          | Record<string, unknown>
          | undefined;
        const settings = (syncData?.[SETTINGS_STORAGE_KEY] ?? {}) as Partial<MarsSettings>;
        options = extractOllamaOptions(settings);
      }
    } catch {
      options = {};
    }

    const body: {
      mode: 'explain' | 'translate';
      items: TranslateItem[];
      options?: OllamaInferenceOptions;
    } = {
      mode,
      items: [{ id: 'ctx-1', text: selectedText }],
    };
    if (Object.keys(options).length > 0) {
      body.options = options;
    }

    try {
      const data = await requestBackend<TranslateBatchResponse>('translate', body);
      await extBrowser.tabs?.sendMessage(tab.id, {
        type: MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP,
        text: data.results?.[0]?.translated_text || 'Tidak ada hasil.',
        mode,
      });
    } catch (error) {
      try {
        await extBrowser.tabs?.sendMessage(tab.id, {
          type: MESSAGE_TYPES.SHOW_TRANSLATION_TOOLTIP,
          text: serializeError(error).message,
          mode: 'error',
        });
      } catch {
        // Content script tidak tersedia pada tab internal browser.
      }
    }
  });
}
