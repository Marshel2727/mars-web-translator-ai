import type { HealthResponse } from '~/utils/types';

export type ConnectionStatusVariant = 'loading' | 'success' | 'warning' | 'error';

export interface ConnectionStatusState {
  variant: ConnectionStatusVariant;
  text: string;
}

export interface ToastState {
  id: number;
  message: string;
  ok: boolean;
}

export const NUM_PREDICT_MIN = 128;
export const NUM_PREDICT_MAX = 2048;
export const MAX_BATCH_SIZE_MIN = 1;
export const MAX_BATCH_SIZE_MAX = 20;
export const MIN_TOKEN_LENGTH = 32;

const API_ERROR_MESSAGES: Record<string, string> = {
  AUTH_MISSING: 'Token API belum diisi',
  AUTH_INVALID: 'Token API tidak valid',
  ORIGIN_FORBIDDEN: 'Origin ekstensi ditolak backend',
  NETWORK_ERROR: 'Backend lokal tidak dapat dihubungi',
  REQUEST_TIMEOUT: 'Backend melewati batas waktu',
  HTTP_503: 'Backend aktif, tetapi Ollama/model GPU belum siap',
  GPU_REQUIRED: 'Model tidak berjalan di GPU',
  MODEL_NOT_FOUND: 'Model tidak ditemukan di Ollama',
};

/**
 * Translate backend error codes into concise Indonesian user-facing messages.
 */
export function describeApiError(error: unknown): string {
  if (error && typeof error === 'object') {
    const err = error as { code?: unknown; message?: unknown };
    if (typeof err.code === 'string') {
      const mapped = API_ERROR_MESSAGES[err.code];
      if (mapped) return mapped;
    }
    if (typeof err.message === 'string' && err.message.trim()) {
      return err.message;
    }
  }
  return 'Request backend gagal';
}

/**
 * Validate that the configured backend URL targets HTTP localhost or 127.0.0.1.
 */
export function isValidLocalApiUrl(rawUrl: string): boolean {
  try {
    const parsedUrl = new URL(rawUrl);
    return (
      parsedUrl.protocol === 'http:' &&
      (parsedUrl.hostname === 'localhost' || parsedUrl.hostname === '127.0.0.1')
    );
  } catch {
    return false;
  }
}

/**
 * Clamp `numPredict` to the slider's supported range [128, 2048].
 */
export function clampNumPredict(value: unknown, fallback: number): number {
  const num = Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(NUM_PREDICT_MIN, Math.min(NUM_PREDICT_MAX, num));
}

/**
 * Clamp `maxBatchSize` to the allowed range [1, 20].
 */
export function clampMaxBatchSize(value: unknown, fallback: number): number {
  const num = Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(MAX_BATCH_SIZE_MIN, Math.min(MAX_BATCH_SIZE_MAX, Math.trunc(num)));
}

/**
 * Format a `/health` payload into a status variant and summary string.
 */
export function formatHealthSummary(health: HealthResponse | null | undefined): ConnectionStatusState {
  const activeModel = health?.active_model;
  const modelName = activeModel?.name || 'Tidak diketahui';
  const details: string[] = [`Model aktif: ${modelName}`];

  if (typeof activeModel?.vram_bytes === 'number' && activeModel.vram_bytes > 0) {
    const vramGb = (activeModel.vram_bytes / 1024 ** 3).toFixed(1);
    details.push(`${vramGb} GB VRAM`);
  }
  if (typeof activeModel?.gpu_percent === 'number') {
    details.push(`${activeModel.gpu_percent}% GPU`);
  }

  if (health?.status === 'ok') {
    const partialGpu =
      typeof activeModel?.gpu_percent === 'number' && activeModel.gpu_percent < 100;
    return {
      variant: partialGpu ? 'warning' : 'success',
      text: `Terhubung — ${details.join(' • ')}`,
    };
  }

  const issue =
    health?.ollama?.detail ||
    health?.message ||
    'Backend aktif, tetapi Ollama atau model GPU belum siap';

  return {
    variant: 'warning',
    text: `${issue} (${details.join(' • ')})`,
  };
}
