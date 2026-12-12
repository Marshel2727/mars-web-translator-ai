import type { WxtBrowser } from 'wxt/browser';
import { extractOllamaOptions } from '../../utils/api';
import {
  BADGE_MESSAGE,
  DEFAULT_API_BASE,
  LEGACY_CACHE_STORAGE_KEY,
  NATIVE_HOST_NAME,
  NATIVE_HOST_REQUEST_MESSAGE,
  OPERATIONS,
  REQUEST_MESSAGE,
  SETTINGS_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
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
  TranslateBatchResponse,
  TranslateItem,
} from '../../utils/types';

export { NATIVE_HOST_NAME, NATIVE_HOST_REQUEST_MESSAGE, OPERATIONS, REQUEST_MESSAGE };

const ALLOWED_NATIVE_HOST_ACTIONS = new Set<string>(['status', 'start', 'stop']);

type StorageNamespace = WxtBrowser['storage'];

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

function getExtensionBrowser(): Partial<WxtBrowser> | undefined {
  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  return g.chrome ?? g.browser;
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
): Promise<T> {
  const operation = (OPERATIONS as Record<string, BackendOperationSpec | undefined>)[operationName];
  if (!operation) {
    throw new WorkerApiError('OPERATION_FORBIDDEN', 'Operasi backend tidak diizinkan.');
  }

  const { baseUrl, token } = await getConnectionConfig();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), operation.timeoutMs);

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
    return data as T;
  } catch (error) {
    if (error instanceof WorkerApiError) throw error;
    if (error instanceof Error && error.name === 'AbortError') {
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
  }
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

  extBrowser.runtime.onMessage?.addListener((rawMessage, sender, sendResponse) => {
    const message = rawMessage as
      | {
          type?: string;
          state?: BadgeState | string;
          operation?: string;
          payload?: unknown;
          action?: string;
        }
      | undefined;

    if (message?.type === BADGE_MESSAGE) {
      updateTabBadge(sender?.tab?.id, message.state ?? '');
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
