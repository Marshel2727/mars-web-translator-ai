"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { cn } from "@/lib/utils";

interface CodeBlockProps {
  code: string;
  language?: string;
  highlightedHtml?: string;
  className?: string;
}

export function CodeBlock({
  code,
  language,
  highlightedHtml,
  className,
}: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
      }
    };
  }, []);

  const handleCopy = async () => {
    try {
      let ok = false;
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(code);
        ok = true;
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = code;
        textarea.setAttribute("readonly", "");
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        textarea.style.pointerEvents = "none";
        document.body.appendChild(textarea);
        textarea.select();
        ok = document.execCommand("copy");
        document.body.removeChild(textarea);
      }

      if (ok) {
        setCopied(true);
        if (timeoutRef.current) {
          clearTimeout(timeoutRef.current);
        }
        timeoutRef.current = setTimeout(() => setCopied(false), 1800);
      }
    } catch {
      // Ignore clipboard failures in restricted contexts
    }
  };

  const displayLang = language?.trim() || "text";

  return (
    <div
      className={cn(
        "not-prose my-5 overflow-hidden rounded-xl border border-border bg-code",
        className
      )}
    >
      <div className="flex items-center justify-between border-b border-border bg-elevated/80 px-3 sm:px-4 py-2 text-xs">
        <span className="font-mono font-medium lowercase text-muted">
          {displayLang}
        </span>

        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? "Kode disalin" : "Salin kode"}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-all active:scale-95 touch-manipulation cursor-pointer",
            copied
              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-500"
              : "border-border bg-surface/60 text-muted hover:border-accent/40 hover:text-primary"
          )}
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Disalin</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Salin</span>
            </>
          )}
        </button>
        <span className="sr-only" role="status" aria-live="polite">
          {copied ? "Kode disalin ke clipboard" : ""}
        </span>
      </div>

      {highlightedHtml ? (
        <div
          className="overflow-x-auto p-3 sm:p-4 font-mono text-xs sm:text-[13px] leading-relaxed [&_.shiki]:m-0 [&_.shiki]:!bg-transparent [&_.shiki]:p-0 [&_pre]:m-0 [&_pre]:!bg-transparent [&_pre]:p-0 [&_code]:font-mono"
          dangerouslySetInnerHTML={{ __html: highlightedHtml }}
        />
      ) : (
        <pre className="m-0 overflow-x-auto p-3 sm:p-4 font-mono text-xs sm:text-[13px] leading-relaxed text-primary">
          <code>{code}</code>
        </pre>
      )}
    </div>
  );
}
