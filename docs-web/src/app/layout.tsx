import type { Metadata, Viewport } from "next";
import { AnimatedBackground } from "@/components/AnimatedBackground";
import { Navbar } from "@/components/Navbar";
import { BackToTop, ReadingProgress } from "@/components/PageUtilities";
import { ThemeProvider } from "@/components/ThemeProvider";
import "./globals.css";

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#fafafc" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0914" },
  ],
};

export const metadata: Metadata = {
  title: {
    default: "Mars Web Translator AI Docs",
    template: "%s — Mars Web Translator AI Docs",
  },
  description:
    "Dokumentasi resmi Mars Web Translator AI: penerjemah dokumentasi web dan subtitle video 100% lokal berbasis Chrome Extension, FastAPI, dan Ollama Gemma 4.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="id"
      suppressHydrationWarning
      className="antialiased"
    >
      <body className="min-h-screen flex flex-col bg-canvas text-primary font-sans selection:bg-accent/25 selection:text-primary">
        <ThemeProvider>
          <AnimatedBackground />
          <Navbar />
          <ReadingProgress />
          <main className="flex-1 flex flex-col">{children}</main>
          <BackToTop />
        </ThemeProvider>
      </body>
    </html>
  );
}
