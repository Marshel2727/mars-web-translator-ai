# RAG Blueprint & Knowledge Base — Mars Translator Docs (`docs-web`)

> Dokumen ini adalah **Single Source of Truth (RAG Blueprint)** untuk membangun website dokumentasi **Mars Web Translator AI** di folder `docs-web/`. Seluruh keputusan desain, palet warna, animasi latar belakang, struktur folder minimalis, aturan penulisan konten, dan fakta teknis proyek dirangkum di sini agar proses coding tetap konsisten, *clean*, dan bebas halusinasi.

---

## 1. Ringkasan & Keputusan Produk (Terkunci)

| Aspek | Keputusan |
|---|---|
| **Tujuan Web** | Website dokumentasi resmi **Mars Web Translator AI** yang clean, modern, lega, dan bebas teks anomali/ramai. |
| **Lokasi Project** | `docs-web/` (terpisah dari `docs/` agar aman dan siap di-deploy mandiri ke Vercel). |
| **Bahasa & Konten** | Kurasi bersih **Bahasa Indonesia** mandiri di dalam `docs-web/` (seragam dengan `README.md`, tanpa catatan internal dev seperti `batch-fix-plan.md`). |
| **Tema Default** | **Orbit Violet (Dark)** sebagai tampilan awal saat web pertama kali dibuka. |
| **Theme Switcher** | Toggle **Orbit Violet (Dark)** ↔ **Lunar Minimal (Light)** di Navbar (`next-themes`, `attribute="class"`, `defaultTheme="dark"`). |
| **Animasi Background** | **Floating Aurora Orbs + Subtle Dot Grid** — 2–3 orb aurora lembut bergerak lambat di belakang grid titik halus (`transform`-only, GPU-accelerated). |
| **Cakupan Versi 1** | **Fokus Clean**: Landing Page (`/`) + 4 halaman dokumentasi (`getting-started`, `architecture`, `api`, `roadmap`) + Code Block dengan Shiki & tombol Copy + Table of Contents (TOC) kanan. |

---

## 2. Tech Stack & Catatan Teknis (Terverifikasi dari `docs-web/`)

### Dependensi Terpasang (`docs-web/package.json`)
- **Framework**: `next@16.5.1`, `react@19.3.1`, `react-dom@19.3.1`, `typescript@^5`
- **Styling**: `tailwindcss@4.3.3`, `@tailwindcss/turbopack@4.3.3`, `@tailwindcss/typography@^0.5.20`
- **Theme & Animasi**: `next-themes@^0.4.6`, `framer-motion@^15.0.2`, `lucide-react@^1.89.0`
- **Markdown & Syntax Highlighting**: `shiki@^4.6.1`, `react-markdown@^10.1.0`, `remark-gfm@^4.0.1`
- **Utility**: `clsx@^2.1.1`, `tailwind-merge@^3.7.3`

### Aturan Penting Next.js 16 & Tailwind CSS v4
1. **Next.js 16 (`next.config.ts`)**: Project sudah mengaktifkan `cacheComponents: true` dan `partialPrefetching: true`.
   - Halaman dinamis `src/app/docs/[slug]/page.tsx` wajib menggunakan `generateStaticParams()`, `await params`, serta direktif `'use cache'` + `cacheLife('max')` pada loader/komponen yang sesuai agar build statis dan navigasi instan tanpa error prerendering.
2. **Tailwind CSS v4 (`src/app/globals.css`)**:
   - Wajib menyertakan `@custom-variant dark (&:where(.dark, .dark *));` agar toggle class `.dark` dari `next-themes` bekerja pada semua utility `dark:*`.
   - Wajib menyertakan `@plugin "@tailwindcss/typography";` agar class `prose` / `prose-invert` aktif.
3. **Hydration Safe Theme (`src/app/layout.tsx`)**:
   - Tambahkan `suppressHydrationWarning` pada elemen `<html>`.

---

## 3. Sistem Warna (Orbit Violet Dark + Lunar Minimal Light)

### A. Orbit Violet — Dark Mode *(Default)*
Konsisten dengan identitas visual Chrome Extension (`extension/assets/main.css` & komponen popup).

| Peran / Token | Nilai HEX / CSS | Penggunaan |
|---|---|---|
| `--bg-base` | `#0B0914` | Latar utama halaman (*deep cosmic obsidian*) |
| `--bg-surface` | `rgba(19, 16, 34, 0.78)` (`#131022`) | Navbar glass, sidebar, dan kartu konten |
| `--bg-elevated` | `#1C1733` | State hover, badge, dan header code block |
| `--bg-code` | `#0F0D1B` | Latar blok kode (`<pre>`) |
| `--border-subtle` | `rgba(255, 255, 255, 0.08)` | Garis *hairline* pemisah antar komponen |
| `--text-primary` | `#F3F1FF` | Judul & isi bacaan utama |
| `--text-muted` | `#B7B5CB` | Subjudul, metadata, TOC, & menu non-aktif |
| `--accent-primary` | `#7C3AED` | Tombol CTA, indikator menu aktif, pill switcher |
| `--accent-hover` | `#8B5CF6` | State hover tombol & link aksen |
| `--accent-secondary` | `#4F46E5` | Gradasi sekunder tombol utama |
| `--orb-primary` | `rgba(124, 58, 237, 0.16)` | Orb aurora ungu utama di background |
| `--orb-secondary` | `rgba(56, 189, 248, 0.12)` | Orb aurora cyan (`#38BDF8`) di background |
| Status Semantik | `#10B981` / `#F59E0B` / `#F43F5E` | Callout Info/Online, Warning, Error |

### B. Lunar Minimal — Light Mode *(Toggle)*
Mode terang *porcelain* yang lega dan tajam untuk membaca dokumentasi panjang.

| Peran / Token | Nilai HEX / CSS | Penggunaan |
|---|---|---|
| `--bg-base` | `#FAFAFC` | Latar utama halaman (*soft porcelain*) |
| `--bg-surface` | `rgba(255, 255, 255, 0.82)` (`#FFFFFF`) | Navbar glass, sidebar, dan kartu konten |
| `--bg-elevated` | `#F1F5F9` | State hover, badge, dan header code block |
| `--bg-code` | `#F8FAFC` | Latar blok kode (`<pre>`) |
| `--border-subtle` | `rgba(15, 23, 42, 0.08)` | Garis *hairline* pemisah yang bersih |
| `--text-primary` | `#0F172A` | Judul & isi bacaan utama (*deep slate*) |
| `--text-muted` | `#64748B` | Subjudul, metadata, TOC, & menu non-aktif |
| `--accent-primary` | `#6D28D9` | Tombol CTA, indikator menu aktif, pill switcher |
| `--accent-hover` | `#5B21B6` | State hover tombol & link aksen |
| `--accent-secondary` | `#4F46E5` | Gradasi sekunder aksen |
| `--orb-primary` | `rgba(196, 181, 253, 0.45)` | Orb aurora lavender lembut (`#C4B5FD`) |
| `--orb-secondary` | `rgba(186, 230, 253, 0.45)` | Orb aurora biru langit (`#BAE6FD`) |
| Status Semantik | `#059669` / `#D97706` / `#E11D48` | Callout Info/Online, Warning, Error |

### C. Snippet CSS Tokens Siap Pakai (`src/app/globals.css`)

```css
@import "tailwindcss";
@plugin "@tailwindcss/typography";
@custom-variant dark (&:where(.dark, .dark *));

:root {
  --bg-base: #fafafc;
  --bg-surface: rgba(255, 255, 255, 0.82);
  --bg-elevated: #f1f5f9;
  --bg-code: #f8fafc;
  --border-subtle: rgba(15, 23, 42, 0.08);
  --text-primary: #0f172a;
  --text-muted: #64748b;
  --accent-primary: #6d28d9;
  --accent-hover: #5b21b6;
  --accent-secondary: #4f46e5;
  --orb-primary: rgba(196, 181, 253, 0.45);
  --orb-secondary: rgba(186, 230, 253, 0.45);
  --dot-color: rgba(15, 23, 42, 0.08);
}

.dark {
  --bg-base: #0b0914;
  --bg-surface: rgba(19, 16, 34, 0.78);
  --bg-elevated: #1c1733;
  --bg-code: #0f0d1b;
  --border-subtle: rgba(255, 255, 255, 0.08);
  --text-primary: #f3f1ff;
  --text-muted: #b7b5cb;
  --accent-primary: #7c3aed;
  --accent-hover: #8b5cf6;
  --accent-secondary: #4f46e5;
  --orb-primary: rgba(124, 58, 237, 0.16);
  --orb-secondary: rgba(56, 189, 248, 0.12);
  --dot-color: rgba(243, 241, 255, 0.07);
}

@theme inline {
  --color-base: var(--bg-base);
  --color-surface: var(--bg-surface);
  --color-elevated: var(--bg-elevated);
  --color-code: var(--bg-code);
  --color-border: var(--border-subtle);
  --color-primary: var(--text-primary);
  --color-muted: var(--text-muted);
  --color-accent: var(--accent-primary);
  --color-accent-hover: var(--accent-hover);
  --color-accent-secondary: var(--accent-secondary);
  --font-sans: var(--font-geist-sans);
  --font-mono: var(--font-geist-mono);
}
```

---

## 4. Spesifikasi Animasi Background & Aturan Visual ("Clean, Tanpa Teks Anomali")

### Spesifikasi `AnimatedBackground.tsx`
- **Posisi Layer**: `fixed inset-0 -z-10 overflow-hidden pointer-events-none select-none` dengan base `bg-base transition-colors duration-300`.
- **Layer 1 — Subtle Dot Grid**:
  - `radial-gradient(var(--dot-color) 1px, transparent 1px)` dengan `background-size: 24px 24px`.
  - Diberi `mask-image: radial-gradient(ellipse 75% 65% at 50% 25%, #000 35%, transparent 100%)` agar memudar lembut di tepi layar dan tidak terasa ramai.
- **Layer 2 — Floating Aurora Orbs (2–3 Orb)**:
  - **Orb 1 (Kiri Atas — Violet)**: ukuran `~520px × 520px`, warna `var(--orb-primary)`, `blur-[120px]`, bergerak pelan mengambang (`x: [0, 45, -25, 0]`, `y: [0, 30, -20, 0]`, `scale: [1, 1.08, 0.96, 1]`, durasi `22s`, `easeInOut`, `repeat: Infinity`).
  - **Orb 2 (Kanan Tengah/Bawah — Aurora Cyan/Sky)**: ukuran `~460px × 460px`, warna `var(--orb-secondary)`, `blur-[120px]`, bergerak berlawanan fase (`x: [0, -40, 30, 0]`, `y: [0, -35, 25, 0]`, durasi `26s`, `easeInOut`, `repeat: Infinity`).
  - **Orb 3 (Tengah Bawah — Deep Indigo/Lavender tipis)**: ukuran `~380px × 380px`, `opacity: 0.55`, `blur-[130px]`, durasi `20s`.
- **Aksesibilitas & Performa**:
  - Gunakan `useReducedMotion()` dari `framer-motion` (jika aktif, tampilkan posisi statis tanpa animasi).
  - Hanya animasikan properti `transform` (`x`, `y`, `scale`) — hindari animasi `width`, `height`, `top`, `left`, atau `filter` agar 60fps ringan di laptop/desktop.

### Aturan Anti-Teks-Anomali & Clean UI
1. **Zero Filler / Zero Lorem Ipsum**: Tidak ada teks contoh palsu, paragraf basa-basi, atau catatan internal development (seperti `batch-fix-plan.md`).
2. **Kepadatan Terkendali**:
   - Landing page hero maksimal **1 headline pendek + 1–2 baris subjudul + 2 tombol CTA**.
   - Setiap kartu fitur maksimal **1 judul singkat + 1 kalimat pendek (<= 16 kata)**.
   - Lebar area baca artikel dokumentasi dibatasi `max-w-3xl` dengan spasi antar-seksi yang lega.
3. **Konsistensi Istilah Teknis**: Jangan menerjemahkan paksa identifier kode/teknis. Pertahankan istilah asli seperti `FastAPI`, `Ollama`, `VRAM`, `X-Mars-Token`, `translation_profile`, `Manifest V3`, `WebSocket`, `GET /api/v1/health/`, `gemma4:e4b-it-qat`, `mars-translator-gemma4:latest`.

---

## 5. Struktur Project Minimalis (`docs-web/src/`)

Hanya **3 folder utama** di dalam `src/` (`app/`, `components/`, `lib/`), datar dan rapi tanpa folder-folder kecil yang berlebihan:

```text
docs-web/
├── next.config.ts
├── package.json
├── RAG_BLUEPRINT.md                # Dokumen panduan ini
└── src/
    ├── app/
    │   ├── globals.css             # Token Orbit Violet + Lunar Minimal, Tailwind v4, prose styling
    │   ├── layout.tsx              # Root layout: Geist fonts, ThemeProvider, AnimatedBackground, Navbar
    │   ├── page.tsx                # Landing page clean (Hero, quick-start snippet, 3 core highlights)
    │   └── docs/
    │       ├── layout.tsx          # Layout 3 zona desktop: Sidebar kiri + Konten utama + TOC kanan
    │       ├── page.tsx            # Redirect ke /docs/getting-started
    │       └── [slug]/
    │           └── page.tsx        # Halaman dinamis per topik (generateStaticParams + 'use cache')
    │
    ├── components/
    │   ├── ThemeProvider.tsx       # Wrapper next-themes (defaultTheme="dark", attribute="class")
    │   ├── AnimatedBackground.tsx  # Floating Aurora Orbs + Subtle Dot Grid
    │   ├── Navbar.tsx              # Glass navbar (Logo Orbit, link Docs/API/Arsitektur/GitHub, Sun/Moon toggle)
    │   ├── DocsSidebar.tsx         # Navigasi kiri (sticky desktop + drawer mobile)
    │   ├── TableOfContents.tsx     # TOC kanan otomatis dari heading H2/H3 halaman aktif
    │   ├── CodeBlock.tsx           # Syntax highlight Shiki (dual light/dark) + label bahasa + tombol Copy
    │   └── MarkdownRenderer.tsx    # Renderer react-markdown + remark-gfm + anchor ID heading + prose
    │
    └── lib/
        ├── navigation.ts           # Urutan menu, slug, judul, & deskripsi singkat 4 halaman docs
        ├── docs.ts                 # Konten terkurasi tiap slug + helper ekstraksi TOC & prev/next
        └── utils.ts                # Helper cn() (clsx + tailwind-merge)
```

---

## 6. Knowledge Base Proyek (Ground Truth — Mars Web Translator AI)

Seluruh isi di bawah bersumber langsung dari `README.md`, `docs/architecture.md`, `docs/api.md`, dan `docs/roadmap.md`.

### A. Landing Page (`/`)
- **Identitas & Badge**: `v0.3.0-dev.1 · Lokal · Gemma 4 GPU`
- **Headline**: `Local AI Docs Translator`
- **Subjudul**: `Penerjemah dokumentasi web dan subtitle video 100% lokal berbasis Chrome Extension, FastAPI, dan Ollama Gemma 4.`
- **CTA**:
  - Primary: `Mulai Dokumentasi` → `/docs/getting-started`
  - Secondary: `Referensi API` → `/docs/api`
- **Quick Start Card (1 blok ringkas)**:
  ```powershell
  git clone https://github.com/Marshel2727/mars-web-translator-ai.git
  cd mars-web-translator-ai
  .\scripts\start_all.ps1
  ```
- **3 Kartu Highlight Inti** *(1 judul + 1 kalimat)*:
  1. **100% Lokal & Privat** — Inferensi berjalan di GPU lokal via Ollama tanpa mengirim halaman ke cloud.
  2. **Kode & Istilah Terjaga** — Blok kode, URL, CLI flag, placeholder, dan nama API tetap utuh setelah diterjemahkan.
  3. **Viewport & Subtitle Cerdas** — Memprioritaskan teks di layar, cache SQLite V2, serta terjemahan subtitle video kontekstual.

---

### B. Halaman 1 — `getting-started` (*Mulai Cepat*)
1. **Persyaratan Sistem**:
   - Windows 10/11 dengan GPU yang didukung Ollama (direkomendasikan minimal **8 GB VRAM**, seperti RTX 4060).
   - **GPU-only**: fallback CPU sengaja tidak disediakan; `start_all.ps1` tidak menjalankan FastAPI bila `size_vram <= 0` di `/api/ps`.
   - Python **3.11+**, Ollama **>= 0.30.5** (dukungan `gemma4`), dan browser Chromium (Chrome, Brave, atau Edge).
2. **Clone & Instalasi Backend (`server/`)**:
   ```powershell
   git clone https://github.com/Marshel2727/mars-web-translator-ai.git
   cd mars-web-translator-ai\server
   python -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item ..\.env.example .\.env
   ```
   Buat `MARS_API_TOKEN` acak minimal 32 karakter dan simpan ke `server/.env`:
   ```powershell
   .\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
3. **Bangun Model Gemma 4 (`Modelfile`)**:
   ```powershell
   cd C:\project AI\mars-web-translator-ai
   .\scripts\create_model.ps1
   ```
   - Base model: `gemma4:e4b-it-qat` → model resmi: `mars-translator-gemma4:latest`.
   - Parameter default: `num_ctx=4096`, `temperature=0.1`, `top_k=20`, `top_p=0.9`, `repeat_penalty=1`.
   - *(Catatan: folder `mars_translator_adapter/` adalah artefak LoRA Qwen2.5 terdahulu dan tidak dipakai untuk Gemma 4.)*
4. **Menjalankan Backend & Ollama**:
   ```powershell
   .\scripts\start_all.ps1
   ```
   Urutan otomatis: baca `server/app/data/active_model.json` → nyalakan Ollama (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`) → pastikan model terpasang → verifikasi `size_vram > 0` via `/api/ps` → jalankan FastAPI di `http://127.0.0.1:8000`.
5. **Memasang Extension & Native Messaging**:
   - Buka `chrome://extensions` (atau `brave://extensions`), aktifkan **Developer Mode**, lalu **Load unpacked** folder `extension/`.
   - Di halaman **Pengaturan** extension, isi Server URL `http://127.0.0.1:8000` dan tempel `MARS_API_TOKEN` dari `server/.env` (preset default **Seimbang**: `num_ctx=4096`, `num_predict=1024`).
   - *(Opsional Windows)* Jalankan `native_host\install_host.bat` lalu masukkan Extension ID agar tombol **Nyalakan / Matikan** server berfungsi langsung dari Popup.

---

### C. Halaman 2 — `architecture` (*Arsitektur*)
1. **Alur Pemrosesan End-to-End**:
   - **Halaman Web / Video** → **Chrome Extension MV3 (`v1.2`)** memindai DOM / mencegat subtitle WebVTT & YouTube → deduplikasi & kirim batch (maks. 20 item) lewat service worker dengan header `X-Mars-Token` → **FastAPI (`127.0.0.1:8000`)** → **SQLite Cache V2** (`get_batch()` single-query berdasarkan `translation_profile`) → jika cache miss: deduplikasi ulang → **Ollama (`mars-translator-gemma4:latest` di GPU)** → Sanitasi + XML unescape + **QA Pipeline** + **Glossary terkompilasi** → simpan cache → kembalikan ke halaman.
2. **Komponen Utama**:
   - **Browser Extension (`extension/`)**:
     - UI 100% offline tanpa font eksternal.
     - `TreeWalker` DOM scanner dengan cache visibilitas `WeakMap` untuk mencegah layout thrashing.
     - Prioritas viewport + antrean background, SPA navigation hooks, `MutationObserver` (mengecualikan `[data-mars-ui="true"]`), jeda per situs (`disabledHosts`), serta interceptor subtitle.
     - Token disimpan eksklusif di `chrome.storage.local` (bukan `storage.sync`) dan hanya ditambahkan oleh service worker.
   - **FastAPI Backend (`server/`)**:
     - Validasi `X-Mars-Token` dan `Origin` (`chrome-extension://...` & `MARS_ALLOWED_ORIGINS`).
     - `translation_profile` (SHA-256 64 karakter) mengikat cache pada versi profil, `PROMPT_VERSION`, `GlossaryService.digest()`, nama model, dan opsi inferensi.
     - Safe 8 GB VRAM model switching: unload model lama lebih dulu, muat model baru, verifikasi `size_vram > 0`, rollback otomatis bila gagal.
     - QA Pipeline: menolak output kosong, prompt leak, karakter Mandarin tak terduga, hilangnya token teknis/URL, dan hasil panjang yang masih terdeteksi Bahasa Inggris; mendukung fallback per item jika format batch gagal di-parse.
   - **Ollama & Model (`Modelfile`)**:
     - Flash Attention (`OLLAMA_FLASH_ATTENTION=1`) + KV Cache `q8_0` (`OLLAMA_KV_CACHE_TYPE=q8_0`).
     - System prompt memisahkan data vs instruksi (anti-prompt-injection) dan mendukung mode `translate`, `explain` (5 poin terstruktur), dan `subtitle` (kontekstual lintas cue).

---

### D. Halaman 3 — `api` (*Referensi API*)
1. **Base URL & Autentikasi**:
   - Base URL: `http://127.0.0.1:8000` · Prefix: `/api/v1`
   - Header wajib pada seluruh endpoint REST: `X-Mars-Token: <MARS_API_TOKEN>` (minimal 32 karakter).
   - Validasi `Origin` terpisah untuk `chrome-extension://...` dan `MARS_ALLOWED_ORIGINS`.
2. **Daftar Endpoint REST**:
   - `GET /api/v1/health/` — Mengembalikan `200 OK` hanya jika Ollama aktif, model terpasang, dan `size_vram > 0` (lengkap dengan `gpu_percent`, `vram_bytes`, `size_bytes`, `translation_profile`). Mengembalikan `503` (`"status": "degraded"`) jika belum siap.
   - `GET /api/v1/models/` — Daftar model Ollama terpasang dan `active_model` dari `active_model.json`.
   - `POST /api/v1/models/active` — Mengganti model aktif secara aman untuk GPU 8 GB (`{"model": "..."}`).
   - `POST /api/v1/translate/batch` — Menerjemahkan/menjelaskan 1–20 item dalam satu batch (`mode`: `"translate"` | `"explain"` | `"subtitle"`, opsi opsional `num_ctx`, `num_predict`, `temperature`, `top_p`, `keep_alive`).
   - `GET /api/v1/cache/stats` — Total baris cache, ukuran file SQLite, dan `schema_version` (`2`).
   - `DELETE /api/v1/cache/clear` — Menghapus seluruh entri cache backend.
3. **Batas Input (`Pydantic` Validation)**:
   - `items`: **1–20 item** per request; total karakter seluruh batch maksimal **40.000 karakter**.
   - `items[].id`: unik, **1–128 karakter**.
   - `items[].text`: **1–4.000 karakter**.
   - `model` (opsional): maksimal **200 karakter**, harus cocok dengan model aktif (`404 MODEL_NOT_ACTIVE` jika berbeda).
4. **WebSocket Endpoints**:
   - `WS /api/v1/ws/health`, `WS /api/v1/ws/models`, `WS /api/v1/ws/translate`, `WS /api/v1/ws/cache`.
   - Klien wajib mengirim `{"action": "auth", "token": "<MARS_API_TOKEN>"}` dalam **5 detik** setelah koneksi terbuka.
5. **Kode Error Utama**:
   - `401 AUTH_INVALID`, `403 ORIGIN_FORBIDDEN`, `404 MODEL_NOT_ACTIVE` / `MODEL_NOT_FOUND`, `422 VALIDATION_ERROR`, `502 GPU_REQUIRED` / `OLLAMA_MODEL_ERROR` / `OLLAMA_UNAVAILABLE`, `503 degraded`, `504 OLLAMA_TIMEOUT`.
6. **Variabel Lingkungan Kunci (`server/.env`)**:
   - `OLLAMA_BASE_URL=http://localhost:11434`, `OLLAMA_MODEL=mars-translator-gemma4:latest`, `REQUEST_TIMEOUT=120`, `MAX_BATCH_ITEMS=20`, `MAX_BATCH_CHARS=4000`, `DEFAULT_NUM_CTX=4096`, `DEFAULT_NUM_PREDICT=2048`, `MARS_API_TOKEN`, `MARS_ALLOWED_ORIGINS`.

---

### E. Halaman 4 — `roadmap` (*Roadmap & Evaluasi*)
1. **Sudah Selesai (v0.3.0-dev.1)**:
   - Chrome Extension MV3 (`v1.2`) dengan UI offline, popup GPU telemetry, model switcher, dan `disabledHosts`.
   - Backend FastAPI + dual-layer SQLite/Browser cache V2 terikat `translation_profile`.
   - Integrasi Ollama `mars-translator-gemma4:latest` + Flash Attention & `q8_0` KV cache + safe VRAM switching.
   - QA Pipeline, compiled regex glossary, unit test backend (`pytest`: 95 tests) dan extension (`node --test`: 17 tests).
   - Dataset versi 3 (`1.071` train, `120` validation, `200` eval) dan runner `scripts/run_eval.py` (`--offline` dan `--live`) dengan metrik `chrF`, `Token F1`, `Technical Preservation Rate`, p50/p95 latency, dan fallback rate.
2. **Dalam Progres & Rencana Berikutnya**:
   - Live benchmark lengkap `mars-translator-gemma4:latest` di golden dataset (`dataset/eval/eval.jsonl`).
   - Pengujian browser end-to-end lintas situs dokumentasi teknis dan platform video.
   - Rencana: otomasi laporan perbandingan antarversi model/prompt/glossary, packaging `.zip` extension, inline HTML tag wrapper (`<code>`, `<strong>`, `<a>`), `LICENSE`, dan opsional Docker backend.
3. **Batasan & Troubleshooting Ringkas**:
   - Wajib GPU (`size_vram > 0`); label UI sangat pendek (`< 4` karakter) sengaja dilewati agar tidak merusak ikon/badge.
   - `503 degraded` → cek `ollama list` dan `ollama ps`.
   - `401 / 403` → pastikan `MARS_API_TOKEN` sama antara `server/.env` dan Pengaturan Extension.
   - Model belum ada → jalankan `.\scripts\create_model.ps1`.

---

## 7. Urutan Eksekusi & Checklist Verifikasi (Tahap Berikutnya)

### Urutan Implementasi
1. Update `src/app/globals.css` (token **Orbit Violet Dark** + **Lunar Minimal Light**, `@custom-variant dark`, `@plugin "@tailwindcss/typography"`, dan styling `prose` yang selaras).
2. Buat `src/lib/utils.ts`, `src/lib/navigation.ts`, dan `src/lib/docs.ts` (konten lengkap Bahasa Indonesia berdasarkan Section 6 di atas + parser TOC heading H2/H3).
3. Buat komponen UI di `src/components/`: `ThemeProvider.tsx`, `AnimatedBackground.tsx`, `Navbar.tsx`, `DocsSidebar.tsx`, `TableOfContents.tsx`, `CodeBlock.tsx`, dan `MarkdownRenderer.tsx`.
4. Update `src/app/layout.tsx` & `src/app/page.tsx`, lalu buat `src/app/docs/layout.tsx`, `src/app/docs/page.tsx`, dan `src/app/docs/[slug]/page.tsx`.

### Verifikasi Wajib Setelah Coding
- `npm run lint` → 0 error ESLint.
- `npm run build` → 0 error TypeScript, `cacheComponents`, dan Tailwind v4.
- Cek visual di `npm run dev`:
  - Default theme **Orbit Violet (Dark)** + toggle mulus ke **Lunar Minimal (Light)** tanpa hydration warning.
  - Animasi background *Floating Aurora Orbs + Subtle Dot Grid* bergerak halus di belakang konten.
  - Navigasi `/`, `/docs/getting-started`, `/docs/architecture`, `/docs/api`, `/docs/roadmap`, TOC kanan, dan tombol Copy kode berjalan normal.
