import { getActiveVideoElement } from './playback_priority';
import type { TimedSubtitleItem } from './shared';

export const TIMED_OVERLAY_ID = 'mars-yt-caption-overlay';
export const TIMED_OVERLAY_STYLE_ID = 'mars-yt-overlay-style';
export const TIMED_OVERLAY_ACTIVE_CLASS = 'mars-yt-overlay-active';

const PLAYER_MOUNT_SELECTOR = '#movie_player, .html5-video-player';
const CC_BUTTON_SELECTOR = '.ytp-subtitles-button';
const SYNC_INTERVAL_MS = 100;
const FALLBACK_CUE_MAX_MS = 5000;
const LAST_CUE_FALLBACK_MS = 4000;
const LONG_CUE_SINGLE_LINE_CHARS = 60;
const GAP_COVERAGE_WINDOW_MS = 10000;

interface NormalizedOverlayCue {
  id: string;
  startMs: number;
  endMs: number;
  originalText: string;
}

export interface TimedCaptionOverlayController {
  setCues: (items: TimedSubtitleItem[], videoId: string | null) => void;
  setTranslation: (id: string, translatedText: string) => void;
  setEnabled: (enabled: boolean) => void;
  hasTimedCuesForVideo: (videoId: string | null) => boolean;
  isHandlingCurrentPlayback: () => boolean;
  syncNow: () => void;
  clear: () => void;
  dispose: () => void;
}

const OVERLAY_CSS = `
#movie_player.${TIMED_OVERLAY_ACTIVE_CLASS} .ytp-caption-window-container,
.html5-video-player.${TIMED_OVERLAY_ACTIVE_CLASS} .ytp-caption-window-container {
  opacity: 0 !important;
  visibility: hidden !important;
}
#${TIMED_OVERLAY_ID} {
  position: absolute;
  left: 50%;
  bottom: 10%;
  transform: translateX(-50%);
  z-index: 60;
  max-width: 82%;
  pointer-events: none;
  text-align: center;
  display: none;
  padding: 5px 12px;
  border-radius: 6px;
  background: rgba(8, 8, 8, 0.78);
  color: #ffffff;
  font-family: "YouTube Noto", Roboto, Arial, Helvetica, sans-serif;
  font-size: clamp(15px, 2.2vw, 24px);
  line-height: 1.38;
  font-weight: 500;
  white-space: pre-line;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.85);
  box-sizing: border-box;
}
`.trim();

function normalizeCues(items: TimedSubtitleItem[]): NormalizedOverlayCue[] {
  const timed: Array<{
    id: string;
    startMs: number;
    endMs?: number;
    originalText: string;
    order: number;
  }> = [];

  items.forEach((item, order) => {
    const text = String(item.text ?? '').trim();
    if (!text) return;
    if (typeof item.startMs !== 'number' || !Number.isFinite(item.startMs) || item.startMs < 0) {
      return;
    }
    const startMs = Math.round(item.startMs);
    const endMs =
      typeof item.endMs === 'number' && Number.isFinite(item.endMs) && item.endMs > startMs
        ? Math.round(item.endMs)
        : undefined;
    timed.push({ id: item.id, startMs, endMs, originalText: text, order });
  });

  timed.sort((a, b) => (a.startMs !== b.startMs ? a.startMs - b.startMs : a.order - b.order));

  const normalized: NormalizedOverlayCue[] = timed.map((cue, idx) => {
    const nextCue = timed[idx + 1];
    let resolvedEndMs = cue.endMs;
    if (resolvedEndMs === undefined) {
      if (nextCue && nextCue.startMs > cue.startMs) {
        resolvedEndMs = Math.min(nextCue.startMs, cue.startMs + FALLBACK_CUE_MAX_MS);
      } else {
        resolvedEndMs = cue.startMs + LAST_CUE_FALLBACK_MS;
      }
    }
    return {
      id: cue.id,
      startMs: cue.startMs,
      endMs: Math.max(cue.startMs + 250, resolvedEndMs),
      originalText: cue.originalText,
    };
  });

  // Clamp excessive YouTube rolling ASR overlaps so at most 2 consecutive cues overlap at any point.
  for (let i = 0; i < normalized.length; i += 1) {
    const cue = normalized[i]!;
    const secondNext = normalized[i + 2];
    if (secondNext && secondNext.startMs > cue.startMs) {
      cue.endMs = Math.min(cue.endMs, secondNext.startMs);
    }
  }

  return normalized;
}

function formatActiveTranslations(texts: string[]): string {
  const distinct: string[] = [];
  for (const raw of texts) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    if (distinct[distinct.length - 1] === trimmed) continue;
    distinct.push(trimmed);
  }
  if (distinct.length === 0) return '';
  const latest = distinct[distinct.length - 1]!;
  if (distinct.length === 1 || latest.length >= LONG_CUE_SINGLE_LINE_CHARS) {
    return latest;
  }
  const previous = distinct[distinct.length - 2]!;
  return `${previous}\n${latest}`;
}

/**
 * Creates a timed Indonesian caption overlay mounted inside YouTube's player container
 * (`#movie_player` / `.html5-video-player`), synced directly to `video.currentTime`
 * to eliminate English flashes, mixed-line rolling ASR flicker, and duplicate DOM mutations.
 */
export function createTimedCaptionOverlay(): TimedCaptionOverlayController {
  let cues: NormalizedOverlayCue[] = [];
  const cueById = new Map<string, NormalizedOverlayCue>();
  const translations = new Map<string, string>();
  let currentVideoId: string | null = null;
  let enabled = false;
  let disposed = false;

  let mountedPlayer: Element | null = null;
  let overlayEl: HTMLElement | null = null;
  let styleEl: HTMLStyleElement | null = null;
  let lastRenderedText = '';

  let boundVideo: HTMLVideoElement | null = null;
  let syncIntervalId: ReturnType<typeof setInterval> | null = null;
  let ccObserver: MutationObserver | null = null;
  let observedCcButton: Element | null = null;
  let cachedCcTurnedOff = false;

  function readCcTurnedOff(ccBtn: Element | null): boolean {
    return Boolean(ccBtn && ccBtn.getAttribute?.('aria-pressed') === 'false');
  }

  function isCcTurnedOff(): boolean {
    if (observedCcButton && observedCcButton.isConnected !== false) {
      return cachedCcTurnedOff;
    }
    if (typeof document === 'undefined' || typeof document.querySelector !== 'function') {
      return false;
    }
    try {
      const ccBtn = document.querySelector(CC_BUTTON_SELECTOR);
      cachedCcTurnedOff = readCcTurnedOff(ccBtn);
      return cachedCcTurnedOff;
    } catch {
      return false;
    }
  }

  function ensureStyleInjected(): void {
    if (
      disposed ||
      typeof document === 'undefined' ||
      typeof document.createElement !== 'function'
    ) {
      return;
    }
    const existing =
      typeof document.getElementById === 'function'
        ? (document.getElementById(TIMED_OVERLAY_STYLE_ID) as HTMLStyleElement | null)
        : null;
    if (existing) {
      styleEl = existing;
      return;
    }
    const mountTarget = document.head || document.documentElement;
    if (!mountTarget || typeof mountTarget.appendChild !== 'function') return;

    const style = document.createElement('style');
    style.id = TIMED_OVERLAY_STYLE_ID;
    style.textContent = OVERLAY_CSS;
    mountTarget.appendChild(style);
    styleEl = style;
  }

  function resolvePlayerContainer(): Element | null {
    if (typeof document === 'undefined') return null;
    if (typeof document.querySelector === 'function') {
      try {
        const player = document.querySelector(PLAYER_MOUNT_SELECTOR);
        if (player) return player;
      } catch {
        // Ignore selector errors in minimal DOM environments.
      }
    }
    const video = getActiveVideoElement();
    return video?.parentElement || null;
  }

  function setPlayerOverlayClass(player: Element | null, active: boolean): void {
    if (!player) return;
    const classList = (player as { classList?: DOMTokenList }).classList;
    if (classList && typeof classList.add === 'function' && typeof classList.remove === 'function') {
      if (active) {
        classList.add(TIMED_OVERLAY_ACTIVE_CLASS);
      } else {
        classList.remove(TIMED_OVERLAY_ACTIVE_CLASS);
      }
    }
  }

  function ensureOverlayMounted(): HTMLElement | null {
    if (
      disposed ||
      typeof document === 'undefined' ||
      typeof document.createElement !== 'function'
    ) {
      return null;
    }
    const player = resolvePlayerContainer();
    if (!player) return null;

    ensureStyleInjected();

    if (mountedPlayer && mountedPlayer !== player) {
      setPlayerOverlayClass(mountedPlayer, false);
      overlayEl?.remove?.();
      overlayEl = null;
      mountedPlayer = null;
      lastRenderedText = '';
    }

    if (!overlayEl) {
      const existing =
        typeof document.getElementById === 'function'
          ? (document.getElementById(TIMED_OVERLAY_ID) as HTMLElement | null)
          : null;
      if (existing) {
        overlayEl = existing;
      } else {
        const el = document.createElement('div');
        el.id = TIMED_OVERLAY_ID;
        el.setAttribute?.('data-mars-ui', 'true');
        el.setAttribute?.('aria-live', 'off');
        overlayEl = el;
      }
    }

    if (mountedPlayer !== player && typeof player.appendChild === 'function') {
      player.appendChild(overlayEl);
      mountedPlayer = player;
    }

    return overlayEl;
  }

  function hideOverlayAndRestoreNative(): void {
    if (overlayEl) {
      if (overlayEl.style) {
        overlayEl.style.display = 'none';
      }
      if (lastRenderedText !== '') {
        overlayEl.textContent = '';
        lastRenderedText = '';
      }
    }
    setPlayerOverlayClass(mountedPlayer, false);
  }

  function stopSyncInterval(): void {
    if (syncIntervalId !== null) {
      clearInterval(syncIntervalId);
      syncIntervalId = null;
    }
  }

  function startSyncIntervalIfPlaying(): void {
    if (disposed || !enabled || cues.length === 0 || isCcTurnedOff()) {
      stopSyncInterval();
      return;
    }
    const video = boundVideo ?? getActiveVideoElement();
    if (!video || video.paused) {
      stopSyncInterval();
      return;
    }
    if (syncIntervalId === null) {
      syncIntervalId = setInterval(() => {
        syncNow();
      }, SYNC_INTERVAL_MS);
    }
  }

  const onVideoTimeOrSeek = (): void => {
    syncNow();
  };

  const onVideoPlay = (): void => {
    startSyncIntervalIfPlaying();
    syncNow();
  };

  const onVideoPause = (): void => {
    stopSyncInterval();
    syncNow();
  };

  function detachVideoListeners(): void {
    stopSyncInterval();
    if (!boundVideo) return;
    boundVideo.removeEventListener?.('timeupdate', onVideoTimeOrSeek);
    boundVideo.removeEventListener?.('seeked', onVideoTimeOrSeek);
    boundVideo.removeEventListener?.('play', onVideoPlay);
    boundVideo.removeEventListener?.('pause', onVideoPause);
    boundVideo = null;
  }

  function ensureVideoListeners(): HTMLVideoElement | null {
    if (boundVideo && boundVideo.isConnected !== false) {
      return boundVideo;
    }
    const video = getActiveVideoElement();
    if (boundVideo === video) return video;
    detachVideoListeners();
    if (!video || disposed || !enabled || cues.length === 0) return video;
    if (typeof video.addEventListener === 'function') {
      video.addEventListener('timeupdate', onVideoTimeOrSeek);
      video.addEventListener('seeked', onVideoTimeOrSeek);
      video.addEventListener('play', onVideoPlay);
      video.addEventListener('pause', onVideoPause);
      boundVideo = video;
    }
    return video;
  }

  function detachCcObserver(): void {
    ccObserver?.disconnect();
    ccObserver = null;
    observedCcButton = null;
    cachedCcTurnedOff = false;
  }

  function ensureCcObserver(): void {
    if (
      disposed ||
      !enabled ||
      cues.length === 0 ||
      typeof document === 'undefined' ||
      typeof document.querySelector !== 'function' ||
      typeof MutationObserver !== 'function'
    ) {
      detachCcObserver();
      return;
    }
    if (ccObserver && observedCcButton && observedCcButton.isConnected !== false) {
      return;
    }
    let ccBtn: Element | null = null;
    try {
      ccBtn = document.querySelector(CC_BUTTON_SELECTOR);
    } catch {
      ccBtn = null;
    }
    if (!ccBtn) {
      detachCcObserver();
      return;
    }
    if (ccObserver && observedCcButton === ccBtn) {
      cachedCcTurnedOff = readCcTurnedOff(ccBtn);
      return;
    }
    detachCcObserver();
    observedCcButton = ccBtn;
    cachedCcTurnedOff = readCcTurnedOff(ccBtn);
    ccObserver = new MutationObserver(() => {
      cachedCcTurnedOff = readCcTurnedOff(observedCcButton);
      syncNow();
    });
    ccObserver.observe(ccBtn, {
      attributes: true,
      attributeFilter: ['aria-pressed'],
    });
  }

  function isGapRegionCoveredByTranslations(currentTimeMs: number): boolean {
    if (translations.size === 0) return false;
    if (translations.size >= cues.length) return true;

    for (const cue of cues) {
      if (
        Math.abs(cue.startMs - currentTimeMs) <= GAP_COVERAGE_WINDOW_MS ||
        Math.abs(cue.endMs - currentTimeMs) <= GAP_COVERAGE_WINDOW_MS
      ) {
        if (translations.has(cue.id)) {
          return true;
        }
      }
    }
    return false;
  }

  function getCurrentTimeMs(video: HTMLVideoElement | null): number {
    if (!video || typeof video.currentTime !== 'number' || !Number.isFinite(video.currentTime)) {
      return 0;
    }
    return Math.max(0, Math.round(video.currentTime * 1000));
  }

  function syncNow(): void {
    if (disposed || !enabled || cues.length === 0) {
      stopSyncInterval();
      hideOverlayAndRestoreNative();
      return;
    }

    if (isCcTurnedOff()) {
      ensureCcObserver();
      stopSyncInterval();
      hideOverlayAndRestoreNative();
      return;
    }

    const video = ensureVideoListeners();
    ensureCcObserver();
    startSyncIntervalIfPlaying();

    const currentTimeMs = getCurrentTimeMs(video);
    const activeCues: NormalizedOverlayCue[] = [];
    for (const cue of cues) {
      if (cue.startMs > currentTimeMs) break;
      if (currentTimeMs < cue.endMs) {
        activeCues.push(cue);
      }
    }

    if (activeCues.length === 0) {
      // Gap between cues: hide overlay pill, keep native container hidden while nearby cues are translated.
      if (overlayEl) {
        if (overlayEl.style) overlayEl.style.display = 'none';
        if (lastRenderedText !== '') {
          overlayEl.textContent = '';
          lastRenderedText = '';
        }
      }
      if (isGapRegionCoveredByTranslations(currentTimeMs)) {
        const el = ensureOverlayMounted();
        if (el && mountedPlayer) {
          setPlayerOverlayClass(mountedPlayer, true);
        }
      } else {
        setPlayerOverlayClass(mountedPlayer, false);
      }
      return;
    }

    const translatedTexts: string[] = [];
    for (const cue of activeCues) {
      const translated = translations.get(cue.id);
      if (translated) {
        translatedTexts.push(translated);
      }
    }

    if (translatedTexts.length === 0) {
      // Landed on an active cue that is NOT yet translated (e.g. seeked ahead): temporarily show native captions.
      hideOverlayAndRestoreNative();
      return;
    }

    const el = ensureOverlayMounted();
    if (!el) return;

    setPlayerOverlayClass(mountedPlayer, true);
    const displayText = formatActiveTranslations(translatedTexts);
    if (displayText !== lastRenderedText) {
      el.textContent = displayText;
      lastRenderedText = displayText;
    }
    if (el.style) {
      el.style.display = displayText ? 'block' : 'none';
    }
  }

  function setCues(items: TimedSubtitleItem[], videoId: string | null): void {
    if (disposed) return;
    cues = normalizeCues(items);
    cueById.clear();
    for (const cue of cues) {
      cueById.set(cue.id, cue);
    }
    translations.clear();
    currentVideoId = videoId;
    lastRenderedText = '';
    if (enabled && cues.length > 0) {
      syncNow();
    } else {
      hideOverlayAndRestoreNative();
    }
  }

  function setTranslation(id: string, translatedText: string): void {
    if (disposed) return;
    const cleaned = String(translatedText ?? '').trim();
    if (!cleaned || !cueById.has(id)) return;
    translations.set(id, cleaned);

    if (!enabled) return;
    const cue = cueById.get(id)!;
    const currentTimeMs = getCurrentTimeMs(
      boundVideo && boundVideo.isConnected !== false ? boundVideo : getActiveVideoElement(),
    );
    if (
      (cue.startMs <= currentTimeMs && currentTimeMs < cue.endMs) ||
      Math.abs(cue.startMs - currentTimeMs) <= 1500
    ) {
      syncNow();
    }
  }

  function setEnabled(nextEnabled: boolean): void {
    if (disposed) return;
    enabled = Boolean(nextEnabled);
    if (enabled && cues.length > 0) {
      ensureVideoListeners();
      ensureCcObserver();
      syncNow();
    } else {
      detachVideoListeners();
      detachCcObserver();
      hideOverlayAndRestoreNative();
    }
  }

  function hasTimedCuesForVideo(videoId: string | null): boolean {
    return Boolean(videoId && currentVideoId === videoId && cues.length > 0);
  }

  function isHandlingCurrentPlayback(): boolean {
    if (disposed || !enabled || cues.length === 0 || isCcTurnedOff()) {
      return false;
    }
    return translations.size > 0;
  }

  function clear(): void {
    enabled = false;
    cues = [];
    cueById.clear();
    translations.clear();
    currentVideoId = null;
    detachVideoListeners();
    detachCcObserver();
    hideOverlayAndRestoreNative();
    overlayEl?.remove?.();
    overlayEl = null;
    mountedPlayer = null;
    lastRenderedText = '';
  }

  function dispose(): void {
    clear();
    disposed = true;
    styleEl?.remove?.();
    styleEl = null;
  }

  return {
    setCues,
    setTranslation,
    setEnabled,
    hasTimedCuesForVideo,
    isHandlingCurrentPlayback,
    syncNow,
    clear,
    dispose,
  };
}
