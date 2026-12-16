import { slugifyHeading } from "./utils";

export interface TocHeading {
  id: string;
  text: string;
  level: 2 | 3;
}

export interface DocPage {
  slug: string;
  title: string;
  description: string;
  badge: string;
  content: string;
  headings: TocHeading[];
}

function cleanHeadingText(raw: string): string {
  return raw
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/(\*\*|__)(?=\S)(.+?)(?<=\S)\1/g, "$2")
    .replace(/(^|[\s(])([*_])(?=\S)(.+?)(?<=\S)\2(?=$|[\s).,!?:;])/g, "$1$3")
    .replace(/~~(?=\S)(.+?)(?<=\S)~~/g, "$1")
    .trim();
}

export function extractHeadings(markdown: string): TocHeading[] {
  const lines = markdown.split(/\r?\n/);
  const headings: TocHeading[] = [];
  const seenIds = new Map<string, number>();
  let activeFence: { char: string; length: number } | null = null;

  for (const line of lines) {
    const trimmed = line.trim();
    const fenceMatch = trimmed.match(/^(`{3,}|~{3,})/);
    if (fenceMatch) {
      const marker = fenceMatch[1];
      const char = marker[0];
      const length = marker.length;
      if (!activeFence) {
        activeFence = { char, length };
        continue;
      }
      if (
        char === activeFence.char &&
        length >= activeFence.length &&
        trimmed.slice(length).trim() === ""
      ) {
        activeFence = null;
        continue;
      }
    }

    if (activeFence) {
      continue;
    }

    const match = trimmed.match(/^(#{2,3})\s+(.+?)\s*#*$/);
    if (!match) {
      continue;
    }

    const level = match[1].length as 2 | 3;
    const rawText = match[2].trim();
    const text = cleanHeadingText(rawText);
    const baseId = slugifyHeading(text) || "section";

    const nextCount = (seenIds.get(baseId) ?? 0) + 1;
    seenIds.set(baseId, nextCount);
    const id = nextCount === 1 ? baseId : `${baseId}-${nextCount}`;

    headings.push({ id, text, level });
  }

  return headings;
}
