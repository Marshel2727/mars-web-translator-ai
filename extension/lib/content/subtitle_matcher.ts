export type SubtitleFormatType = 'youtube' | 'vtt';

const SUBTITLE_EXTENSION_RE = /\.(vtt|srt|sbv|ass|ssa|sub|idx)(\?|#|$)/i;

/**
 * Determines whether a URL looks like a subtitle endpoint and returns its candidate format.
 * Avoids matching bare `.json` or `cc` substrings that cause false positives on non-subtitle APIs.
 */
export function getSubtitleType(url: string): SubtitleFormatType | null {
  const rawUrl = String(url || '');
  if (!rawUrl) return null;

  const lowerUrl = rawUrl.toLowerCase();

  if (lowerUrl.includes('/api/timedtext')) {
    return 'youtube';
  }

  if (SUBTITLE_EXTENSION_RE.test(lowerUrl)) {
    return 'vtt';
  }

  if (
    lowerUrl.includes('youtube.com') &&
    (lowerUrl.includes('timedtext') ||
      lowerUrl.includes('caption') ||
      lowerUrl.includes('subtitle'))
  ) {
    return 'youtube';
  }

  if (lowerUrl.includes('/subtitle/') || lowerUrl.includes('caption_data')) {
    return 'vtt';
  }

  return null;
}

/**
 * Checks if a text payload contains valid WebVTT or SRT-style subtitle markers.
 */
export function isValidVttPayload(payload: string): boolean {
  const trimmed = String(payload || '').trim();
  if (!trimmed) return false;
  return /^WEBVTT\b/i.test(trimmed) || /-->/.test(trimmed);
}

/**
 * Checks if a text payload is a YouTube timedtext JSON object containing an `events` array.
 */
export function isValidYouTubePayload(payload: string): boolean {
  const trimmed = String(payload || '').trim();
  if (!trimmed || !trimmed.startsWith('{')) return false;

  try {
    const parsed = JSON.parse(trimmed) as { events?: unknown } | null;
    return Boolean(parsed && typeof parsed === 'object' && Array.isArray(parsed.events));
  } catch {
    return false;
  }
}

/**
 * Validates a fetched/XHR subtitle payload against the URL's candidate format.
 * Returns the verified format (`'vtt'` or `'youtube'`), or `null` if the payload is not a subtitle.
 */
export function resolveValidatedSubtitleFormat(
  candidateType: SubtitleFormatType | null,
  payload: string,
): SubtitleFormatType | null {
  if (!candidateType) return null;

  if (candidateType === 'youtube') {
    return isValidYouTubePayload(payload) ? 'youtube' : null;
  }

  if (isValidVttPayload(payload)) {
    return 'vtt';
  }

  // Some `/subtitle/` or `caption_data` endpoints return YouTube-style JSON events.
  if (isValidYouTubePayload(payload)) {
    return 'youtube';
  }

  return null;
}
