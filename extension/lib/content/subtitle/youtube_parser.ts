import { stripYouTubeXssiPrefix } from '../subtitle_matcher';
import type { TimedSubtitleItem } from './shared';

export interface YouTubeSubtitleSegment {
  utf8?: string;
  tOffsetMs?: number;
  pPenId?: number;
  [key: string]: unknown;
}

export interface YouTubeSubtitleEvent {
  tStartMs?: number;
  dDurationMs?: number;
  segs?: YouTubeSubtitleSegment[];
  [key: string]: unknown;
}

export interface YouTubeSubtitleData {
  events?: YouTubeSubtitleEvent[];
  [key: string]: unknown;
}

export interface ParsedYouTubeResult {
  items: TimedSubtitleItem[];
  data: YouTubeSubtitleData | null;
}

export interface ParsedYouTubeXmlCue {
  id: string;
  start: number;
  end: number;
  openTag: string;
  closeTag: string;
  originalInner: string;
}

export interface ParsedYouTubeXmlResult {
  items: TimedSubtitleItem[];
  raw: string;
  cues: ParsedYouTubeXmlCue[];
}

function decodeXmlEntities(text: string): string {
  return text
    .replace(/&#x([0-9a-f]+);/gi, (_m, hex: string) => {
      const code = Number.parseInt(hex, 16);
      return Number.isFinite(code) ? String.fromCodePoint(code) : '';
    })
    .replace(/&#(\d+);/g, (_m, dec: string) => {
      const code = Number.parseInt(dec, 10);
      return Number.isFinite(code) ? String.fromCodePoint(code) : '';
    })
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&');
}

function encodeXmlEntities(text: string): string {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Parses YouTube timedtext JSON (`json3`) payload into translatable cue items.
 * Handles optional XSSI prefix (`)]}'`) and missing `utf8` segment fields.
 */
export function parseYouTube(content: string): ParsedYouTubeResult {
  try {
    const cleaned = stripYouTubeXssiPrefix(content);
    const data = JSON.parse(cleaned) as YouTubeSubtitleData;
    const items: TimedSubtitleItem[] = [];

    if (Array.isArray(data?.events)) {
      data.events.forEach((event, idx) => {
        if (Array.isArray(event?.segs)) {
          const text = event.segs.map((s) => (typeof s?.utf8 === 'string' ? s.utf8 : '')).join('');
          if (text.trim()) {
            const item: TimedSubtitleItem = { id: `yt_${idx}`, text };
            const rawStart = event.tStartMs;
            if (typeof rawStart === 'number' && Number.isFinite(rawStart) && rawStart >= 0) {
              item.startMs = Math.round(rawStart);
              const rawDuration = event.dDurationMs;
              if (
                typeof rawDuration === 'number' &&
                Number.isFinite(rawDuration) &&
                rawDuration > 0
              ) {
                item.endMs = Math.round(item.startMs + rawDuration);
              }
            }
            items.push(item);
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
  if (!data || !Array.isArray(data.events)) return JSON.stringify(data);

  data.events.forEach((event, idx) => {
    if (Array.isArray(event?.segs) && event.segs.length > 0) {
      const id = `yt_${idx}`;
      const translated = translatedMap[id];
      if (translated && event.segs[0]) {
        const nextSeg: YouTubeSubtitleSegment = { utf8: translated };
        if (event.segs[0].pPenId !== undefined) {
          nextSeg.pPenId = event.segs[0].pPenId;
        }
        event.segs = [nextSeg];
      }
    }
  });

  return JSON.stringify(data);
}

const YOUTUBE_XML_CUE_RE = /(<(p|text)\b[^>]*>)([\s\S]*?)(<\/\2>)/gi;
const XML_ATTR_T_RE = /\bt\s*=\s*["']([^"']+)["']/i;
const XML_ATTR_D_RE = /\bd\s*=\s*["']([^"']+)["']/i;
const XML_ATTR_START_RE = /\bstart\s*=\s*["']([^"']+)["']/i;
const XML_ATTR_DUR_RE = /\bdur\s*=\s*["']([^"']+)["']/i;

function extractXmlTimingMs(
  openTag: string,
  tagName: string,
): { startMs?: number; endMs?: number } {
  const lowerTag = tagName.toLowerCase();
  if (lowerTag === 'p') {
    const tMatch = openTag.match(XML_ATTR_T_RE);
    if (tMatch?.[1]) {
      const ms = Number.parseFloat(tMatch[1]);
      if (Number.isFinite(ms) && ms >= 0) {
        const startMs = Math.round(ms);
        const dMatch = openTag.match(XML_ATTR_D_RE);
        if (dMatch?.[1]) {
          const dMs = Number.parseFloat(dMatch[1]);
          if (Number.isFinite(dMs) && dMs > 0) {
            return { startMs, endMs: Math.round(startMs + dMs) };
          }
        }
        return { startMs };
      }
    }
    const startMatch = openTag.match(XML_ATTR_START_RE);
    if (startMatch?.[1]) {
      const sec = Number.parseFloat(startMatch[1]);
      if (Number.isFinite(sec) && sec >= 0) {
        const startMs = Math.round(sec * 1000);
        const durMatch = openTag.match(XML_ATTR_DUR_RE);
        if (durMatch?.[1]) {
          const durSec = Number.parseFloat(durMatch[1]);
          if (Number.isFinite(durSec) && durSec > 0) {
            return { startMs, endMs: startMs + Math.round(durSec * 1000) };
          }
        }
        return { startMs };
      }
    }
    return {};
  }

  const startMatch = openTag.match(XML_ATTR_START_RE);
  if (startMatch?.[1]) {
    const sec = Number.parseFloat(startMatch[1]);
    if (Number.isFinite(sec) && sec >= 0) {
      const startMs = Math.round(sec * 1000);
      const durMatch = openTag.match(XML_ATTR_DUR_RE);
      if (durMatch?.[1]) {
        const durSec = Number.parseFloat(durMatch[1]);
        if (Number.isFinite(durSec) && durSec > 0) {
          return { startMs, endMs: startMs + Math.round(durSec * 1000) };
        }
      }
      return { startMs };
    }
  }
  const tMatch = openTag.match(XML_ATTR_T_RE);
  if (tMatch?.[1]) {
    const ms = Number.parseFloat(tMatch[1]);
    if (Number.isFinite(ms) && ms >= 0) {
      const startMs = Math.round(ms);
      const dMatch = openTag.match(XML_ATTR_D_RE);
      if (dMatch?.[1]) {
        const dMs = Number.parseFloat(dMatch[1]);
        if (Number.isFinite(dMs) && dMs > 0) {
          return { startMs, endMs: Math.round(startMs + dMs) };
        }
      }
      return { startMs };
    }
  }
  return {};
}

/**
 * Parses YouTube timedtext XML (`srv3` `<p>`/`<s>` or `srv1` `<text>`) into translatable items.
 */
export function parseYouTubeXml(content: string): ParsedYouTubeXmlResult {
  const raw = String(content ?? '');
  const items: TimedSubtitleItem[] = [];
  const cues: ParsedYouTubeXmlCue[] = [];
  let cueIndex = 0;

  YOUTUBE_XML_CUE_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = YOUTUBE_XML_CUE_RE.exec(raw)) !== null) {
    const fullMatch = match[0];
    const openTag = match[1] ?? '';
    const tagName = match[2] ?? '';
    const inner = match[3] ?? '';
    const closeTag = match[4] ?? '';

    const plainText = decodeXmlEntities(inner.replace(/<[^>]+>/g, ''));
    if (!plainText.trim()) continue;

    const id = `ytx_${cueIndex++}`;
    const item: TimedSubtitleItem = { id, text: plainText };
    const timing = extractXmlTimingMs(openTag, tagName);
    if (timing.startMs !== undefined) {
      item.startMs = timing.startMs;
    }
    if (timing.endMs !== undefined) {
      item.endMs = timing.endMs;
    }
    items.push(item);
    cues.push({
      id,
      start: match.index,
      end: match.index + fullMatch.length,
      openTag,
      closeTag,
      originalInner: inner,
    });
  }

  return { items, raw, cues };
}

/**
 * Reconstructs YouTube timedtext XML preserving all outer tags, timing attributes, and XML escaping.
 */
export function reconstructYouTubeXml(
  parsed: ParsedYouTubeXmlResult | null,
  translatedMap: Record<string, string>,
): string {
  if (!parsed || parsed.cues.length === 0) {
    return parsed?.raw ?? '';
  }

  const parts: string[] = [];
  let cursor = 0;

  for (const cue of parsed.cues) {
    parts.push(parsed.raw.slice(cursor, cue.start));
    const translated = translatedMap[cue.id];
    const nextInner = translated ? encodeXmlEntities(translated) : cue.originalInner;
    parts.push(`${cue.openTag}${nextInner}${cue.closeTag}`);
    cursor = cue.end;
  }

  parts.push(parsed.raw.slice(cursor));
  return parts.join('');
}
