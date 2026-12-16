import type { WxtBrowser } from 'wxt/browser';
import {
  DEFAULT_API_BASE,
  SETTINGS_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
} from '../../utils/constants';
import type { MarsSettings } from '../../utils/types';
import { WorkerApiError } from './backend_http';
import { clearSessionCacheState, getExtensionBrowser } from './session_cache';

type StorageNamespace = WxtBrowser['storage'];

let cachedSyncRef: StorageNamespace['sync'] | null = null;
let cachedLocalRef: StorageNamespace['local'] | null = null;
let cachedOnChangedRef: StorageNamespace['onChanged'] | null = null;
let cachedBaseUrl: string | null = null;
let cachedToken: string | null = null;
let syncCacheEpoch = 0;
let localCacheEpoch = 0;

/**
 * Invalidates the cached backend base URL read from `storage.sync`.
 */
export function invalidateSyncConfig(): void {
  cachedBaseUrl = null;
  syncCacheEpoch += 1;
}

/**
 * Invalidates the cached API bearer token read from `storage.local`.
 */
export function invalidateLocalToken(): void {
  cachedToken = null;
  localCacheEpoch += 1;
}

/**
 * Resets cached storage references and connection config epochs for test isolation.
 */
export function resetConnectionConfigForTests(): void {
  cachedSyncRef = null;
  cachedLocalRef = null;
  cachedOnChangedRef = null;
  invalidateSyncConfig();
  invalidateLocalToken();
}

/**
 * Registers a `storage.onChanged` listener to invalidate cached config and session cache.
 */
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

/**
 * Normalizes and restricts the backend API base URL to local HTTP (`localhost` or `127.0.0.1`).
 */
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

/**
 * Loads the validated backend base URL and API token from extension storage (with caching).
 */
export async function getConnectionConfig(): Promise<{ baseUrl: string; token: string }> {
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
