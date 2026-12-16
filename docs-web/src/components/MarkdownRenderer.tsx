import { isValidElement, type ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  AlertTriangle,
  Info,
  Lightbulb,
  OctagonAlert,
  ShieldAlert,
} from "lucide-react";
import { MarkdownAsync, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { codeToHtml } from "shiki";
import { CodeBlock } from "@/components/CodeBlock";
import { slugifyHeading } from "@/lib/utils";

interface MarkdownRendererProps {
  content: string;
}

interface HastNode {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
}

function getHastText(node: HastNode | undefined): string {
  if (!node) return "";
  if (node.type === "text" && typeof node.value === "string") {
    return node.value;
  }
  if (!Array.isArray(node.children)) return "";
  return node.children.map(getHastText).join("");
}

function getCodeLanguage(properties: Record<string, unknown> | undefined): string {
  const classNames = properties?.className;
  if (Array.isArray(classNames)) {
    for (const item of classNames) {
      if (typeof item === "string" && item.startsWith("language-")) {
        return item.slice("language-".length).trim();
      }
    }
  } else if (typeof classNames === "string") {
    const match = classNames.match(/language-([^\s]+)/);
    if (match) return match[1].trim();
  }
  return "text";
}

async function highlightCodeSafe(code: string, lang: string): Promise<string | undefined> {
  try {
    return await codeToHtml(code, {
      lang: lang || "text",
      themes: {
        light: "github-light",
        dark: "tokyo-night",
      },
      defaultColor: false,
    });
  } catch {
    try {
      return await codeToHtml(code, {
        lang: "text",
        themes: {
          light: "github-light",
          dark: "tokyo-night",
        },
        defaultColor: false,
      });
    } catch {
      return undefined;
    }
  }
}

function rehypeDocsEnhancements() {
  return async (tree: HastNode) => {
    const seenHeadingIds = new Map<string, number>();
    const codeTasks: Array<() => Promise<void>> = [];

    const walk = (node: HastNode) => {
      if (node.type === "element") {
        if (node.tagName === "h2" || node.tagName === "h3") {
          const text = getHastText(node);
          const baseId = slugifyHeading(text) || "section";
          const nextCount = (seenHeadingIds.get(baseId) ?? 0) + 1;
          seenHeadingIds.set(baseId, nextCount);
          const id = nextCount === 1 ? baseId : `${baseId}-${nextCount}`;

          node.properties = {
            ...(node.properties ?? {}),
            id,
          };
        }

        if (node.tagName === "blockquote") {
          const firstParagraph = node.children?.find(
            (child) => child.type === "element" && child.tagName === "p"
          );
          if (
            firstParagraph &&
            Array.isArray(firstParagraph.children) &&
            firstParagraph.children.length > 0
          ) {
            const firstChild = firstParagraph.children[0];
            if (
              firstChild.type === "text" &&
              typeof firstChild.value === "string"
            ) {
              const calloutMatch = firstChild.value.match(
                /^\[!(NOTE|IMPORTANT|WARNING|TIP|CAUTION)\]\s*(?:\r?\n)?/i
              );
              if (calloutMatch) {
                const kind = calloutMatch[1].toLowerCase();
                node.properties = {
                  ...(node.properties ?? {}),
                  dataCallout: kind,
                };
                const remainder = firstChild.value.slice(calloutMatch[0].length);
                if (remainder.length > 0) {
                  firstChild.value = remainder;
                } else {
                  firstParagraph.children.shift();
                  while (
                    firstParagraph.children[0]?.type === "element" &&
                    firstParagraph.children[0]?.tagName === "br"
                  ) {
                    firstParagraph.children.shift();
                  }
                  if (
                    firstParagraph.children[0]?.type === "text" &&
                    typeof firstParagraph.children[0]?.value === "string"
                  ) {
                    firstParagraph.children[0].value =
                      firstParagraph.children[0].value.replace(/^\s+/, "");
                  }
                }
              }
            }
          }
        }

        if (node.tagName === "pre") {
          const codeNode = node.children?.find(
            (child) => child.type === "element" && child.tagName === "code"
          );

          if (codeNode) {
            const rawCode = getHastText(codeNode).replace(/\n$/, "");
            const lang = getCodeLanguage(codeNode.properties);

            codeTasks.push(async () => {
              const highlightedHtml = await highlightCodeSafe(rawCode, lang);
              node.properties = {
                ...(node.properties ?? {}),
                dataCode: rawCode,
                dataLanguage: lang,
                ...(highlightedHtml ? { dataHighlightedHtml: highlightedHtml } : {}),
              };
            });
          }
        }
      }

      if (Array.isArray(node.children)) {
        for (const child of node.children) {
          walk(child);
        }
      }
    };

    walk(tree);
    await Promise.all(codeTasks.map((run) => run()));
  };
}

function extractFallbackText(children: ReactNode): string {
  if (typeof children === "string") return children.replace(/\n$/, "");
  if (typeof children === "number") return String(children);
  if (Array.isArray(children)) return children.map(extractFallbackText).join("");
  if (isValidElement<{ children?: ReactNode }>(children)) {
    return extractFallbackText(children.props.children);
  }
  return "";
}

function isSafeHref(href: string | undefined): href is string {
  if (!href) return false;
  const trimmed = href.trim();
  if (!trimmed) return false;
  if (
    trimmed.startsWith("/") ||
    trimmed.startsWith("#") ||
    trimmed.startsWith("./") ||
    trimmed.startsWith("../")
  ) {
    return !trimmed.startsWith("//");
  }
  try {
    const parsed = new URL(trimmed);
    return (
      parsed.protocol === "http:" ||
      parsed.protocol === "https:" ||
      parsed.protocol === "mailto:"
    );
  } catch {
    return false;
  }
}

function isSafeImageSrc(src: string): boolean {
  const trimmed = src.trim();
  if (!trimmed) return false;
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) {
    return true;
  }
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

type CalloutKind = "note" | "important" | "warning" | "tip" | "caution";

const CALLOUT_CONFIG: Record<
  CalloutKind,
  {
    label: string;
    containerClass: string;
    headerClass: string;
    Icon: typeof Info;
  }
> = {
  note: {
    label: "Catatan",
    containerClass:
      "border-sky-500/30 bg-sky-500/[0.07] dark:border-sky-400/25 dark:bg-sky-400/[0.07]",
    headerClass: "text-sky-700 dark:text-sky-300",
    Icon: Info,
  },
  important: {
    label: "Penting",
    containerClass:
      "border-violet-500/35 bg-violet-500/[0.08] dark:border-violet-400/30 dark:bg-violet-500/[0.1]",
    headerClass: "text-violet-700 dark:text-violet-300",
    Icon: ShieldAlert,
  },
  warning: {
    label: "Peringatan",
    containerClass:
      "border-amber-500/35 bg-amber-500/[0.08] dark:border-amber-400/30 dark:bg-amber-400/[0.08]",
    headerClass: "text-amber-700 dark:text-amber-300",
    Icon: AlertTriangle,
  },
  tip: {
    label: "Tips",
    containerClass:
      "border-emerald-500/35 bg-emerald-500/[0.08] dark:border-emerald-400/30 dark:bg-emerald-400/[0.08]",
    headerClass: "text-emerald-700 dark:text-emerald-300",
    Icon: Lightbulb,
  },
  caution: {
    label: "Perhatian",
    containerClass:
      "border-rose-500/35 bg-rose-500/[0.08] dark:border-rose-400/30 dark:bg-rose-400/[0.08]",
    headerClass: "text-rose-700 dark:text-rose-300",
    Icon: OctagonAlert,
  },
};

const markdownComponents: Components = {
  h2: ({ id, children, ...props }) => (
    <h2
      id={id}
      className="scroll-mt-24 text-xl sm:text-2xl font-semibold tracking-tight text-primary mt-10 sm:mt-12 mb-4 pb-2.5 border-b border-border/70 first:mt-0"
      {...props}
    >
      {children}
    </h2>
  ),
  h3: ({ id, children, ...props }) => (
    <h3
      id={id}
      className="scroll-mt-24 text-base sm:text-lg font-semibold tracking-tight text-primary mt-7 sm:mt-8 mb-3"
      {...props}
    >
      {children}
    </h3>
  ),
  p: ({ children, ...props }) => (
    <p className="my-4 text-[15px] leading-7 text-primary/90" {...props}>
      {children}
    </p>
  ),
  ul: ({ children, ...props }) => (
    <ul
      className="my-4 list-disc pl-6 space-y-2 text-[15px] leading-7 text-primary/90 marker:text-accent/80"
      {...props}
    >
      {children}
    </ul>
  ),
  ol: ({ children, ...props }) => (
    <ol
      className="my-4 list-decimal pl-6 space-y-2 text-[15px] leading-7 text-primary/90 marker:text-accent marker:font-semibold"
      {...props}
    >
      {children}
    </ol>
  ),
  li: ({ children, ...props }) => (
    <li className="pl-1" {...props}>
      {children}
    </li>
  ),
  hr: ({ ...props }) => (
    <hr className="my-10 border-border/70" {...props} />
  ),
  pre: ({ node, children }) => {
    const props = (node?.properties ?? {}) as Record<string, unknown>;
    const code =
      typeof props.dataCode === "string"
        ? props.dataCode
        : extractFallbackText(children);
    const language =
      typeof props.dataLanguage === "string" ? props.dataLanguage : "text";
    const highlightedHtml =
      typeof props.dataHighlightedHtml === "string"
        ? props.dataHighlightedHtml
        : undefined;

    return (
      <div className="my-5 not-prose">
        <CodeBlock
          code={code}
          language={language}
          highlightedHtml={highlightedHtml}
        />
      </div>
    );
  },
  code: ({ className, children, ...props }) => (
    <code
      className={
        className ??
        "rounded-md border border-border bg-elevated px-1.5 py-0.5 font-mono text-[0.84em] font-medium text-primary"
      }
      {...props}
    >
      {children}
    </code>
  ),
  a: ({ href, children, ...props }) => {
    const linkClass =
      "font-medium text-accent underline decoration-accent/40 underline-offset-4 transition-colors hover:text-accent-hover hover:decoration-accent-hover";

    if (!isSafeHref(href)) {
      return <span className="font-medium text-primary">{children}</span>;
    }

    const isInternalRoute = href.startsWith("/") && !href.startsWith("//");
    if (isInternalRoute) {
      return (
        <Link href={href} className={linkClass}>
          {children}
        </Link>
      );
    }

    const isExternal =
      href.startsWith("http://") || href.startsWith("https://");

    return (
      <a
        href={href}
        target={isExternal ? "_blank" : undefined}
        rel={isExternal ? "noopener noreferrer" : undefined}
        className={linkClass}
        {...props}
      >
        {children}
      </a>
    );
  },
  blockquote: ({ node, children, ...props }) => {
    const nodeProps = (node?.properties ?? {}) as Record<string, unknown>;
    const rawKind =
      typeof nodeProps.dataCallout === "string"
        ? nodeProps.dataCallout.toLowerCase()
        : undefined;

    const restProps = { ...props } as Record<string, unknown>;
    delete restProps["data-callout"];

    if (rawKind && rawKind in CALLOUT_CONFIG) {
      const config = CALLOUT_CONFIG[rawKind as CalloutKind];
      const Icon = config.Icon;

      return (
        <aside
          aria-label={config.label}
          className={`not-prose my-6 rounded-xl border px-4 py-3.5 text-sm leading-relaxed text-primary/90 ${config.containerClass}`}
        >
          <div
            className={`mb-1.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider ${config.headerClass}`}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{config.label}</span>
          </div>
          <div className="[&>p]:my-0 [&>p+p]:mt-2 [&>ul]:my-2 [&>ul]:list-disc [&>ul]:pl-5 [&>ul]:space-y-1">
            {children}
          </div>
        </aside>
      );
    }

    return (
      <blockquote
        className="my-6 rounded-r-xl border-l-2 border-accent bg-surface/75 px-4 py-3 text-sm leading-relaxed text-muted [&>p]:my-0"
        {...restProps}
      >
        {children}
      </blockquote>
    );
  },
  table: ({ children, ...props }) => (
    <div className="my-6 overflow-x-auto rounded-xl border border-border bg-surface/75 not-prose">
      <table className="w-full border-collapse text-left text-sm" {...props}>
        {children}
      </table>
    </div>
  ),
  thead: ({ children, ...props }) => (
    <thead className="border-b border-border bg-elevated/80" {...props}>
      {children}
    </thead>
  ),
  th: ({ children, ...props }) => (
    <th
      className="px-3 py-2.5 sm:px-4 sm:py-3 text-[11px] sm:text-xs font-semibold uppercase tracking-wider text-muted first:whitespace-nowrap"
      {...props}
    >
      {children}
    </th>
  ),
  td: ({ children, ...props }) => (
    <td
      className="border-t border-border/60 px-3 py-2.5 sm:px-4 sm:py-3 text-xs sm:text-sm leading-relaxed text-primary/90 align-top"
      {...props}
    >
      {children}
    </td>
  ),
  img: ({ src, alt }) => {
    const resolvedSrc = typeof src === "string" ? src : "";
    const caption = typeof alt === "string" ? alt : "";

    if (resolvedSrc === "/images/architecture-flow") {
      return (
        <span className="not-prose my-6 block overflow-hidden rounded-2xl border border-border bg-surface/85 shadow-sm">
          <Image
            src="/images/architecture-light.jpg"
            alt={caption || "Diagram Alur Arsitektur End-to-End"}
            width={1408}
            height={768}
            unoptimized
            loading="eager"
            className="block dark:hidden w-full h-auto"
          />
          <Image
            src="/images/architecture-dark.jpg"
            alt={caption || "Diagram Alur Arsitektur End-to-End"}
            width={1408}
            height={768}
            unoptimized
            loading="eager"
            className="hidden dark:block w-full h-auto"
          />
          {caption && (
            <span className="block border-t border-border/70 bg-elevated/60 px-4 py-2.5 text-center text-xs text-muted">
              {caption}
            </span>
          )}
        </span>
      );
    }

    if (!isSafeImageSrc(resolvedSrc)) {
      return null;
    }

    const isExternal =
      resolvedSrc.startsWith("http://") || resolvedSrc.startsWith("https://");

    return (
      <span className="not-prose my-6 block overflow-hidden rounded-2xl border border-border bg-surface/85 shadow-sm">
        <Image
          src={resolvedSrc}
          alt={caption}
          width={1408}
          height={768}
          sizes="(max-width: 768px) 100vw, 768px"
          unoptimized={isExternal}
          className="block w-full h-auto"
        />
        {caption && (
          <span className="block border-t border-border/70 bg-elevated/60 px-4 py-2.5 text-center text-xs text-muted">
            {caption}
          </span>
        )}
      </span>
    );
  },
};

export async function MarkdownRenderer({ content }: MarkdownRendererProps) {
  return (
    <div className="prose prose-slate dark:prose-invert max-w-none prose-p:leading-relaxed prose-p:text-primary/90 prose-li:text-primary/90 prose-strong:text-primary prose-code:before:content-none prose-code:after:content-none">
      <MarkdownAsync
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeDocsEnhancements]}
        components={markdownComponents}
      >
        {content}
      </MarkdownAsync>
    </div>
  );
}
