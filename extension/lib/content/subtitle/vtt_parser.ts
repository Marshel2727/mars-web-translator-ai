import type { TimedSubtitleItem } from './shared';

export interface ParsedVTTBlock {
  type: 'time' | 'text' | 'raw';
  content?: string;
  id?: string;
  originalText?: string;
}

export interface ParsedVTTResult {
  items: TimedSubtitleItem[];
  structure: ParsedVTTBlock[];
}

const VTT_TIMESTAMP_RE = /^(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?$/;

function parseVttTimestampToken(token: string): number | undefined {
  const match = token.match(VTT_TIMESTAMP_RE);
  if (!match) return undefined;

  const hours = match[1] ? Number.parseInt(match[1], 10) : 0;
  const minutes = Number.parseInt(match[2] ?? '0', 10);
  const seconds = Number.parseInt(match[3] ?? '0', 10);
  const ms = match[4] ? Number.parseInt(match[4].padEnd(3, '0'), 10) : 0;
  if (
    !Number.isFinite(hours) ||
    !Number.isFinite(minutes) ||
    !Number.isFinite(seconds) ||
    !Number.isFinite(ms)
  ) {
    return undefined;
  }
  return (hours * 3600 + minutes * 60 + seconds) * 1000 + ms;
}

function parseVttCueTimingMs(timeLine: string): { startMs?: number; endMs?: number } {
  const arrowIdx = timeLine.indexOf('-->');
  if (arrowIdx === -1) return {};
  const startToken = timeLine.slice(0, arrowIdx).trim().split(/\s+/).pop() ?? '';
  const endToken = timeLine.slice(arrowIdx + 3).trim().split(/\s+/)[0] ?? '';

  const startMs = parseVttTimestampToken(startToken);
  const endMs = parseVttTimestampToken(endToken);

  if (startMs === undefined) return {};
  if (endMs !== undefined && endMs > startMs) {
    return { startMs, endMs };
  }
  return { startMs };
}

/**
 * Parses WebVTT / SRT-style subtitle text into translatable items and structural blocks.
 */
export function parseVTT(content: string): ParsedVTTResult {
  const lines = String(content ?? '')
    .replace(/\r\n?/g, '\n')
    .split('\n');
  const items: TimedSubtitleItem[] = [];
  const structure: ParsedVTTBlock[] = [];
  let idCounter = 0;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? '';

    if (line.includes('-->')) {
      structure.push({ type: 'time', content: line });
      const { startMs, endMs } = parseVttCueTimingMs(line);

      const textLines: string[] = [];
      let j = i + 1;
      while (j < lines.length && (lines[j] ?? '').trim() !== '') {
        textLines.push(lines[j] ?? '');
        j += 1;
      }

      if (textLines.length > 0) {
        const id = `vtt_${idCounter++}`;
        const originalText = textLines.join('\n');
        const item: TimedSubtitleItem = { id, text: originalText };
        if (startMs !== undefined) {
          item.startMs = startMs;
        }
        if (endMs !== undefined) {
          item.endMs = endMs;
        }
        items.push(item);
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
