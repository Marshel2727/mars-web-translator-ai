export interface DocNavItem {
  slug: string;
  title: string;
  shortTitle: string;
  description: string;
}

export const DOCS_NAV: DocNavItem[] = [
  {
    slug: "getting-started",
    title: "Mulai Cepat",
    shortTitle: "Mulai Cepat",
    description:
      "Persiapan lingkungan lokal, instalasi backend FastAPI, pembuatan model Gemma 4 di GPU, dan pemasangan extension.",
  },
  {
    slug: "architecture",
    title: "Arsitektur",
    shortTitle: "Arsitektur",
    description:
      "Desain local-first, alur pemrosesan 6 tahap, serta cara kerja Extension MV3, FastAPI, SQLite Cache V2, dan Ollama.",
  },
  {
    slug: "api",
    title: "Referensi API",
    shortTitle: "Referensi API",
    description:
      "Spesifikasi lengkap endpoint REST, channel WebSocket, autentikasi X-Mars-Token, validasi input, dan konfigurasi.",
  },
  {
    slug: "roadmap",
    title: "Roadmap & Evaluasi",
    shortTitle: "Roadmap & Evaluasi",
    description:
      "Status rilis v0.3.0-dev.1, metrik evaluasi dataset V3, rencana pengembangan, serta panduan troubleshooting.",
  },
];
