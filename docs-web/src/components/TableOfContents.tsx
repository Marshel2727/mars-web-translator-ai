"use client";

import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ChevronDown, List } from "lucide-react";
import type { TocHeading } from "@/lib/docs-types";
import { cn } from "@/lib/utils";

interface TableOfContentsProps {
  headings: TocHeading[];
  variant?: "desktop" | "mobile";
}

const HEADING_OFFSET_PX = 112;

export function TableOfContents({
  headings,
  variant = "desktop",
}: TableOfContentsProps) {
  const shouldReduceMotion = useReducedMotion();
  const [activeId, setActiveId] = useState<string>(headings[0]?.id ?? "");
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileScrollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (mobileScrollTimerRef.current) {
        clearTimeout(mobileScrollTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (headings.length === 0) return;

    let rafId = 0;

    const updateActiveHeading = () => {
      rafId = 0;

      const elements = headings
        .map((heading) => document.getElementById(heading.id))
        .filter((el): el is HTMLElement => el !== null);

      if (elements.length === 0) return;

      const atBottom =
        window.innerHeight + window.scrollY >=
        document.documentElement.scrollHeight - 4;
      if (atBottom) {
        setActiveId(elements[elements.length - 1].id);
        return;
      }

      let currentId = elements[0].id;
      for (const el of elements) {
        if (el.getBoundingClientRect().top <= HEADING_OFFSET_PX) {
          currentId = el.id;
        } else {
          break;
        }
      }
      setActiveId(currentId);
    };

    const scheduleUpdate = () => {
      if (rafId === 0) {
        rafId = window.requestAnimationFrame(updateActiveHeading);
      }
    };

    scheduleUpdate();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate, { passive: true });

    return () => {
      if (rafId !== 0) {
        window.cancelAnimationFrame(rafId);
      }
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
    };
  }, [headings]);

  if (headings.length === 0) {
    return null;
  }

  const effectiveActiveId = headings.some((h) => h.id === activeId)
    ? activeId
    : (headings[0]?.id ?? "");

  const activeHeading =
    headings.find((h) => h.id === effectiveActiveId) ?? headings[0];

  const handleMobileJump = (
    event: React.MouseEvent<HTMLAnchorElement>,
    headingId: string
  ) => {
    event.preventDefault();
    setActiveId(headingId);
    setMobileOpen(false);
    window.history.replaceState(null, "", `#${headingId}`);

    if (mobileScrollTimerRef.current) {
      clearTimeout(mobileScrollTimerRef.current);
    }

    const delayMs = shouldReduceMotion ? 60 : 220;
    mobileScrollTimerRef.current = setTimeout(() => {
      const target = document.getElementById(headingId);
      if (target) {
        target.scrollIntoView({
          behavior: shouldReduceMotion ? "auto" : "smooth",
          block: "start",
        });
      }
      mobileScrollTimerRef.current = null;
    }, delayMs);
  };

  if (variant === "mobile") {
    return (
      <div className="xl:hidden mb-6 rounded-xl border border-border bg-surface/80 backdrop-blur-md">
        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-expanded={mobileOpen}
          aria-controls="mobile-toc-nav"
          className="flex min-h-11 w-full items-center justify-between gap-3 px-4 py-2.5 text-left text-sm cursor-pointer touch-manipulation"
        >
          <span className="flex min-w-0 items-center gap-2">
            <List className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
            <span className="shrink-0 font-semibold text-primary">
              Di Halaman Ini
            </span>
          </span>
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate text-xs text-muted">
              {activeHeading?.text}
            </span>
            <ChevronDown
              className={cn(
                "h-4 w-4 shrink-0 text-muted transition-transform duration-200",
                mobileOpen && "rotate-180 text-accent"
              )}
              aria-hidden="true"
            />
          </span>
        </button>

        <AnimatePresence initial={false}>
          {mobileOpen && (
            <motion.nav
              id="mobile-toc-nav"
              aria-label="Daftar isi halaman"
              initial={shouldReduceMotion ? { opacity: 1 } : { opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
              transition={
                shouldReduceMotion
                  ? { duration: 0.05 }
                  : { duration: 0.2, ease: [0.22, 1, 0.36, 1] }
              }
              className="overflow-hidden border-t border-border/80"
            >
              <div className="space-y-1 px-4 py-3">
                {headings.map((heading) => {
                  const isActive = effectiveActiveId === heading.id;

                  return (
                    <a
                      key={heading.id}
                      href={`#${heading.id}`}
                      aria-current={isActive ? "location" : undefined}
                      onClick={(event) => handleMobileJump(event, heading.id)}
                      className={cn(
                        "block rounded-lg py-1.5 text-sm leading-snug transition-colors touch-manipulation",
                        heading.level === 3 ? "pl-5 pr-2" : "px-2",
                        isActive
                          ? "bg-accent/10 font-medium text-accent"
                          : "text-muted hover:bg-elevated/70 hover:text-primary"
                      )}
                    >
                      {heading.text}
                    </a>
                  );
                })}
              </div>
            </motion.nav>
          )}
        </AnimatePresence>
      </div>
    );
  }

  return (
    <aside className="hidden xl:block xl:sticky xl:top-24 xl:self-start w-56 2xl:w-60 shrink-0 max-h-[calc(100dvh-7rem)] overflow-y-auto pl-2">
      <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
        Di Halaman Ini
      </p>
      <nav
        aria-label="Daftar isi halaman"
        className="border-l border-border space-y-1"
      >
        {headings.map((heading) => {
          const isActive = effectiveActiveId === heading.id;

          return (
            <a
              key={heading.id}
              href={`#${heading.id}`}
              aria-current={isActive ? "location" : undefined}
              onClick={() => setActiveId(heading.id)}
              className={cn(
                "relative block py-1 text-[13px] leading-snug transition-colors",
                heading.level === 3 ? "pl-5" : "pl-3",
                isActive
                  ? "font-medium text-accent"
                  : "text-muted hover:text-primary"
              )}
            >
              {isActive && (
                <motion.span
                  layoutId="toc-active-indicator"
                  aria-hidden="true"
                  transition={
                    shouldReduceMotion
                      ? { duration: 0 }
                      : { type: "spring", stiffness: 450, damping: 35 }
                  }
                  className="absolute -left-px top-0.5 bottom-0.5 w-0.5 rounded-full bg-accent"
                />
              )}
              <span>{heading.text}</span>
            </a>
          );
        })}
      </nav>
    </aside>
  );
}
