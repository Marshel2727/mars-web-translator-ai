import type { TranslateBatchResponse, TranslateItem, TranslationMode } from '~/utils/types';

export interface SubtitleApiClient {
  translateBatch: (
    items: TranslateItem[],
    mode?: TranslationMode | 'subtitle',
  ) => Promise<TranslateBatchResponse>;
}

export interface SubtitleTranslatorCallbacks {
  apiClient?: SubtitleApiClient;
  onTranslationProfile?: (profile: string, model: string) => void;
  onPrefillCache?: (originalText: string, translatedText: string) => void;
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
  marsSubtitleDetected?: boolean;
  marsSubtitleDetectedType?: string | null;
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
