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
    .replace(/[`*_~]/g, "")
    .trim();
}

export function extractHeadings(markdown: string): TocHeading[] {
  const lines = markdown.split(/\r?\n/);
  const headings: TocHeading[] = [];
  const seenIds = new Map<string, number>();
  let inCodeBlock = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("```") || trimmed.startsWith("~~~")) {
      inCodeBlock = !inCodeBlock;
      continue;
    }

    if (inCodeBlock) {
      continue;
    }

    const match = trimmed.match(/^(#{2,3})\s+(.+?)\s*#*$/);
    if (!match) {
      continue;
    }

    const level = match[1].length as 2 | 3;
    const rawText = match[2].trim();
    const text = cleanHeadingText(rawText);
    const baseId = slugifyHeading(rawText) || "section";

    const nextCount = (seenIds.get(baseId) ?? 0) + 1;
    seenIds.set(baseId, nextCount);
    const id = nextCount === 1 ? baseId : `${baseId}-${nextCount}`;

    headings.push({ id, text, level });
  }

  return headings;
}
