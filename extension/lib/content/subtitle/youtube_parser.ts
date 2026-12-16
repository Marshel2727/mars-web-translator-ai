import type { TranslateItem } from '~/utils/types';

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
