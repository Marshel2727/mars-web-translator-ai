import type { TranslateItem } from '~/utils/types';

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

/**
 * Parses WebVTT / SRT-style subtitle text into translatable items and structural blocks.
 */
export function parseVTT(content: string): ParsedVTTResult {
  const lines = String(content ?? '')
    .replace(/\r\n?/g, '\n')
    .split('\n');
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
