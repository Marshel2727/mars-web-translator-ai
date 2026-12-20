import type {
  TranslateBatchResponse,
  TranslateItem,
  TranslateStreamOptions,
  TranslationMode,
} from '~/utils/types';

export interface TimedSubtitleItem extends TranslateItem {
  startMs?: number;
  endMs?: number;
}

export interface SubtitleApiClient {
  translateBatch: (
    items: TranslateItem[],
    mode?: TranslationMode | 'subtitle',
    signal?: AbortSignal,
  ) => Promise<TranslateBatchResponse>;
  translateBatchStream?: (
    items: TranslateItem[],
    options?: TranslateStreamOptions,
  ) => Promise<TranslateBatchResponse>;
}

export interface SubtitleTranslatorCallbacks {
  apiClient?: SubtitleApiClient;
  onTranslationProfile?: (profile: string, model: string) => void;
  onPrefillCache?: (originalText: string, translatedText: string) => void;
  lookupLocalCache?: (text: string) => string | null;
  ensureCacheHydrated?: () => Promise<void>;
  isAutoTranslateAllowed?: () => boolean;
}

/**
 * Returns true if the hostname belongs to Frontend Masters (`frontendmasters.com` or `master.dev`).
 */
export function isFrontendMastersHost(
  hostname: string = typeof location !== 'undefined' ? location.hostname : '',
): boolean {
  const lower = String(hostname || '').toLowerCase();
  return (
    lower.includes('frontendmasters.com') ||
    lower === 'master.dev' ||
    lower.endsWith('.master.dev')
  );
}

export interface MarsVideoRuntimeInfo {
  platform?: string;
  subtitleDetected?: boolean;
  subtitleFormat?: string | null;
  subtitleLoadMethod?: string | null;
  subtitleStatus?: string;
}

export interface MarsSubtitleWindow extends Window {
  _marsSubtitleInterceptorInjected?: boolean;
  marsVideoInfo?: MarsVideoRuntimeInfo;
  marsSubtitleEnabled?: boolean;
  marsSubtitleDetected?: boolean;
  marsSubtitleDetectedType?: string | null;
  marsNetworkTranslatedVideoId?: string | null;
  marsSubtitlePassthroughUntil?: number;
}

export const abortedTranslationMaps = new WeakSet<Record<string, string>>();

function generateSessionToken(): string {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === 'function') {
    return cryptoApi.randomUUID();
  }
  if (typeof cryptoApi?.getRandomValues === 'function') {
    const bytes = new Uint8Array(16);
    cryptoApi.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

const sessionToken = generateSessionToken();

export function getSessionToken(): string {
  return sessionToken;
}

export function clearSubtitleCache(): void {
  window.postMessage({ type: 'MARS_CLEAR_SUBTITLE_CACHE', token: sessionToken }, '*');
}

export function getMarsWindow(): MarsSubtitleWindow {
  return window as MarsSubtitleWindow;
}
