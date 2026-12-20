export type SubtitleFormatType = 'youtube' | 'youtube-xml' | 'vtt';

const SUBTITLE_EXTENSION_RE = /\.(vtt|srt|sbv|ass|ssa|sub|idx)(\?|#|$)/i;
const SUBTITLE_URL_QUICK_RE =
  /timedtext|caption|subtitle|\.(?:vtt|srt|sbv|ass|ssa|sub|idx)(?:[?#]|$)/i;
const YOUTUBE_XSSI_PREFIX_RE = /^\)\]\}'\s*/;

/**
 * Strips YouTube's optional XSSI protection prefix (`)]}'`) before JSON parsing.
 */
export function stripYouTubeXssiPrefix(payload: string): string {
  return String(payload || '')
    .trimStart()
    .replace(YOUTUBE_XSSI_PREFIX_RE, '')
    .trimStart();
}

/**
 * Determines whether a URL looks like a subtitle endpoint and returns its candidate format.
 * Uses a fast zero-allocation pre-check regex before lowercasing for <all_urls> hot paths.
 */
export function getSubtitleType(url: string): SubtitleFormatType | null {
  if (!url || typeof url !== 'string') return null;
  if (!SUBTITLE_URL_QUICK_RE.test(url)) return null;

  const lowerUrl = url.toLowerCase();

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
  const cleaned = stripYouTubeXssiPrefix(payload).trim();
  if (!cleaned || !cleaned.startsWith('{')) return false;

  try {
    const parsed = JSON.parse(cleaned) as { events?: unknown } | null;
    return Boolean(parsed && typeof parsed === 'object' && Array.isArray(parsed.events));
  } catch {
    return false;
  }
}

/**
 * Checks if a text payload is a YouTube timedtext XML document (`srv3` / `srv1` / `<transcript>`).
 */
export function isValidYouTubeXmlPayload(payload: string): boolean {
  const trimmed = String(payload || '').trim();
  if (!trimmed || !trimmed.startsWith('<')) return false;
  return (
    /<(?:timedtext|transcript)\b/i.test(trimmed) &&
    /<(?:p|text)\b/i.test(trimmed)
  );
}

/**
 * Validates a fetched/XHR subtitle payload against the URL's candidate format.
 * Returns the verified format (`'vtt'`, `'youtube'`, or `'youtube-xml'`), or `null` if not a subtitle.
 */
export function resolveValidatedSubtitleFormat(
  candidateType: SubtitleFormatType | null,
  payload: string,
): SubtitleFormatType | null {
  if (!candidateType) return null;

  if (candidateType === 'youtube' || candidateType === 'youtube-xml') {
    if (isValidYouTubePayload(payload)) return 'youtube';
    if (isValidVttPayload(payload)) return 'vtt';
    if (isValidYouTubeXmlPayload(payload)) return 'youtube-xml';
    return null;
  }

  if (isValidVttPayload(payload)) {
    return 'vtt';
  }

  // Some `/subtitle/` or `caption_data` endpoints return YouTube-style JSON events or XML.
  if (isValidYouTubePayload(payload)) {
    return 'youtube';
  }

  if (isValidYouTubeXmlPayload(payload)) {
    return 'youtube-xml';
  }

  return null;
}

/**
 * Extracts the current YouTube video ID from a URL (watch, shorts, embed, live, youtu.be).
 */
export function extractYouTubeVideoId(
  href: string = typeof location !== 'undefined' ? location.href : '',
): string | null {
  if (!href) return null;
  try {
    const parsed = new URL(href, 'https://www.youtube.com');
    const host = parsed.hostname.toLowerCase();
    if (host.includes('youtu.be')) {
      const seg = parsed.pathname.split('/').filter(Boolean)[0];
      return seg || null;
    }
    if (!host.includes('youtube.com')) return null;

    const vParam = parsed.searchParams.get('v');
    if (vParam) return vParam;

    const pathMatch = parsed.pathname.match(/^\/(?:shorts|embed|live)\/([^/?#]+)/);
    return pathMatch?.[1] ?? null;
  } catch {
    return null;
  }
}

/**
 * Extracts the `v` video ID parameter from a `/api/timedtext` (or subtitle) URL.
 */
export function extractTimedtextVideoId(url: string): string | null {
  if (!url || typeof url !== 'string') return null;
  try {
    const parsed = new URL(url, 'https://www.youtube.com');
    const vParam = parsed.searchParams.get('v');
    return vParam ? vParam.trim() || null : null;
  } catch {
    return null;
  }
}

function isIndonesianLangCode(code: string): boolean {
  const normalized = code.trim().toLowerCase();
  return (
    normalized === 'id' ||
    normalized.startsWith('id-') ||
    normalized.startsWith('id_')
  );
}

/**
 * Returns true if a subtitle/timedtext URL already requests Indonesian (`tlang=id*` or `lang=id*` without `tlang`).
 */
export function isIndonesianSubtitleUrl(url: string): boolean {
  if (!url || typeof url !== 'string') return false;
  try {
    const parsed = new URL(url, 'https://www.youtube.com');
    const tlang = (parsed.searchParams.get('tlang') || '').trim();
    if (tlang) {
      return isIndonesianLangCode(tlang);
    }
    const lang = (parsed.searchParams.get('lang') || '').trim();
    if (lang) {
      return isIndonesianLangCode(lang);
    }
    return false;
  } catch {
    return false;
  }
}
