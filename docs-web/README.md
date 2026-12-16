# Mars Web Translator AI — Docs Web

Website dokumentasi resmi untuk **Mars Web Translator AI**, dibangun menggunakan **Next.js 16 (App Router + Cache Components)**, **React 19**, **Tailwind CSS v4**, **Shiki**, dan **Framer Motion** dengan tema default **Orbit Violet (Dark)** serta toggle **Lunar Minimal (Light)**.

## Fitur Utama

- **100% Lokal & Ringan:** Menggunakan tumpukan font sistem lokal tanpa pemuatan font eksternal.
- **4 Halaman Dokumentasi Terkurasi (`content/*.md`):**
  - `/docs/getting-started` — Persyaratan sistem, instalasi backend FastAPI, pembuatan model Gemma 4, dan build Chrome Extension (WXT).
  - `/docs/architecture` — Alur end-to-end 6 tahap, Extension MV3, backend FastAPI, SQLite Cache V2, dan Ollama GPU.
  - `/docs/api` — Spesifikasi endpoint REST, channel WebSocket, autentikasi `X-Mars-Token`, validasi Pydantic, dan konfigurasi server.
  - `/docs/roadmap` — Status rilis `v0.3.0-dev.1`, korpus evaluasi, pengujian otomatis, dan troubleshooting.
- **Syntax Highlighting Dual-Theme:** Shiki (`github-light` & `tokyo-night`) dengan tombol salin kode.
- **Table of Contents & Navigasi Responsif:** Scrollspy otomatis (desktop & mobile) serta sidebar drawer responsif.

## Perintah Pengembangan

Jalankan perintah berikut dari dalam direktori `docs-web/`:

```powershell
# Instal dependensi
npm install

# Jalankan dev server (http://localhost:3000)
npm run dev

# Cek TypeScript
npx tsc --noEmit

# Cek ESLint
npm run lint

# Build produksi
npm run build
```
