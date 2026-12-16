import { Suspense } from "react";
import type { Metadata } from "next";
import { cacheLife } from "next/cache";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";
import { TableOfContents } from "@/components/TableOfContents";
import { getAllDocSlugs, getDocBySlug, getPrevNextDocs } from "@/lib/docs";

interface DocPageProps {
  params: Promise<{ slug: string }>;
}

export async function generateStaticParams() {
  return getAllDocSlugs().map((slug) => ({ slug }));
}

export async function generateMetadata({
  params,
}: DocPageProps): Promise<Metadata> {
  const { slug } = await params;
  const doc = getDocBySlug(slug);

  if (!doc) {
    return {
      title: "Halaman Tidak Ditemukan",
    };
  }

  return {
    title: doc.title,
    description: doc.description,
  };
}

async function CachedDocContent({ slug }: { slug: string }) {
  "use cache";
  cacheLife("max");

  const doc = getDocBySlug(slug);
  if (!doc) {
    return null;
  }

  const { prev, next } = getPrevNextDocs(slug);

  return (
    <div className="flex items-start gap-8 xl:gap-10">
      <article className="min-w-0 flex-1 max-w-3xl 2xl:max-w-4xl">
        <header className="mb-6 sm:mb-8 border-b border-border pb-6">
          {doc.badge && (
            <span className="inline-flex items-center rounded-full border border-border bg-elevated px-3 py-1 text-xs font-medium text-accent">
              {doc.badge}
            </span>
          )}
          <h1 className="mt-4 text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight text-primary">
            {doc.title}
          </h1>
          <p className="mt-3 text-sm sm:text-base lg:text-lg text-muted leading-relaxed">
            {doc.description}
          </p>
        </header>

        <TableOfContents key={`toc-mobile-${doc.slug}`} headings={doc.headings} variant="mobile" />

        <MarkdownRenderer content={doc.content} />

        {(prev || next) && (
          <nav
            aria-label="Navigasi halaman dokumentasi"
            className="mt-12 pt-8 border-t border-border grid grid-cols-1 sm:grid-cols-2 gap-3.5 sm:gap-4"
          >
            {prev ? (
              <Link
                href={`/docs/${prev.slug}`}
                className="group flex flex-col justify-between rounded-xl border border-border bg-surface/80 p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-accent/30 hover:bg-elevated active:scale-[0.99] touch-manipulation"
              >
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
                  <ArrowLeft className="h-3.5 w-3.5 transition-transform group-hover:-translate-x-0.5" />
                  Sebelumnya
                </span>
                <span className="mt-1.5 text-sm font-semibold text-primary group-hover:text-accent transition-colors">
                  {prev.title}
                </span>
              </Link>
            ) : (
              <div className="hidden sm:block" />
            )}

            {next && (
              <Link
                href={`/docs/${next.slug}`}
                className="group flex flex-col justify-between items-end text-right rounded-xl border border-border bg-surface/80 p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-accent/30 hover:bg-elevated active:scale-[0.99] touch-manipulation"
              >
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
                  Berikutnya
                  <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                </span>
                <span className="mt-1.5 text-sm font-semibold text-primary group-hover:text-accent transition-colors">
                  {next.title}
                </span>
              </Link>
            )}
          </nav>
        )}
      </article>

      <TableOfContents key={`toc-desktop-${doc.slug}`} headings={doc.headings} variant="desktop" />
    </div>
  );
}

function DocLoadingSkeleton() {
  return (
    <div
      aria-busy="true"
      aria-label="Memuat dokumentasi"
      className="flex items-start gap-8 xl:gap-10 animate-pulse"
    >
      <div className="min-w-0 flex-1 max-w-3xl 2xl:max-w-4xl">
        <div className="mb-6 sm:mb-8 border-b border-border pb-6">
          <div className="h-6 w-44 rounded-full bg-elevated" />
          <div className="mt-4 h-9 w-2/3 rounded-lg bg-elevated" />
          <div className="mt-3 h-5 w-full rounded-lg bg-elevated/80" />
          <div className="mt-2 h-5 w-4/5 rounded-lg bg-elevated/80" />
        </div>
        <div className="space-y-4">
          <div className="h-6 w-1/3 rounded-lg bg-elevated" />
          <div className="h-4 w-full rounded bg-elevated/75" />
          <div className="h-4 w-11/12 rounded bg-elevated/75" />
          <div className="h-32 w-full rounded-xl bg-elevated/60" />
        </div>
      </div>
      <div className="hidden xl:block w-56 2xl:w-60 shrink-0 space-y-2.5 pl-2">
        <div className="h-3.5 w-24 rounded bg-elevated" />
        <div className="h-4 w-40 rounded bg-elevated/70" />
        <div className="h-4 w-32 rounded bg-elevated/70" />
        <div className="h-4 w-36 rounded bg-elevated/70" />
      </div>
    </div>
  );
}

async function DocContentResolver({ params }: DocPageProps) {
  const { slug } = await params;
  const doc = getDocBySlug(slug);

  if (!doc) {
    notFound();
  }

  return <CachedDocContent slug={slug} />;
}

export default function DocDetailPage({ params }: DocPageProps) {
  return (
    <Suspense fallback={<DocLoadingSkeleton />}>
      <DocContentResolver params={params} />
    </Suspense>
  );
}
