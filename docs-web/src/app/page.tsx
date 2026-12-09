import { cacheLife } from "next/cache";
import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  Code2,
  ShieldCheck,
  Sparkles,
  Subtitles,
} from "lucide-react";
import { codeToHtml } from "shiki";
import { CodeBlock } from "@/components/CodeBlock";
import { FadeIn } from "@/components/PageUtilities";

const QUICK_START_CODE = `git clone https://github.com/Marshel2727/mars-web-translator-ai.git
cd mars-web-translator-ai
.\\scripts\\start_all.ps1`;

const CORE_FEATURES = [
  {
    title: "100% Lokal & Privat",
    description:
      "Inferensi berjalan di GPU lokal via Ollama tanpa mengirim halaman ke cloud.",
    icon: ShieldCheck,
  },
  {
    title: "Kode & Istilah Terjaga",
    description:
      "Blok kode, URL, CLI flag, placeholder, dan nama API tetap utuh setelah diterjemahkan.",
    icon: Code2,
  },
  {
    title: "Viewport & Subtitle Cerdas",
    description:
      "Memprioritaskan teks di layar, cache SQLite V2, serta terjemahan subtitle video kontekstual.",
    icon: Subtitles,
  },
] as const;

async function getQuickStartHtml(): Promise<string> {
  "use cache";
  cacheLife("max");

  return codeToHtml(QUICK_START_CODE, {
    lang: "powershell",
    themes: {
      light: "github-light",
      dark: "tokyo-night",
    },
    defaultColor: false,
  });
}

export default async function HomePage() {
  const highlightedHtml = await getQuickStartHtml();

  return (
    <div className="flex-1 flex flex-col">
      <section className="w-full max-w-5xl 2xl:max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 pt-12 pb-16 sm:pt-20 sm:pb-20 lg:pt-24">
        <FadeIn className="max-w-3xl mx-auto text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface/85 backdrop-blur-md px-3.5 py-1.5 text-xs font-medium text-muted">
            <Sparkles className="h-3.5 w-3.5 text-accent" />
            <span>v0.3.0-dev.1 · Lokal · Gemma 4 GPU</span>
          </div>

          <h1 className="mt-6 text-3xl sm:text-5xl md:text-6xl font-bold tracking-tight text-primary">
            Local AI Docs Translator
          </h1>

          <p className="mt-5 text-base sm:text-lg text-muted max-w-2xl mx-auto leading-relaxed">
            Penerjemah dokumentasi web dan subtitle video 100% lokal berbasis
            Chrome Extension, FastAPI, dan Ollama Gemma 4.
          </p>

          <div className="mt-8 flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-3 sm:gap-3.5">
            <Link
              href="/docs/getting-started"
              className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl bg-accent hover:bg-accent-hover px-5 py-3 sm:py-2.5 text-sm font-semibold text-white shadow-lg shadow-accent/20 transition-all active:scale-[0.98] touch-manipulation"
            >
              <BookOpen className="h-4 w-4" />
              <span>Mulai Dokumentasi</span>
              <ArrowRight className="h-4 w-4" />
            </Link>

            <Link
              href="/docs/api"
              className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl border border-border bg-surface/85 hover:bg-elevated backdrop-blur-md px-5 py-3 sm:py-2.5 text-sm font-semibold text-primary transition-all active:scale-[0.98] touch-manipulation"
            >
              <span>Referensi API</span>
            </Link>
          </div>
        </FadeIn>

        <FadeIn delay={0.08} className="mt-10 sm:mt-14 max-w-2xl mx-auto">
          <CodeBlock
            code={QUICK_START_CODE}
            language="powershell"
            highlightedHtml={highlightedHtml}
          />
        </FadeIn>

        <FadeIn
          delay={0.16}
          className="mt-10 sm:mt-16 grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-5"
        >
          {CORE_FEATURES.map((feature) => {
            const Icon = feature.icon;
            return (
              <div
                key={feature.title}
                className="rounded-2xl border border-border bg-surface/80 backdrop-blur-md p-5 sm:p-6 transition-all duration-200 hover:-translate-y-0.5 hover:border-accent/30 hover:bg-elevated/70"
              >
                <div className="mb-4 inline-flex h-9 w-9 items-center justify-center rounded-lg border border-accent/20 bg-accent/10 text-accent">
                  <Icon className="h-4 w-4" />
                </div>
                <h2 className="text-base font-semibold text-primary">
                  {feature.title}
                </h2>
                <p className="mt-2 text-sm text-muted leading-relaxed">
                  {feature.description}
                </p>
              </div>
            );
          })}
        </FadeIn>
      </section>

      <footer className="mt-auto border-t border-border/70 py-6 px-4 text-center text-xs text-muted">
        Mars Web Translator AI · Dokumentasi Lokal v0.3.0-dev.1 ·{" "}
        <Link
          href="/docs/getting-started"
          className="text-primary hover:text-accent transition-colors"
        >
          Panduan
        </Link>{" "}
        ·{" "}
        <Link
          href="/docs/roadmap"
          className="text-primary hover:text-accent transition-colors"
        >
          Roadmap
        </Link>
      </footer>
    </div>
  );
}
