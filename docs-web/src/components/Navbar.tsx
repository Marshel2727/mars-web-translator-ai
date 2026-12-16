"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useTheme } from "next-themes";
import { ArrowUpRight, Menu, Moon, Orbit, Sun, X } from "lucide-react";
import { cn } from "@/lib/utils";

const GITHUB_URL = "https://github.com/Marshel2727/mars-web-translator-ai";

const NAV_LINKS = [
  { label: "Docs", href: "/docs/getting-started", matchPrefix: "/docs" },
  {
    label: "Arsitektur",
    href: "/docs/architecture",
    matchExact: "/docs/architecture",
  },
  { label: "API", href: "/docs/api", matchExact: "/docs/api" },
] as const;

const MOBILE_LINKS = [
  { label: "Beranda", href: "/" },
  { label: "Mulai Cepat", href: "/docs/getting-started" },
  { label: "Arsitektur", href: "/docs/architecture" },
  { label: "Referensi API", href: "/docs/api" },
  { label: "Roadmap & Evaluasi", href: "/docs/roadmap" },
] as const;

const emptySubscribe = () => () => {};

export function Navbar() {
  const pathname = usePathname();
  const { resolvedTheme, setTheme } = useTheme();
  const shouldReduceMotion = useReducedMotion();
  const [openPathname, setOpenPathname] = useState<string | null>(null);
  const mobileMenuOpen = openPathname === pathname;
  const closeMobileMenu = () => setOpenPathname(null);
  const toggleMobileMenu = () =>
    setOpenPathname((prev) => (prev === pathname ? null : pathname));

  const mounted = useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false
  );

  const isDark = resolvedTheme === "dark";

  useEffect(() => {
    if (!mobileMenuOpen) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenPathname(null);
      }
    };

    const mediaQuery = window.matchMedia("(min-width: 640px)");
    const handleMediaChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        setOpenPathname(null);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    mediaQuery.addEventListener("change", handleMediaChange);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      mediaQuery.removeEventListener("change", handleMediaChange);
    };
  }, [mobileMenuOpen]);

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-surface backdrop-blur-md transition-colors duration-300">
      <div className="mx-auto flex h-16 max-w-7xl 2xl:max-w-[90rem] items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
        <Link
          href="/"
          onClick={closeMobileMenu}
          className="group inline-flex min-w-0 items-center gap-2.5 rounded-lg py-1 pr-1 text-primary transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
        >
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-accent/25 bg-accent/12 text-accent shadow-[0_0_12px_rgba(124,58,237,0.12)] transition-colors group-hover:bg-accent/20">
            <Orbit className="h-4 w-4" aria-hidden="true" />
          </span>
          <span className="truncate font-semibold tracking-tight text-sm sm:text-base text-primary">
            Mars Translator
          </span>
          <span className="hidden sm:inline-flex shrink-0 rounded-full border border-border bg-elevated/90 px-2 py-0.5 font-mono text-[11px] font-medium text-muted">
            v0.3
          </span>
        </Link>

        <nav
          aria-label="Navigasi utama"
          className="flex items-center gap-1 sm:gap-1.5"
        >
          <div className="hidden sm:flex items-center gap-1">
            {NAV_LINKS.map((item) => {
              const isActive =
                "matchExact" in item
                  ? pathname === item.matchExact
                  : pathname.startsWith(item.matchPrefix) &&
                    !NAV_LINKS.some(
                      (other) =>
                        "matchExact" in other && pathname === other.matchExact
                    );

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={isActive ? "page" : undefined}
                  className={cn(
                    "relative rounded-lg px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
                    isActive
                      ? "text-accent"
                      : "text-muted hover:bg-elevated/80 hover:text-primary"
                  )}
                >
                  {isActive && (
                    <motion.span
                      layoutId="navbar-active-pill"
                      aria-hidden="true"
                      transition={
                        shouldReduceMotion
                          ? { duration: 0 }
                          : { type: "spring", stiffness: 450, damping: 34 }
                      }
                      className="absolute inset-0 rounded-lg border border-accent/25 bg-accent/12"
                    />
                  )}
                  <span className="relative z-10">{item.label}</span>
                </Link>
              );
            })}

            <a
              href={GITHUB_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-lg border border-transparent px-3 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-elevated/80 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
            >
              <span>GitHub</span>
              <ArrowUpRight className="h-3.5 w-3.5 opacity-70" />
            </a>
          </div>

          <div className="flex items-center gap-2 sm:ml-2 sm:pl-3 sm:border-l sm:border-border/80">
            {!mounted ? (
              <span
                aria-hidden="true"
                className="inline-flex h-8 w-[62px] shrink-0 rounded-full border border-border bg-elevated/90"
              />
            ) : (
              <button
                type="button"
                role="switch"
                aria-checked={isDark}
                onClick={() => setTheme(isDark ? "light" : "dark")}
                aria-label={
                  isDark
                    ? "Beralih ke tema Lunar Minimal (Light)"
                    : "Beralih ke tema Orbit Violet (Dark)"
                }
                title={
                  isDark ? "Lunar Minimal (Light)" : "Orbit Violet (Dark)"
                }
                className="relative inline-flex h-8 w-[62px] shrink-0 cursor-pointer touch-manipulation items-center rounded-full border border-border bg-elevated/90 p-[3px] transition-colors hover:border-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
              >
                <motion.span
                  aria-hidden="true"
                  className="pointer-events-none absolute left-[3px] top-[3px] h-[24px] w-[28px] rounded-full bg-accent shadow-[0_2px_10px_rgba(124,58,237,0.4)]"
                  initial={false}
                  animate={{ x: isDark ? 28 : 0 }}
                  transition={
                    shouldReduceMotion
                      ? { duration: 0 }
                      : { type: "spring", stiffness: 480, damping: 32 }
                  }
                />
                <span className="relative z-10 grid h-full w-full grid-cols-2 items-center">
                  <span className="flex items-center justify-center">
                    <Sun
                      className={cn(
                        "h-3.5 w-3.5 transition-all duration-200",
                        !isDark
                          ? "scale-100 rotate-0 text-white"
                          : "scale-90 -rotate-45 text-muted"
                      )}
                      aria-hidden="true"
                    />
                  </span>
                  <span className="flex items-center justify-center">
                    <Moon
                      className={cn(
                        "h-3.5 w-3.5 transition-all duration-200",
                        isDark
                          ? "scale-100 rotate-0 text-white"
                          : "scale-90 rotate-45 text-muted"
                      )}
                      aria-hidden="true"
                    />
                  </span>
                </span>
              </button>
            )}

            <button
              type="button"
              onClick={toggleMobileMenu}
              aria-expanded={mobileMenuOpen}
              aria-controls="mobile-navbar-menu"
              aria-label={mobileMenuOpen ? "Tutup menu" : "Buka menu"}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-elevated/90 text-primary transition-colors hover:border-accent/40 hover:text-accent active:scale-95 touch-manipulation sm:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 cursor-pointer"
            >
              {mobileMenuOpen ? (
                <X className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Menu className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          </div>
        </nav>
      </div>

      {/* Mobile slide-down menu */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <motion.div
            id="mobile-navbar-menu"
            initial={shouldReduceMotion ? { opacity: 1 } : { opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
            transition={
              shouldReduceMotion
                ? { duration: 0.1 }
                : { duration: 0.22, ease: [0.22, 1, 0.36, 1] }
            }
            className="overflow-hidden border-t border-border bg-canvas/95 backdrop-blur-lg sm:hidden"
          >
            <div className="space-y-1 px-4 py-3">
              {MOBILE_LINKS.map((item) => {
                const isActive = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={isActive ? "page" : undefined}
                    onClick={closeMobileMenu}
                    className={cn(
                      "flex min-h-10 items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors touch-manipulation",
                      isActive
                        ? "border border-accent/25 bg-accent/12 text-accent"
                        : "text-muted hover:bg-elevated/80 hover:text-primary"
                    )}
                  >
                    <span>{item.label}</span>
                  </Link>
                );
              })}

              <a
                href={GITHUB_URL}
                target="_blank"
                rel="noopener noreferrer"
                onClick={closeMobileMenu}
                className="flex min-h-10 items-center justify-between rounded-lg px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-elevated/80 hover:text-primary touch-manipulation"
              >
                <span>Repositori GitHub</span>
                <ArrowUpRight className="h-4 w-4 opacity-75" />
              </a>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}
