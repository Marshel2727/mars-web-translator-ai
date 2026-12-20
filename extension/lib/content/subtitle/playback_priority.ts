import type { TimedSubtitleItem } from './shared';

/**
 * Finds the primary `<video>` element on the page, preferring playing, visible, and larger players.
 */
export function getActiveVideoElement(): HTMLVideoElement | null {
  if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') {
    return null;
  }

  const videos = Array.from(document.querySelectorAll('video')) as HTMLVideoElement[];
  if (videos.length === 0) return null;
  if (videos.length === 1) return videos[0] ?? null;

  let best: HTMLVideoElement | null = null;
  let bestScore = -1;

  for (const video of videos) {
    let score = 0;

    const isPlaying =
      video.paused === false &&
      video.ended !== true &&
      (typeof video.readyState !== 'number' || video.readyState > 0);
    if (isPlaying) {
      score += 1_000_000;
    }

    let area = 0;
    if (typeof video.getBoundingClientRect === 'function') {
      try {
        const rect = video.getBoundingClientRect();
        if (rect && rect.width > 0 && rect.height > 0) {
          area = rect.width * rect.height;
          score += 100_000 + Math.min(area, 500_000);
        }
      } catch {
        // Ignore mock/detached DOM errors.
      }
    } else if (typeof video.videoWidth === 'number' && video.videoWidth > 0) {
      score += 100_000 + Math.min(video.videoWidth * (video.videoHeight || 1), 500_000);
    }

    if (typeof video.currentTime === 'number' && video.currentTime > 0) {
      score += 1_000;
    }
    if (typeof video.duration === 'number' && Number.isFinite(video.duration) && video.duration > 0) {
      score += 500;
    }

    if (score > bestScore) {
      bestScore = score;
      best = video;
    }
  }

  return best ?? videos[0] ?? null;
}

/**
 * Orders timed subtitle cues so cues at or after `Math.max(0, currentTimeMs - lookbehindMs)`
 * come first (preserving relative order), followed by earlier cues (`0 .. threshold`),
 * while preserving natural order for items without `startMs`.
 */
export function orderItemsByPlaybackTime<T extends TimedSubtitleItem>(
  items: T[],
  currentTimeMs: number,
  lookbehindMs = 5000,
): T[] {
  if (items.length <= 1) return [...items];

  const safeCurrentMs = Number.isFinite(currentTimeMs) ? currentTimeMs : 0;
  const safeLookbehindMs = Number.isFinite(lookbehindMs) ? Math.max(0, lookbehindMs) : 5000;
  const thresholdMs = Math.max(0, safeCurrentMs - safeLookbehindMs);

  let hasAnyTimed = false;
  for (const item of items) {
    if (typeof item.startMs === 'number' && Number.isFinite(item.startMs)) {
      hasAnyTimed = true;
      break;
    }
  }

  if (!hasAnyTimed || thresholdMs <= 0) {
    return [...items];
  }

  const upcoming: T[] = [];
  const earlier: T[] = [];
  const untimed: T[] = [];

  for (const item of items) {
    if (typeof item.startMs !== 'number' || !Number.isFinite(item.startMs)) {
      untimed.push(item);
    } else if (item.startMs >= thresholdMs) {
      upcoming.push(item);
    } else {
      earlier.push(item);
    }
  }

  return [...upcoming, ...earlier, ...untimed];
}
