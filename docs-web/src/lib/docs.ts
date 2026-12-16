import fs from "node:fs";
import path from "node:path";
import { DOCS_NAV, type DocNavItem } from "./navigation";
import { extractHeadings, type DocPage, type TocHeading } from "./docs-types";

export { extractHeadings, type DocPage, type TocHeading };

const CONTENT_DIR = path.join(process.cwd(), "content");
const VALID_SLUGS = new Set(DOCS_NAV.map((item) => item.slug));

interface ParsedDocFile {
  title: string;
  description: string;
  badge: string;
  content: string;
}

function parseFrontmatter(raw: string): ParsedDocFile {
  const normalized = raw.replace(/^\uFEFF/, "").replace(/\r\n/g, "\n");
  const match = normalized.match(/^---\n([\s\S]*?)\n---\n\n?([\s\S]*)$/);
  if (!match) {
    return {
      title: "",
      description: "",
      badge: "",
      content: normalized,
    };
  }

  const meta: Record<string, string> = {};
  for (const line of match[1].split("\n")) {
    const sep = line.indexOf(":");
    if (sep === -1) {
      continue;
    }
    const key = line.slice(0, sep).trim();
    let value = line.slice(sep + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    meta[key] = value;
  }

  return {
    title: meta.title ?? "",
    description: meta.description ?? "",
    badge: meta.badge ?? "",
    content: match[2],
  };
}

export function getAllDocSlugs(): string[] {
  return DOCS_NAV.map((item) => item.slug);
}

export function getDocBySlug(slug: string): DocPage | null {
  if (!VALID_SLUGS.has(slug)) {
    return null;
  }

  const filePath = path.join(CONTENT_DIR, `${slug}.md`);
  if (!fs.existsSync(filePath)) {
    return null;
  }

  const raw = fs.readFileSync(filePath, "utf8");
  const parsed = parseFrontmatter(raw);
  const navMeta = DOCS_NAV.find((item) => item.slug === slug);

  return {
    slug,
    title: parsed.title || navMeta?.title || slug,
    description: parsed.description || navMeta?.description || "",
    badge: parsed.badge,
    content: parsed.content,
    headings: extractHeadings(parsed.content),
  };
}

export function getPrevNextDocs(slug: string): {
  prev: DocNavItem | null;
  next: DocNavItem | null;
} {
  const index = DOCS_NAV.findIndex((item) => item.slug === slug);
  if (index === -1) {
    return { prev: null, next: null };
  }

  return {
    prev: index > 0 ? DOCS_NAV[index - 1] : null,
    next: index < DOCS_NAV.length - 1 ? DOCS_NAV[index + 1] : null,
  };
}
