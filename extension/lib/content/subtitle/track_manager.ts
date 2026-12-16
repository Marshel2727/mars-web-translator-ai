import { api as defaultApi } from '~/utils/api';
import {
  MAX_BATCH_SIZE,
  MAX_BATCH_TOTAL_CHARS,
  MAX_TRANSLATE_ITEM_CHARS,
} from '~/utils/constants';
import type {
  TranslateItem,
  VideoSubtitleInfo,
  VideoSubtitleTrackInfo,
} from '~/utils/types';
import {
  abortedTranslationMaps,
  clearSubtitleCache,
  getMarsWindow,
  getSessionToken,
  type SubtitleTranslatorCallbacks,
} from './shared';
import { showSubtitleStatus } from './toast_ui';
import { parseVTT, reconstructVTT } from './vtt_parser';

let fmScrapedHref: string | null = null;
let lastTranslateAborted = false;

/**
 * Returns whether the most recent `translateSubtitleChunks` call aborted early due to backend errors.
 */
export function didLastTranslateAbort(): boolean {
  return lastTranslateAborted;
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
  const translatableItems: TranslateItem[] = [];
  for (const item of items) {
    if (!item.text || item.text.length > MAX_TRANSLATE_ITEM_CHARS) {
      translatedMap[item.id] = item.text;
    } else {
      translatableItems.push(item);
    }
  }

  let cursor = 0;
  while (cursor < translatableItems.length) {
    const chunk: TranslateItem[] = [];
    let chunkChars = 0;
    while (cursor < translatableItems.length && chunk.length < chunkSize) {
      const nextItem = translatableItems[cursor]!;
      if (chunk.length > 0 && chunkChars + nextItem.text.length > MAX_BATCH_TOTAL_CHARS) {
        break;
      }
      chunk.push(nextItem);
      chunkChars += nextItem.text.length;
      cursor += 1;
    }

    const progress = Math.round((completed / translatableItems.length) * 100);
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

      translatableItems.slice(cursor).forEach((item) => {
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
    subtitleStatus:
      win.marsVideoInfo?.subtitleStatus || (win.marsSubtitleDetected ? 'done' : 'idle'),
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

  if (!src.toLowerCase().includes('.vtt')) {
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
    const aborted = abortedTranslationMaps.has(translatedMap);
    if (aborted) {
      track.setAttribute('data-mars-translated', 'error');
      win.marsVideoInfo.subtitleStatus = 'error';
    } else {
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
      win.marsVideoInfo.subtitleStatus = 'done';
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
): Pick<MutationObserver, 'disconnect'> | null {
  if (typeof document === 'undefined') return null;

  if (!document.documentElement) {
    let deferredObserver: Pick<MutationObserver, 'disconnect'> | null = null;
    let disposed = false;
    const onDomReady = (): void => {
      if (disposed) return;
      deferredObserver = setupTrackInterceptor(callbacks);
    };
    window.addEventListener('DOMContentLoaded', onDomReady, { once: true });
    return {
      disconnect(): void {
        disposed = true;
        window.removeEventListener('DOMContentLoaded', onDomReady);
        deferredObserver?.disconnect();
        deferredObserver = null;
      },
    };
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
  const currentHref = location.href;
  if (fmScrapedHref === currentHref) return;
  if (!location.hostname.includes('frontendmasters.com')) return;

  const transcriptLines = document.querySelectorAll('div.transcripts a.line');
  if (transcriptLines.length < 5) return;

  fmScrapedHref = currentHref;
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
    fmScrapedHref = null;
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
    } else {
      fmScrapedHref = null;
    }
  } catch (err) {
    console.error('[Mars Translator] Gagal mem-pre-fetch transcript:', err);
    showSubtitleStatus('Gagal cache transcript', null, false, true);
    fmScrapedHref = null;
  }
}

/**
 * Restores original subtitle tracks and enables interceptor passthrough.
 */
export async function restoreSubtitle(): Promise<void> {
  clearSubtitleCache();
  window.postMessage(
    { type: 'MARS_ENABLE_PASSTHROUGH', duration: '15000', token: getSessionToken() },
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

  fmScrapedHref = null;
  const win = getMarsWindow();
  win.marsSubtitleDetected = false;
  win.marsSubtitleDetectedType = null;
  win.marsVideoInfo = {};
}
