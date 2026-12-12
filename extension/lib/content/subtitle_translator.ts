import type { WxtBrowser } from 'wxt/browser';
import { injectScript } from 'wxt/utils/inject-script';
import { api as defaultApi } from '~/utils/api';
import { MAX_BATCH_SIZE } from '~/utils/constants';
import { MESSAGE_TYPES } from '~/utils/message_types';
import type {
  TranslateBatchResponse,
  TranslateItem,
  TranslationMode,
  VideoSubtitleInfo,
  VideoSubtitleTrackInfo,
} from '~/utils/types';

export interface ParsedVTTBlock {
  type: 'time' | 'text' | 'raw';
  content?: string;
  id?: string;
  originalText?: string;
}

export interface ParsedVTTResult {
  items: TranslateItem[];
  structure: ParsedVTTBlock[];
}

export interface YouTubeSubtitleSegment {
  utf8: string;
  [key: string]: unknown;
}

export interface YouTubeSubtitleEvent {
  segs?: YouTubeSubtitleSegment[];
  [key: string]: unknown;
}

export interface YouTubeSubtitleData {
  events?: YouTubeSubtitleEvent[];
  [key: string]: unknown;
}

export interface ParsedYouTubeResult {
  items: TranslateItem[];
  data: YouTubeSubtitleData | null;
}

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

interface MarsVideoRuntimeInfo {
  platform?: string;
  subtitleDetected?: boolean;
  subtitleFormat?: string | null;
  subtitleLoadMethod?: string | null;
  subtitleStatus?: string;
}

interface MarsSubtitleWindow extends Window {
  _marsSubtitleInterceptorInjected?: boolean;
  marsVideoInfo?: MarsVideoRuntimeInfo;
  marsSubtitleDetected?: boolean;
  marsSubtitleDetectedType?: string | null;
}

const TOAST_ICONS = {
  spinner:
    '<svg class="mars-svg mars-spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>',
  success:
    '<svg class="mars-svg mars-success" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',
  error:
    '<svg class="mars-svg mars-error" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/></svg>',
} as const;

type ToastIconType = keyof typeof TOAST_ICONS;

let subtitleToast: HTMLDivElement | null = null;
let toastShadow: ShadowRoot | null = null;
let currentToastIconType: ToastIconType | null = null;
let toastSafetyTimer: ReturnType<typeof setTimeout> | null = null;
let toastHideTimer: ReturnType<typeof setTimeout> | null = null;
let toastRemoveTimer: ReturnType<typeof setTimeout> | null = null;
let fmTranscriptScraped = false;
let lastTranslateAborted = false;
const abortedTranslationMaps = new WeakSet<Record<string, string>>();

/**
 * Returns whether the most recent `translateSubtitleChunks` call aborted early due to backend errors.
 */
export function didLastTranslateAbort(): boolean {
  return lastTranslateAborted;
}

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

function getMarsWindow(): MarsSubtitleWindow {
  return window as MarsSubtitleWindow;
}

function clearToastTimers(): void {
  if (toastSafetyTimer) {
    clearTimeout(toastSafetyTimer);
    toastSafetyTimer = null;
  }
  if (toastHideTimer) {
    clearTimeout(toastHideTimer);
    toastHideTimer = null;
  }
  if (toastRemoveTimer) {
    clearTimeout(toastRemoveTimer);
    toastRemoveTimer = null;
  }
}

/**
 * Dismisses the floating Shadow DOM subtitle status toast.
 */
export function dismissSubtitleToast(immediate = false): void {
  clearToastTimers();
  if (!subtitleToast) return;

  const pill = toastShadow?.querySelector('.mars-toast');
  if (immediate || !pill) {
    subtitleToast.remove();
    subtitleToast = null;
    toastShadow = null;
    currentToastIconType = null;
    return;
  }

  pill.classList.add('is-hiding');
  toastRemoveTimer = setTimeout(() => {
    subtitleToast?.remove();
    subtitleToast = null;
    toastShadow = null;
    currentToastIconType = null;
    toastRemoveTimer = null;
  }, 300);
}

function ensureSubtitleToast(): void {
  if (typeof document === 'undefined' || !document.documentElement) return;
  if (subtitleToast && toastShadow) {
    const existingPill = toastShadow.querySelector('.mars-toast');
    if (existingPill) existingPill.classList.remove('is-hiding');
    return;
  }

  currentToastIconType = null;
  subtitleToast = document.createElement('div');
  subtitleToast.id = 'mars-subtitle-toast';
  subtitleToast.setAttribute('data-mars-ui', 'true');
  subtitleToast.style.cssText = [
    'all: initial',
    'position: fixed',
    'top: 20px',
    'left: 50%',
    'transform: translateX(-50%)',
    'z-index: 2147483647',
    'display: block',
  ].join(';');

  toastShadow = subtitleToast.attachShadow({ mode: 'open' });
  toastShadow.innerHTML = `
    <style>
      :host {
        all: initial;
        position: fixed;
        top: 20px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 2147483647;
        font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
      }
      @keyframes marsSpin {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
      }
      .mars-toast {
        position: relative;
        overflow: hidden;
        display: inline-flex;
        align-items: center;
        gap: 9px;
        padding: 9px 16px 11px;
        border-radius: 999px;
        background: linear-gradient(145deg, rgba(15, 11, 30, 0.96), rgba(26, 16, 53, 0.96));
        backdrop-filter: blur(10px);
        border: 1px solid rgba(139, 92, 246, 0.35);
        color: #e2e0ef;
        font-size: 13px;
        font-weight: 500;
        line-height: 1.3;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.5);
        cursor: pointer;
        transition: opacity 0.3s ease;
        white-space: nowrap;
        user-select: none;
      }
      .mars-toast.is-hiding {
        opacity: 0;
      }
      .mars-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
      }
      .mars-svg {
        display: block;
      }
      .mars-spin {
        color: #a78bfa;
        animation: marsSpin 0.9s linear infinite;
      }
      .mars-success {
        color: #34d399;
      }
      .mars-error {
        color: #f87171;
      }
      .mars-label {
        color: #e2e0ef;
      }
      .mars-progress-track {
        position: absolute;
        left: 0;
        right: 0;
        bottom: 0;
        height: 3px;
        background: rgba(255, 255, 255, 0.08);
      }
      .mars-progress-bar {
        height: 100%;
        width: 0%;
        background: linear-gradient(90deg, #8b5cf6, #34d399);
        transition: width 0.25s ease;
      }
    </style>
    <div class="mars-toast" title="Klik untuk menutup notifikasi ini">
      <span class="mars-icon" id="mars-toast-icon"></span>
      <span class="mars-label" id="mars-toast-label"></span>
      <div class="mars-progress-track" id="mars-toast-progress-track">
        <div class="mars-progress-bar" id="mars-toast-progress-bar"></div>
      </div>
    </div>
  `;

  const pill = toastShadow.querySelector('.mars-toast');
  pill?.addEventListener('click', () => dismissSubtitleToast(false));
  document.documentElement.appendChild(subtitleToast);
}

/**
 * Displays or updates the floating Shadow DOM subtitle translation status toast.
 */
export function showSubtitleStatus(
  text: string,
  progress: number | null = null,
  isSuccess = false,
  isError = false,
): void {
  clearToastTimers();
  ensureSubtitleToast();

  if (!toastShadow) return;

  const iconEl = toastShadow.getElementById('mars-toast-icon');
  const labelEl = toastShadow.getElementById('mars-toast-label');
  const progressTrackEl = toastShadow.getElementById('mars-toast-progress-track');
  const progressBarEl = toastShadow.getElementById('mars-toast-progress-bar');

  const iconType: ToastIconType = isError ? 'error' : isSuccess ? 'success' : 'spinner';
  if (iconEl && iconType !== currentToastIconType) {
    iconEl.innerHTML = TOAST_ICONS[iconType];
    currentToastIconType = iconType;
  }

  const hasProgress =
    progress !== null && progress !== undefined && Number.isFinite(Number(progress));
  if (hasProgress) {
    const clamped = Math.max(0, Math.min(100, Math.round(Number(progress))));
    if (labelEl) labelEl.textContent = `${text} (${clamped}%)`;
    if (progressTrackEl) progressTrackEl.style.display = 'block';
    if (progressBarEl) progressBarEl.style.width = `${clamped}%`;
  } else {
    if (labelEl) labelEl.textContent = String(text ?? '');
    if (progressTrackEl) progressTrackEl.style.display = 'none';
    if (progressBarEl) progressBarEl.style.width = '0%';
  }

  if (isSuccess || isError) {
    toastHideTimer = setTimeout(() => {
      dismissSubtitleToast(false);
    }, 3000);
  } else {
    // Safety timer: Jika lebih dari 40 detik tidak ada update, otomatis tutup toast
    toastSafetyTimer = setTimeout(() => {
      dismissSubtitleToast(false);
    }, 40000);
  }
}

/**
 * Parses WebVTT / SRT-style subtitle text into translatable items and structural blocks.
 */
export function parseVTT(content: string): ParsedVTTResult {
  const lines = content.split('\n');
  const items: TranslateItem[] = [];
  const structure: ParsedVTTBlock[] = [];
  let idCounter = 0;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? '';

    if (line.includes('-->')) {
      structure.push({ type: 'time', content: line });

      const textLines: string[] = [];
      let j = i + 1;
      while (j < lines.length && (lines[j] ?? '').trim() !== '') {
        textLines.push(lines[j] ?? '');
        j += 1;
      }

      if (textLines.length > 0) {
        const id = `vtt_${idCounter++}`;
        const originalText = textLines.join('\n');
        items.push({ id, text: originalText });
        structure.push({ type: 'text', id, originalText });
      }
      i = j - 1;
    } else {
      structure.push({ type: 'raw', content: line });
    }
  }

  return { items, structure };
}

/**
 * Reconstructs a WebVTT document from parsed structure blocks and a translated ID map.
 */
export function reconstructVTT(
  structure: ParsedVTTBlock[],
  translatedMap: Record<string, string>,
): string {
  const result: string[] = [];
  for (const block of structure) {
    if (block.type === 'raw' || block.type === 'time') {
      result.push(block.content ?? '');
    } else if (block.type === 'text') {
      const translated = block.id ? translatedMap[block.id] : undefined;
      result.push(translated ?? block.originalText ?? '');
    }
  }
  return result.join('\n');
}

/**
 * Parses YouTube timedtext JSON payload into translatable cue items.
 */
export function parseYouTube(content: string): ParsedYouTubeResult {
  try {
    const data = JSON.parse(content) as YouTubeSubtitleData;
    const items: TranslateItem[] = [];

    if (data.events) {
      data.events.forEach((event, idx) => {
        if (event.segs) {
          const text = event.segs.map((s) => s.utf8).join('');
          if (text.trim()) {
            items.push({ id: `yt_${idx}`, text });
          }
        }
      });
    }
    return { items, data };
  } catch (err) {
    console.error('Gagal parse YouTube subtitle', err);
    return { items: [], data: null };
  }
}

/**
 * Reconstructs YouTube timedtext JSON from parsed data and a translated ID map.
 */
export function reconstructYouTube(
  data: YouTubeSubtitleData | null,
  translatedMap: Record<string, string>,
): string {
  if (!data || !data.events) return JSON.stringify(data);

  data.events.forEach((event, idx) => {
    if (event.segs && event.segs.length > 0) {
      const id = `yt_${idx}`;
      const translated = translatedMap[id];
      if (translated && event.segs[0]) {
        event.segs[0].utf8 = translated;
        event.segs.length = 1;
      }
    }
  });

  return JSON.stringify(data);
}

/**
 * Translates parsed subtitle cue items in chunks of `MAX_BATCH_SIZE`.
 */
export async function translateSubtitleChunks(
  items: TranslateItem[],
  _url: string,
  callbacks: SubtitleTranslatorCallbacks = {},
): Promise<Record<string, string>> {
  lastTranslateAborted = false;
  const apiClient = callbacks.apiClient ?? defaultApi;
  const chunkSize = MAX_BATCH_SIZE;
  const translatedMap: Record<string, string> = {};

  let completed = 0;
  let consecutiveErrors = 0;

  for (let i = 0; i < items.length; i += chunkSize) {
    const chunk = items.slice(i, i + chunkSize);

    const progress = Math.round((completed / items.length) * 100);
    showSubtitleStatus('Menerjemahkan Subtitle...', progress);

    try {
      const response = await apiClient.translateBatch(chunk, 'subtitle');
      if (response && response.results) {
        if (response.translation_profile && response.model) {
          callbacks.onTranslationProfile?.(response.translation_profile, response.model);
        }
        response.results.forEach((res) => {
          translatedMap[res.id] = res.translated_text;
        });

        // Respons parsial tidak boleh menghapus cue yang tidak dikembalikan backend.
        chunk.forEach((item) => {
          if (!(item.id in translatedMap)) {
            translatedMap[item.id] = item.text;
          }
        });
        consecutiveErrors = 0;
      } else {
        chunk.forEach((item) => {
          translatedMap[item.id] = item.text;
        });
        consecutiveErrors += 1;
      }
    } catch (err) {
      console.error('[Mars Translator] Gagal translate chunk', err);
      chunk.forEach((c) => {
        translatedMap[c.id] = c.text;
      });
      consecutiveErrors += 1;
    }

    if (consecutiveErrors >= 2) {
      console.warn(
        '[Mars Translator] Backend server tidak merespons. Menghentikan batch translation.',
      );
      lastTranslateAborted = true;
      abortedTranslationMaps.add(translatedMap);
      showSubtitleStatus('Server Backend Mati / Offline', null, false, true);

      items.slice(i + chunkSize).forEach((item) => {
        translatedMap[item.id] = item.text;
      });
      break;
    }

    completed += chunk.length;
  }

  return translatedMap;
}

/**
 * Detects the current video platform from hostname.
 */
export function detectPlatformFromHost(hostname: string = location.hostname): string {
  if (hostname.includes('youtube.com') || hostname.includes('youtu.be')) return 'youtube';
  if (hostname.includes('vimeo.com')) return 'vimeo';
  if (hostname.includes('frontendmasters.com')) return 'frontendmasters';
  if (hostname.includes('udemy.com')) return 'udemy';
  if (hostname.includes('coursera.org')) return 'coursera';
  if (hostname.includes('netflix.com')) return 'netflix';
  return 'generic';
}

/**
 * Scans video and subtitle track diagnostic state on the current page.
 */
export function scanVideoInfo(): VideoSubtitleInfo {
  const win = getMarsWindow();
  const tracks: VideoSubtitleTrackInfo[] = [];

  const info: VideoSubtitleInfo = {
    platform: win.marsVideoInfo?.platform || detectPlatformFromHost(),
    videoCount: document.querySelectorAll('video').length,
    subtitleDetected: false,
    subtitleFormat: win.marsVideoInfo?.subtitleFormat || null,
    subtitleLoadMethod: win.marsVideoInfo?.subtitleLoadMethod || null,
    subtitleStatus: win.marsSubtitleDetected ? 'done' : 'idle',
    tracks,
    interceptorPresent: Boolean(win._marsSubtitleInterceptorInjected),
  };

  document.querySelectorAll('track').forEach((t) => {
    const src = t.getAttribute('src') || '';
    tracks.push({
      lang: t.getAttribute('srclang') || '',
      kind: t.getAttribute('kind') || '',
      label: t.getAttribute('label') || '',
      src,
      isTranslated: t.getAttribute('data-mars-translated') === 'true',
      format: src.match(/\.(\w+)(\?|#|$)/)?.[1] || 'unknown',
    });
  });

  if (info.tracks.length > 0) info.subtitleDetected = true;
  if (win.marsVideoInfo?.subtitleDetected) info.subtitleDetected = true;
  if (info.subtitleFormat && !info.subtitleLoadMethod) {
    info.subtitleLoadMethod = 'track';
  }

  return info;
}

/**
 * Translates an HTML5 `<track>` element's VTT source and replaces `src` with a Blob URL.
 */
export async function processTrackElement(
  track: HTMLTrackElement,
  callbacks: SubtitleTranslatorCallbacks = {},
): Promise<void> {
  const currentStatus = track.getAttribute('data-mars-translated');
  if (
    currentStatus === 'processing' ||
    currentStatus === 'true' ||
    currentStatus === 'restored'
  ) {
    return;
  }

  const src = track.getAttribute('src');
  if (!src) return;

  if (!src.includes('.vtt')) {
    if (track.kind !== 'subtitles' && track.kind !== 'captions') return;
  }

  track.setAttribute('data-mars-translated', 'processing');

  if (!track.hasAttribute('data-mars-original-src')) {
    track.setAttribute('data-mars-original-src', src);
  }

  const video = track.closest('video') || document.querySelector('video');
  let wasPlaying = false;

  if (video && !video.paused) {
    wasPlaying = true;
    video.pause();
  }

  const win = getMarsWindow();
  win.marsSubtitleDetected = true;
  win.marsSubtitleDetectedType = 'vtt (track)';
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsVideoInfo.subtitleDetected = true;
  win.marsVideoInfo.subtitleFormat = 'vtt';
  win.marsVideoInfo.subtitleLoadMethod = 'track';
  win.marsVideoInfo.subtitleStatus = 'translating';

  showSubtitleStatus('Pre-Fetch Subtitle HTML5...', 0);

  try {
    const absoluteSrc = new URL(src, location.href).toString();
    const response = await fetch(absoluteSrc);
    if (!response.ok) throw new Error('Gagal fetch file subtitle');

    const content = await response.text();

    const parsed = parseVTT(content);
    if (parsed.items.length === 0) {
      track.setAttribute('data-mars-translated', 'empty');
      showSubtitleStatus('Subtitle kosong', null, false, true);
      if (wasPlaying && video) video.play().catch(() => {});
      return;
    }

    const translatedMap = await translateSubtitleChunks(
      parsed.items,
      absoluteSrc,
      callbacks,
    );
    const translatedContent = reconstructVTT(parsed.structure, translatedMap);

    const blob = new Blob([translatedContent], { type: 'text/vtt' });
    const blobUrl = URL.createObjectURL(blob);

    const previousBlobUrl = track.getAttribute('data-mars-blob-url');
    if (previousBlobUrl) {
      URL.revokeObjectURL(previousBlobUrl);
    }

    track.setAttribute('src', blobUrl);
    track.setAttribute('data-mars-blob-url', blobUrl);
    track.setAttribute('data-mars-translated', 'true');
    const aborted = abortedTranslationMaps.has(translatedMap);
    win.marsVideoInfo.subtitleStatus = aborted ? 'error' : 'done';

    if (!aborted) {
      showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
    }
  } catch (err) {
    console.error('[Mars Translator] Gagal memproses <track> subtitle:', err);
    track.setAttribute('data-mars-translated', 'error');
    win.marsVideoInfo.subtitleStatus = 'error';
    showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);
  }

  if (wasPlaying && video) {
    video.play().catch(() => {});
  }
}

/**
 * Observes existing and newly added `<track>` elements for subtitle translation.
 */
export function setupTrackInterceptor(
  callbacks: SubtitleTranslatorCallbacks = {},
): MutationObserver | null {
  if (typeof document === 'undefined') return null;

  if (!document.documentElement) {
    window.addEventListener(
      'DOMContentLoaded',
      () => {
        setupTrackInterceptor(callbacks);
      },
      { once: true },
    );
    return null;
  }

  document.querySelectorAll('track').forEach((track) => {
    void processTrackElement(track as HTMLTrackElement, callbacks);
  });

  const observer = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      if (mutation.type === 'childList') {
        mutation.addedNodes.forEach((node) => {
          const el = node as Element;
          if (el.tagName && el.tagName.toLowerCase() === 'track') {
            void processTrackElement(el as HTMLTrackElement, callbacks);
          } else if (el.querySelectorAll) {
            el.querySelectorAll('track').forEach((track) => {
              void processTrackElement(track as HTMLTrackElement, callbacks);
            });
          }
        });
      } else if (
        mutation.type === 'attributes' &&
        (mutation.target as Element).tagName &&
        (mutation.target as Element).tagName.toLowerCase() === 'track'
      ) {
        if (mutation.attributeName === 'src') {
          const trackEl = mutation.target as HTMLTrackElement;
          const status = trackEl.getAttribute('data-mars-translated');
          if (status !== 'true' && status !== 'processing' && status !== 'restored') {
            void processTrackElement(trackEl, callbacks);
          }
        }
      }
    }
  });

  observer.observe(document.documentElement, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['src'],
  });

  return observer;
}

/**
 * Pre-fetches Frontend Masters transcript lines into backend and local caches.
 */
export async function scrapeFrontendMastersTranscript(
  callbacks: SubtitleTranslatorCallbacks = {},
): Promise<void> {
  if (fmTranscriptScraped) return;
  if (!location.hostname.includes('frontendmasters.com')) return;

  const transcriptLines = document.querySelectorAll('div.transcripts a.line');
  if (transcriptLines.length < 5) return;

  fmTranscriptScraped = true;
  console.log(
    `[Mars Translator] 🕵️ Menemukan ${transcriptLines.length} baris transcript Frontend Masters. Memulai Pre-Fetch...`,
  );

  showSubtitleStatus('Menyedot Transcript Video...', 0);

  const items: TranslateItem[] = [];
  transcriptLines.forEach((el, idx) => {
    const text = (el as HTMLElement).innerText;
    if (text && text.trim()) {
      items.push({ id: `fm_tr_${idx}`, text });
    }
  });

  if (items.length === 0) {
    fmTranscriptScraped = false;
    return;
  }

  try {
    const translatedMap = await translateSubtitleChunks(
      items,
      'frontendmasters_transcript',
      callbacks,
    );

    if (callbacks.onPrefillCache) {
      items.forEach((item) => {
        const translatedText = translatedMap[item.id];
        if (translatedText) {
          callbacks.onPrefillCache?.(item.text, translatedText);
        }
      });
    }

    if (!abortedTranslationMaps.has(translatedMap)) {
      showSubtitleStatus('Transcript Tersimpan di Cache (0 Latency Siap)!', 100, true);
      console.log(
        '[Mars Translator] ✅ Seluruh transcript Frontend Masters berhasil di-cache.',
      );
    }
  } catch (err) {
    console.error('[Mars Translator] Gagal mem-pre-fetch transcript:', err);
    showSubtitleStatus('Gagal cache transcript', null, false, true);
    fmTranscriptScraped = false;
  }
}

/**
 * Restores original subtitle tracks and enables interceptor passthrough.
 */
export async function restoreSubtitle(): Promise<void> {
  clearSubtitleCache();
  window.postMessage(
    { type: 'MARS_ENABLE_PASSTHROUGH', duration: '15000', token: sessionToken },
    '*',
  );

  await new Promise((r) => setTimeout(r, 100));

  if (typeof document !== 'undefined') {
    const tracks = document.querySelectorAll('track[data-mars-translated]');
    tracks.forEach((track) => {
      const originalSrc = track.getAttribute('data-mars-original-src');
      const blobUrl = track.getAttribute('data-mars-blob-url');
      track.setAttribute('data-mars-translated', 'restored');
      if (originalSrc) {
        track.setAttribute('src', originalSrc);
      }
      if (blobUrl) URL.revokeObjectURL(blobUrl);
      track.removeAttribute('data-mars-original-src');
      track.removeAttribute('data-mars-blob-url');
    });
  }

  const win = getMarsWindow();
  win.marsSubtitleDetected = false;
  win.marsSubtitleDetectedType = null;
  win.marsVideoInfo = {};
}

/**
 * Injects the MAIN-world subtitle interceptor script via WXT's `injectScript`.
 */
export async function injectSubtitleInterceptor(): Promise<void> {
  if (typeof document === 'undefined') return;
  if (document.getElementById('mars-subtitle-interceptor')) return;

  const win = getMarsWindow();
  win.marsVideoInfo = win.marsVideoInfo || {};

  try {
    await injectScript('/interceptor.js', {
      keepInDom: false,
      modifyScript: (script) => {
        script.id = 'mars-subtitle-interceptor';
        script.dataset.marsToken = sessionToken;
      },
    });
    console.log('[Mars Translator] 💉 Interceptor script disuntikkan ke halaman.');
  } catch (error) {
    console.warn('[Mars Translator] Gagal menyuntikkan interceptor:', error);
  }
}

/**
 * Initializes subtitle interception, track observation, transcript scraping, and message listeners.
 * Returns a cleanup callback to tear down observers, timers, and listeners.
 */
export function initSubtitleTranslator(
  callbacks: SubtitleTranslatorCallbacks = {},
): () => void {
  const win = getMarsWindow();
  win.marsVideoInfo = win.marsVideoInfo || {};
  win.marsSubtitleDetected = win.marsSubtitleDetected ?? false;
  win.marsSubtitleDetectedType = win.marsSubtitleDetectedType ?? null;

  void injectSubtitleInterceptor();

  const messageListener = async (event: MessageEvent): Promise<void> => {
    if (event.source !== window || !event.data) return;
    if (!sessionToken || event.data.token !== sessionToken) return;

    if (event.data.type === 'MARS_TRANSLATE_SUBTITLE') {
      const { url, content, subtitleType } = event.data as {
        url: string;
        content: string;
        subtitleType: string;
      };
      console.log(
        `[Mars Translator] 📝 Memproses subtitle (${subtitleType}) untuk: ${url}`,
      );

      try {
        let parsedItems: TranslateItem[] = [];
        let structure: ParsedVTTBlock[] | null = null;
        let parsedData: YouTubeSubtitleData | null = null;

        if (subtitleType === 'vtt') {
          const parsed = parseVTT(content);
          parsedItems = parsed.items;
          structure = parsed.structure;
        } else if (subtitleType === 'youtube') {
          const parsed = parseYouTube(content);
          parsedItems = parsed.items;
          parsedData = parsed.data;
        }

        if (parsedItems.length === 0) {
          window.postMessage(
            {
              type: 'MARS_SUBTITLE_TRANSLATED',
              originalUrl: url,
              translatedContent: content,
              token: sessionToken,
            },
            '*',
          );
          return;
        }

        win.marsSubtitleDetected = true;
        win.marsSubtitleDetectedType = subtitleType;

        showSubtitleStatus('Memulai Pre-Fetch Subtitle...', 0);

        const translatedMap = await translateSubtitleChunks(
          parsedItems,
          url,
          callbacks,
        );

        let translatedContent = content;
        if (subtitleType === 'vtt' && structure) {
          translatedContent = reconstructVTT(structure, translatedMap);
        } else if (subtitleType === 'youtube') {
          translatedContent = reconstructYouTube(parsedData, translatedMap);
        }

        if (!abortedTranslationMaps.has(translatedMap)) {
          showSubtitleStatus('Subtitle Diterjemahkan', 100, true);
        }

        window.postMessage(
          {
            type: 'MARS_SUBTITLE_TRANSLATED',
            originalUrl: url,
            translatedContent,
            token: sessionToken,
          },
          '*',
        );
      } catch (err) {
        console.error('[Mars Translator] Error saat memproses subtitle:', err);
        showSubtitleStatus('Gagal menerjemahkan subtitle', null, false, true);

        window.postMessage(
          {
            type: 'MARS_SUBTITLE_TRANSLATED',
            originalUrl: url,
            translatedContent: content,
            token: sessionToken,
          },
          '*',
        );
      }
    }
  };

  window.addEventListener('message', messageListener);
  const trackObserver = setupTrackInterceptor(callbacks);

  let fmIntervalId: ReturnType<typeof setInterval> | null = null;
  if (location.hostname.includes('frontendmasters.com')) {
    fmIntervalId = setInterval(() => {
      void scrapeFrontendMastersTranscript(callbacks);
    }, 3000);
  }

  const g = globalThis as typeof globalThis & {
    chrome?: Partial<WxtBrowser>;
    browser?: Partial<WxtBrowser>;
  };
  const runtime = (g.chrome ?? g.browser)?.runtime;
  type RuntimeOnMessageListener = Parameters<
    WxtBrowser['runtime']['onMessage']['addListener']
  >[0];
  const runtimeMessageListener: RuntimeOnMessageListener = (
    rawMessage,
    _sender,
    sendResponse,
  ) => {
    const message = rawMessage as { type?: string } | undefined;
    if (message?.type === MESSAGE_TYPES.CHECK_SUBTITLE_STATUS) {
      const info = scanVideoInfo();

      info.detected = Boolean(win.marsSubtitleDetected || info.subtitleDetected);
      info.type =
        win.marsSubtitleDetectedType ||
        (info.subtitleDetected ? info.subtitleFormat || 'unknown' : 'unknown');

      sendResponse(info);
      return false;
    }

    if (message?.type === MESSAGE_TYPES.RESTORE_SUBTITLE) {
      restoreSubtitle()
        .then(() => {
          sendResponse({ ok: true });
        })
        .catch((err: unknown) => {
          sendResponse({
            ok: false,
            error: err instanceof Error ? err.message : String(err),
          });
        });
      return true;
    }

    return false;
  };

  runtime?.onMessage?.addListener(runtimeMessageListener);

  return () => {
    window.removeEventListener('message', messageListener);
    trackObserver?.disconnect();
    if (fmIntervalId) {
      clearInterval(fmIntervalId);
      fmIntervalId = null;
    }
    runtime?.onMessage?.removeListener(runtimeMessageListener);
    dismissSubtitleToast(true);
  };
}
