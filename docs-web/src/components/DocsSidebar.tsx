"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { BookOpen, ChevronRight, Menu, X } from "lucide-react";
import { DOCS_NAV } from "@/lib/navigation";
import { cn } from "@/lib/utils";

export function DocsSidebar() {
  const pathname = usePathname();
  const shouldReduceMotion = useReducedMotion();
  const [openPathname, setOpenPathname] = useState<string | null>(null);
  const mobileOpen = openPathname === pathname;
  const openDrawer = () => setOpenPathname(pathname);
  const closeDrawer = () => setOpenPathname(null);

  const activeItem =
    DOCS_NAV.find((item) => pathname === `/docs/${item.slug}`) ?? DOCS_NAV[0];

  useEffect(() => {
    if (!mobileOpen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenPathname(null);
      }
    };

    const mediaQuery = window.matchMedia("(min-width: 1024px)");
    const handleMediaChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        setOpenPathname(null);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    mediaQuery.addEventListener("change", handleMediaChange);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
      mediaQuery.removeEventListener("change", handleMediaChange);
    };
  }, [mobileOpen]);

  return (
    <>
      {/* Mobile toggle bar */}
      <div className="w-full lg:hidden">
        <button
          type="button"
          onClick={openDrawer}
          aria-expanded={mobileOpen}
          aria-controls="mobile-docs-drawer"
          className="flex min-h-11 w-full items-center justify-between rounded-xl border border-border bg-surface/85 px-4 py-2.5 text-sm font-medium text-primary backdrop-blur-md transition-colors hover:border-accent/35 hover:bg-elevated active:scale-[0.99] touch-manipulation cursor-pointer"
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <Menu className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
            <span className="shrink-0 text-muted">Topik:</span>
            <span className="truncate font-semibold text-primary">
              {activeItem.title}
            </span>
          </span>
          <ChevronRight className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
        </button>
      </div>

      {/* Mobile slide-over drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <motion.div
            key="mobile-docs-drawer"
            id="mobile-docs-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Navigasi Dokumentasi"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: shouldReduceMotion ? 0.05 : 0.2 }}
            className="fixed inset-0 z-50 lg:hidden"
          >
            <div
              className="fixed inset-0 bg-black/55 backdrop-blur-xs"
              onClick={closeDrawer}
            />
            <motion.div
              initial={shouldReduceMotion ? { x: 0 } : { x: "-100%" }}
              animate={{ x: 0 }}
              exit={shouldReduceMotion ? { x: 0, opacity: 0 } : { x: "-100%" }}
              transition={
                shouldReduceMotion
                  ? { duration: 0.05 }
                  : { type: "spring", stiffness: 380, damping: 36 }
              }
              className="fixed inset-y-0 left-0 flex h-[100dvh] w-72 max-w-[85vw] flex-col border-r border-border bg-canvas p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-2xl"
            >
              <div className="mb-5 flex items-center justify-between border-b border-border pb-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-primary">
                  <BookOpen className="h-4 w-4 text-accent" aria-hidden="true" />
                  <span>Daftar Topik</span>
                </div>
                <button
                  type="button"
                  onClick={closeDrawer}
                  aria-label="Tutup menu dokumentasi"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted transition-colors hover:bg-elevated hover:text-primary touch-manipulation cursor-pointer"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>

              <nav
                aria-label="Menu dokumentasi mobile"
                className="flex-1 space-y-1.5 overflow-y-auto pr-1"
              >
                {DOCS_NAV.map((item) => {
                  const href = `/docs/${item.slug}`;
                  const isActive = pathname === href;

                  return (
                    <Link
                      key={item.slug}
                      href={href}
                      aria-current={isActive ? "page" : undefined}
                      onClick={closeDrawer}
                      className={cn(
                        "block min-h-11 rounded-xl border px-3.5 py-2.5 transition-colors touch-manipulation",
                        isActive
                          ? "border-accent/30 bg-accent/12 text-primary"
                          : "border-transparent text-muted hover:bg-elevated/70 hover:text-primary"
                      )}
                    >
                      <div
                        className={cn(
                          "text-sm font-medium",
                          isActive && "text-accent"
                        )}
                      >
                        {item.title}
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-xs text-muted">
                        {item.description}
                      </p>
                    </Link>
                  );
                })}
              </nav>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Desktop sticky sidebar */}
      <aside className="hidden lg:block lg:sticky lg:top-24 lg:self-start w-56 xl:w-60 shrink-0 max-h-[calc(100dvh-7rem)] overflow-y-auto pr-2">
        <p className="mb-3 px-3 text-xs font-semibold uppercase tracking-wider text-muted">
          Dokumentasi
        </p>
        <nav aria-label="Menu dokumentasi" className="space-y-1">
          {DOCS_NAV.map((item) => {
            const href = `/docs/${item.slug}`;
            const isActive = pathname === href;

            return (
              <Link
                key={item.slug}
                href={href}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "group relative flex items-center justify-between rounded-lg px-3 py-2 text-sm transition-colors",
                  isActive
                    ? "font-medium text-accent"
                    : "text-muted hover:bg-elevated/70 hover:text-primary"
                )}
              >
                {isActive && (
                  <motion.span
                    layoutId="sidebar-active-pill"
                    aria-hidden="true"
                    transition={
                      shouldReduceMotion
                        ? { duration: 0 }
                        : { type: "spring", stiffness: 450, damping: 35 }
                    }
                    className="absolute inset-0 rounded-lg border border-accent/25 bg-accent/12"
                  />
                )}
                <span className="relative z-10">{item.title}</span>
                {isActive && (
                  <span
                    aria-hidden="true"
                    className="relative z-10 h-1.5 w-1.5 rounded-full bg-accent"
                  />
                )}
              </Link>
            );
          })}
        </nav>
      </aside>
    </>
  );
}
