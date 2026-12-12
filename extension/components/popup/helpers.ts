import { browser, type Browser } from 'wxt/browser';
import type { MarsExtensionApiError } from '~/utils/api';
import type { NativeHostPhase, NativeHostStatus } from '~/utils/types';

export type ResultTone = 'info' | 'success' | 'error';

export interface ResultState {
  message: string;
  tone: ResultTone;
}

export type HealthDotStatus = 'checking' | 'online' | 'warning' | 'offline';

export interface ServerHealthState {
  dot: HealthDotStatus;
  text: string;
  gpuPill: string | null;
  isPartialGpu: boolean;
}

export interface ServerControlUiState {
  status: NativeHostStatus | 'unknown';
  phase: NativeHostPhase;
  phaseLabel: string | null;
  hostInstalled: boolean;
  pendingAction: 'start' | 'stop' | null;
  message: string | null;
}

const API_ERROR_MESSAGES: Record<string, string> = {
  AUTH_MISSING: 'Token API belum diisi — buka Pengaturan',
  AUTH_INVALID: 'Token API tidak valid',
  ORIGIN_FORBIDDEN: 'Origin ekstensi ditolak backend',
  NETWORK_ERROR: 'Backend lokal tidak terhubung',
  REQUEST_TIMEOUT: 'Backend melewati batas waktu',
  HTTP_503: 'Backend aktif, tetapi Ollama/model GPU belum siap',
  MODEL_NOT_FOUND: 'Model tidak ditemukan di Ollama',
  MODEL_NOT_ACTIVE: 'Model request bukan model aktif',
  GPU_REQUIRED: 'Model tidak menggunakan GPU',
  NATIVE_HOST_NOT_INSTALLED: 'Native host belum terpasang. Jalankan native_host\\install_host.bat',
  NATIVE_HOST_ERROR: 'Gagal menghubungi native host lokal',
};

const NATIVE_HOST_PHASE_LABELS: Record<string, string> = {
  starting_ollama: 'Menyalakan Ollama...',
  loading_model: 'Memuat model GPU...',
  starting_backend: 'Menjalankan server...',
  unloading_model: 'Melepas VRAM...',
  stopping_backend: 'Menghentikan server...',
  stopping_ollama: 'Mematikan Ollama...',
};

/**
 * Formats VRAM bytes into a human-readable GB or MB string (Indonesian comma decimal).
 */
export function formatVram(vramBytes?: number | null): string | null {
  if (typeof vramBytes !== 'number' || !Number.isFinite(vramBytes) || vramBytes <= 0) {
    return null;
  }
  const gb = vramBytes / 1024 ** 3;
  if (gb >= 1) {
    return `${gb.toFixed(1).replace('.', ',')} GB`;
  }
  return `${Math.round(vramBytes / 1024 ** 2)} MB`;
}

/**
 * Maps a native host lifecycle phase or status into a localized progress label.
 */
export function formatNativeHostPhase(
  phase?: NativeHostPhase,
  status?: NativeHostStatus,
): string | null {
  if (typeof phase === 'string' && phase.trim()) {
    const mapped = NATIVE_HOST_PHASE_LABELS[phase.trim()];
    if (mapped) return mapped;
  }
  if (status === 'starting') return 'Menyalakan server...';
  if (status === 'stopping') return 'Menghentikan server...';
  return null;
}

/**
 * Extracts the machine-readable error code from an unknown API/runtime error.
 */
export function getApiErrorCode(error: unknown): string | undefined {
  const err = error as Partial<MarsExtensionApiError> | undefined;
  return typeof err?.code === 'string' ? err.code : undefined;
}

/**
 * Converts an API or runtime error into a localized user-facing message.
 */
export function describeApiError(error: unknown): string {
  const err = error as Partial<MarsExtensionApiError> | undefined;
  const mapped = err?.code ? API_ERROR_MESSAGES[err.code] : undefined;
  if (mapped) {
    return mapped;
  }
  return err?.message || 'Request backend gagal';
}

/**
 * Extracts a safe message from an unknown thrown error.
 */
export function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return String(error || 'Terjadi kesalahan');
}

/**
 * Checks whether a hostname matches any entry in disabledHosts (exact or subdomain).
 */
export function isHostMatched(hostname: string, disabledHosts: string[] = []): boolean {
  const host = String(hostname || '').trim().toLowerCase();
  if (!host) return false;
  return disabledHosts.some((entry) => {
    const rule = String(entry || '').trim().toLowerCase();
    return Boolean(rule) && (host === rule || host.endsWith(`.${rule}`));
  });
}

/**
 * Queries the active tab in the current window.
 */
export async function getActiveTab(): Promise<Browser.tabs.Tab | null> {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  return tab ?? null;
}
