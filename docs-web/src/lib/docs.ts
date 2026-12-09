import { DOCS_NAV, type DocNavItem } from "./navigation";
import { slugifyHeading } from "./utils";

export interface TocHeading {
  id: string;
  text: string;
  level: 2 | 3;
}

export interface DocPage {
  slug: string;
  title: string;
  description: string;
  badge: string;
  content: string;
  headings: TocHeading[];
}

interface RawDocEntry {
  slug: string;
  title: string;
  description: string;
  badge: string;
  content: string;
}

const RAW_DOCS: RawDocEntry[] = [
  {
    slug: "getting-started",
    title: "Mulai Cepat",
    description:
      "Langkah demi langkah menyiapkan backend FastAPI, membangun model lokal Gemma 4 di GPU, dan menghubungkan Chrome Extension.",
    badge: "Panduan Instalasi · v0.3.0-dev.1",
    content: `## Persyaratan Sistem

Sebelum memulai instalasi, pastikan perangkat lokal Anda memenuhi kebutuhan minimum berikut agar inferensi model berjalan stabil di GPU.

| Komponen | Spesifikasi Minimum / Rekomendasi |
| --- | --- |
| **Sistem Operasi** | Windows 10 / 11 (64-bit) |
| **GPU & VRAM** | GPU yang didukung Ollama, direkomendasikan minimal **8 GB VRAM** (contoh: NVIDIA RTX 4060) |
| **Python** | Python **3.11** atau lebih baru |
| **Runtime LLM** | Ollama **>= 0.30.5** (mendukung arsitektur \`gemma4\`) |
| **Browser** | Google Chrome, Brave, atau browser berbasis Chromium lainnya |

> [!IMPORTANT]
> **Kebijakan GPU-Only:** Proyek ini sengaja tidak menyediakan mode *CPU fallback*. Skrip \`start_all.ps1\` menolak menjalankan backend FastAPI apabila model aktif tidak melaporkan \`size_vram > 0\` pada endpoint \`/api/ps\`.

## Instalasi Backend

Clone repositori, buat *virtual environment* Python terisolasi di dalam folder \`server/\`, lalu pasang seluruh dependensi yang dibutuhkan.

1. Clone repositori dan masuk ke direktori \`server\`:

\`\`\`powershell
git clone https://github.com/Marshel2727/mars-web-translator-ai.git
cd mars-web-translator-ai\\server
python -m venv venv
.\\venv\\Scripts\\python.exe -m pip install -r requirements.txt
Copy-Item ..\\.env.example .\\.env
\`\`\`

2. Buat token autentikasi acak (\`MARS_API_TOKEN\`) minimal **32 karakter**:

\`\`\`powershell
.\\venv\\Scripts\\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
\`\`\`

3. Salin hasil token ke berkas \`server/.env\`:

\`\`\`env
MARS_API_TOKEN=tempel-token-acak-minimal-32-karakter
\`\`\`

> [!WARNING]
> Jangan pernah menyertakan berkas \`.env\` atau nilai \`MARS_API_TOKEN\` ke dalam commit Git. Untuk mengizinkan origin web tambahan saat pengembangan, atur variabel \`MARS_ALLOWED_ORIGINS\` di \`server/.env\`.

## Pembuatan Model Gemma 4

Kembali ke direktori root repositori, lalu jalankan skrip pembuatan model untuk menarik model dasar dan membangun image resmi dari \`Modelfile\`.

\`\`\`powershell
cd ..
.\\scripts\\create_model.ps1
\`\`\`

Untuk lingkungan Linux atau macOS, gunakan skrip shell berikut:

\`\`\`bash
./scripts/create_model.sh
\`\`\`

### Spesifikasi Model Resmi

Tabel berikut merangkum konfigurasi bawaan yang tertulis di \`Modelfile\`:

| Parameter | Nilai Bawaan |
| --- | --- |
| **Base Model** | \`gemma4:e4b-it-qat\` |
| **Model Aplikasi** | \`mars-translator-gemma4:latest\` |
| **Context Window (\`num_ctx\`)** | \`4096\` |
| **Temperature** | \`0.1\` |
| **Top-K / Top-P** | \`20\` / \`0.9\` |
| **Repeat Penalty** | \`1\` |

> [!NOTE]
> Folder \`mars_translator_adapter/\` merupakan artefak eksperimen LoRA untuk Qwen2.5 3B terdahulu. Adapter tersebut tidak kompatibel dan tidak diterapkan pada model Gemma 4.

## Menjalankan Layanan Lokal

Jalankan skrip orkestrasi utama dari root proyek untuk menyalakan Ollama dan server FastAPI dalam satu perintah:

\`\`\`powershell
.\\scripts\\start_all.ps1
\`\`\`

Saat dijalankan, \`start_all.ps1\` mengeksekusi lima tahap berikut secara berurutan:

1. Membaca nama model aktif dari \`server/app/data/active_model.json\`.
2. Menyalakan layanan Ollama (jika belum berjalan) dengan \`OLLAMA_FLASH_ATTENTION=1\` dan \`OLLAMA_KV_CACHE_TYPE=q8_0\`.
3. Memastikan image \`mars-translator-gemma4:latest\` sudah tersedia di daftar model lokal.
4. Memuat model ke memori dan memverifikasi \`size_vram > 0\` melalui \`/api/ps\`.
5. Menjalankan server FastAPI pada \`http://127.0.0.1:8000\` setelah verifikasi GPU berhasil.

## Pemasangan Chrome Extension

Setelah server backend aktif, pasang extension Manifest V3 ke browser Chromium Anda:

1. Buka \`chrome://extensions\` atau \`brave://extensions\`.
2. Aktifkan sakelar **Developer Mode** di pojok kanan atas.
3. Klik **Load unpacked**, lalu pilih folder \`extension/\` di dalam repositori.
4. Buka halaman **Pengaturan** extension Mars Translator.
5. Isi **Server URL** dengan \`http://127.0.0.1:8000\` dan tempel \`MARS_API_TOKEN\` dari \`server/.env\`, lalu simpan.

> [!TIP]
> Preset bawaan **Seimbang** pada pengaturan extension memakai \`num_ctx=4096\` dan \`num_predict=1024\`, yang dirancang optimal untuk GPU dengan kapasitas 8 GB VRAM.

### Kontrol Server dari Popup

Untuk menyalakan dan mematikan Ollama serta FastAPI langsung dari tombol **Nyalakan / Matikan** di Popup extension pada Windows:

1. Salin **Extension ID** (32 karakter huruf kecil \`a-p\`) dari halaman \`chrome://extensions\`.
2. Jalankan \`native_host\\install_host.bat\` tanpa hak Administrator, lalu masukkan Extension ID tersebut (pisahkan dengan koma jika dipakai di lebih dari satu browser).
3. Skrip akan membuat \`native_host\\com.mars.translator.json\` dan mendaftarkan host \`com.mars.translator\` pada registry \`HKCU\`.
4. Jalankan \`native_host\\uninstall_host.bat\` kapan saja apabila ingin mencabut registrasi native host.
`,
  },
  {
    slug: "architecture",
    title: "Arsitektur",
    description:
      "Rancangan sistem local-first: alur pemrosesan 6 tahap, Extension Manifest V3, backend FastAPI, cache SQLite V2, dan runtime GPU Ollama.",
    badge: "Desain Sistem · Local-First",
    content: `## Prinsip Desain Local-First

**Mars Web Translator AI** dirancang agar seluruh pemindaian halaman web, intersepsi subtitle, penyimpanan cache, dan inferensi model AI berjalan sepenuhnya di komputer lokal pada alamat \`127.0.0.1\`. Tidak ada teks halaman maupun riwayat bacaan yang dikirim ke layanan terjemahan cloud.

> [!NOTE]
> Seluruh aset antarmuka extension dibundel secara lokal (*100% offline*) tanpa memuat font eksternal, sehingga tetap responsif dan menjaga privasi di jaringan terbatas.

## Alur Pemrosesan End-to-End

Setiap permintaan terjemahan melewati enam tahap terkoordinasi mulai dari halaman web hingga pembaruan DOM:

![Diagram Alur Arsitektur End-to-End Mars Web Translator AI (100% Lokal di 127.0.0.1)](/images/architecture-flow)

| Tahap | Komponen | Tanggung Jawab Utama |
| --- | --- | --- |
| **1. Pemindaian** | DOM Scanner & Interceptor | Memindai node teks via \`TreeWalker\` dengan prioritas *viewport*, atau mencegat trek subtitle WebVTT dan YouTube. |
| **2. Pengiriman** | Service Worker MV3 | Melakukan deduplikasi intra-batch (maks. 20 item) dan mengirim request dengan header \`X-Mars-Token\`. |
| **3. Cache Lookup** | SQLite Cache V2 | Menjalankan satu query \`get_batch()\` berbasis kunci \`(text_hash, mode, translation_profile)\`. |
| **4. Inferensi GPU** | Ollama Client & Gemma 4 | Mengirim item *cache miss* ke \`mars-translator-gemma4:latest\` di GPU dengan \`num_ctx=4096\`. |
| **5. Validasi QA** | Sanitizer, QA & Glossary | Membersihkan output, unescape entitas XML, memvalidasi token teknis, dan menerapkan glossary terkompilasi. |
| **6. Penyimpanan** | Dual-Layer Cache & DOM | Menyimpan hasil valid ke cache SQLite dan browser, lalu mengganti teks di halaman sambil menjaga spasi asli. |

## Komponen Utama

### Browser Extension

Client browser dibangun di atas **Chrome Extension Manifest V3 (v1.2)** dengan fokus pada efisiensi DOM dan kestabilan antarmuka:

- **Pemindai DOM Berbasis \`WeakMap\`:** \`TreeWalker\` memanfaatkan cache visibilitas \`WeakMap\` per siklus pemindaian untuk mencegah *layout thrashing*, melewati blok kode, dan mempertahankan fragmen teks inline pendek.
- **Antrean Prioritas Viewport:** Teks yang sedang terlihat di layar diterjemahkan terlebih dahulu sebelum sisa halaman diproses di latar belakang.
- **Dukungan SPA & Pengecualian:** Menangani perubahan navigasi *Single-Page Application* (SPA), memfilter elemen internal \`[data-mars-ui="true"]\` pada \`MutationObserver\`, mengecualikan antarmuka AI chat, dan menyediakan jeda per situs (\`disabledHosts\`).
- **Interceptor Subtitle Kontekstual:** Mencegat subtitle HTML5 \`<track>\`, WebVTT, dan YouTube *timedtext* untuk diterjemahkan lintas cue menggunakan mode \`subtitle\`.
- **Popup Telemetri:** Menampilkan persentase beban GPU (\`gpu_percent\`), pemilih model aktif, serta tombol kontrol ON/OFF server lokal.

### Backend FastAPI

Lapisan backend bertugas mengoordinasikan keamanan akses lokal, cache dua lapis, manajemen memori GPU, dan kendali mutu output:

- **Profil Terjemahan (\`translation_profile\`):** Hash SHA-256 sepanjang 64 karakter yang diturunkan dari versi profil, \`PROMPT_VERSION\`, \`GlossaryService.digest()\`, nama model aktif, dan parameter generasi. Setiap perubahan konfigurasi otomatis mengisolasi cache baru.
- **Penggantian Model Aman untuk GPU 8 GB:** Sebelum memuat model baru, backend melepas model lama dari VRAM, memeriksa \`size_vram > 0\` pada model baru, dan melakukan *rollback* otomatis apabila verifikasi GPU gagal.
- **QA Pipeline & Fallback:** Menolak keluaran kosong, kebocoran instruksi prompt (*prompt leak*), kemunculan karakter Mandarin tak terduga, hilangnya URL atau token teknis penting, serta hasil panjang yang masih terdeteksi berbahasa Inggris. Jika format daftar bernomor batch tidak valid, sistem otomatis melakukan *fallback* per item.
- **Glossary Terkompilasi:** Menyeragamkan istilah teknis pascavalidasi menggunakan pola regex yang dikompilasi saat inisialisasi layanan.

### Runtime Ollama & Model

Model resmi \`mars-translator-gemma4:latest\` diturunkan dari \`gemma4:e4b-it-qat\` dan dijalankan dengan **Flash Attention** (\`OLLAMA_FLASH_ATTENTION=1\`) serta **KV Cache \`q8_0\`** (\`OLLAMA_KV_CACHE_TYPE=q8_0\`).

System prompt memisahkan batas data dan instruksi secara tegas (*anti-prompt-injection*) serta mendukung tiga mode kerja:

| Mode | Kegunaan |
| --- | --- |
| \`translate\` | Menerjemahkan dokumentasi teknis Inggris → Indonesia sambil mempertahankan blok kode, perintah CLI, URL, placeholder (\`{{CODE_0}}\`, \`{variable}\`), dan nama API. |
| \`explain\` | Menjelaskan potongan teks teknis yang dipilih ke dalam **5 poin terstruktur** Bahasa Indonesia. |
| \`subtitle\` | Menerjemahkan subtitle video secara kontekstual lintas *cue* yang berurutan. |

## Keamanan & Privasi

Seluruh komunikasi extension ke backend dibatasi oleh empat lapis pengamanan berikut:

1. **Penyimpanan Token Terisolasi:** \`MARS_API_TOKEN\` disimpan eksklusif di \`chrome.storage.local\` (bukan \`storage.sync\`) dan hanya disisipkan oleh service worker pada header \`X-Mars-Token\`.
2. **Validasi Origin Ketat:** Origin \`chrome-extension://...\` dan daftar \`MARS_ALLOWED_ORIGINS\` diverifikasi secara terpisah di backend.
3. **Autentikasi WebSocket:** Koneksi WebSocket wajib menyelesaikan pesan \`auth\` dalam batas waktu 5 detik setelah terbuka.
4. **Kebersihan Repositori:** Berkas \`.env\`, database SQLite (\`translation_cache.db\`), log runtime, dan bobot model dikecualikan dari Git.
`,
  },
  {
    slug: "api",
    title: "Referensi API",
    description:
      "Dokumentasi lengkap endpoint REST, channel WebSocket, autentikasi X-Mars-Token, batas validasi Pydantic, kode error, dan konfigurasi server.",
    badge: "Backend API · /api/v1",
    content: `## Ringkasan Endpoint

Seluruh layanan backend FastAPI tersedia di bawah prefix \`/api/v1\` dengan autentikasi token lokal.

| Protokol | Endpoint | Fungsi |
| --- | --- | --- |
| \`GET\` | \`/api/v1/health/\` | Memeriksa kesiapan Ollama, model aktif, dan status VRAM GPU |
| \`GET\` | \`/api/v1/models/\` | Mengambil daftar model terpasang dan model aktif saat ini |
| \`POST\` | \`/api/v1/models/active\` | Mengganti model aktif dengan verifikasi VRAM dan rollback aman |
| \`POST\` | \`/api/v1/translate/batch\` | Menerjemahkan atau menjelaskan 1–20 teks dalam satu batch |
| \`GET\` | \`/api/v1/cache/stats\` | Melihat jumlah entri, ukuran database SQLite, dan versi skema |
| \`DELETE\` | \`/api/v1/cache/clear\` | Menghapus seluruh entri cache terjemahan pada backend |
| \`WS\` | \`/api/v1/ws/health\` | Pemantauan status kesehatan server secara *real-time* |
| \`WS\` | \`/api/v1/ws/models\` | Sinkronisasi daftar dan status model secara *real-time* |
| \`WS\` | \`/api/v1/ws/translate\` | Kanal terjemahan interaktif melalui WebSocket |
| \`WS\` | \`/api/v1/ws/cache\` | Pemantauan dan kontrol cache melalui WebSocket |

## Base URL & Autentikasi

Pada lingkungan pengembangan lokal, server mendengarkan alamat berikut:

\`\`\`text
Base URL : http://127.0.0.1:8000
Prefix   : /api/v1
\`\`\`

Setiap permintaan REST wajib menyertakan header \`X-Mars-Token\` yang nilainya sama dengan \`MARS_API_TOKEN\` di \`server/.env\` (minimal 32 karakter), serta berasal dari \`Origin\` yang diizinkan (\`chrome-extension://...\` atau \`MARS_ALLOWED_ORIGINS\`):

\`\`\`http
X-Mars-Token: <MARS_API_TOKEN>
\`\`\`

## Endpoint REST

### Health Check

\`\`\`http
GET /api/v1/health/
\`\`\`

Mengembalikan status HTTP \`200 OK\` hanya apabila Ollama aktif, model terpasang, dan Ollama melaporkan \`size_vram > 0\`. Jika salah satu syarat belum terpenuhi, backend mengembalikan HTTP \`503\` dengan \`"status": "degraded"\`.

Contoh respons \`200 OK\`:

\`\`\`json
{
  "status": "ok",
  "message": "Mars Web Translator AI siap digunakan",
  "ollama": {
    "status": "ok"
  },
  "active_model": {
    "name": "mars-translator-gemma4:latest",
    "installed": true,
    "gpu": true,
    "gpu_percent": 100,
    "vram_bytes": 6500000000,
    "size_bytes": 6500000000
  },
  "translation_profile": "<64-char sha256 hex>",
  "app_name": "Mars Web Translator AI"
}
\`\`\`

Contoh uji cepat melalui PowerShell:

\`\`\`powershell
$token = (Get-Content .\\server\\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ -Headers @{ "X-Mars-Token" = $token }
\`\`\`

### Manajemen Model

\`\`\`http
GET /api/v1/models/
POST /api/v1/models/active
\`\`\`

Endpoint \`GET\` mengembalikan daftar model Ollama terpasang dan nilai \`active_model\` dari \`server/app/data/active_model.json\`. Endpoint \`POST\` mengganti model aktif dengan melepas model lama terlebih dahulu, memverifikasi \`size_vram > 0\`, dan melakukan *rollback* otomatis jika gagal.

Contoh request body \`POST /api/v1/models/active\`:

\`\`\`json
{
  "model": "mars-translator-gemma4:latest"
}
\`\`\`

Contoh respons \`200 OK\`:

\`\`\`json
{
  "status": "ok",
  "active_model": "mars-translator-gemma4:latest"
}
\`\`\`

### Batch Translation

\`\`\`http
POST /api/v1/translate/batch
\`\`\`

Memproses **1–20 item** dalam satu permintaan dengan lookup cache SQLite tunggal (\`get_batch\`), deduplikasi intra-batch, validasi QA Pipeline, *fallback* per item, dan pascapemrosesan glossary.

| Field | Tipe | Wajib | Keterangan |
| --- | --- | --- | --- |
| \`mode\` | string | Tidak | \`"translate"\` (bawaan), \`"explain"\`, atau \`"subtitle"\` |
| \`items\` | array | Ya | Daftar berisi \`1\` hingga \`20\` objek item (total maks. \`40.000\` karakter) |
| \`items[].id\` | string | Ya | Identifier unik dalam batch (\`1..128\` karakter) |
| \`items[].text\` | string | Ya | Teks sumber yang akan diproses (\`1..4.000\` karakter) |
| \`model\` | string | Tidak | Harus sama dengan model aktif saat ini (\`404 MODEL_NOT_ACTIVE\` jika berbeda) |
| \`options\` | object | Tidak | Parameter Ollama opsional: \`num_ctx\`, \`num_predict\`, \`temperature\`, \`top_p\`, \`keep_alive\` |

Contoh request body:

\`\`\`json
{
  "mode": "translate",
  "items": [
    {
      "id": "item-1",
      "text": "Run npm install before starting the FastAPI server."
    }
  ],
  "options": {
    "num_ctx": 4096,
    "num_predict": 1024,
    "temperature": 0.1,
    "top_p": 0.9,
    "keep_alive": "30m"
  }
}
\`\`\`

Contoh respons \`200 OK\`:

\`\`\`json
{
  "results": [
    {
      "id": "item-1",
      "original_text": "Run npm install before starting the FastAPI server.",
      "translated_text": "Jalankan npm install sebelum memulai server FastAPI."
    }
  ],
  "model": "mars-translator-gemma4:latest",
  "translation_profile": "<64-char sha256 hex>"
}
\`\`\`

Contoh panggilan lengkap via PowerShell:

\`\`\`powershell
$token = (Get-Content .\\server\\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''

$body = @{
  mode = "translate"
  items = @(
    @{ id = "item-1"; text = "Run npm install before starting the FastAPI server." },
    @{ id = "item-2"; text = "The API is available at http://127.0.0.1:8000." }
  )
  options = @{ temperature = 0.1; top_p = 0.9 }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod \`
  -Method Post \`
  -Uri "http://127.0.0.1:8000/api/v1/translate/batch" \`
  -Headers @{ "X-Mars-Token" = $token } \`
  -ContentType "application/json" \`
  -Body $body
\`\`\`

### Manajemen Cache

\`\`\`http
GET /api/v1/cache/stats
DELETE /api/v1/cache/clear
\`\`\`

Gunakan \`GET /api/v1/cache/stats\` untuk memantau jumlah baris tersimpan, ukuran file SQLite, dan \`schema_version\` (\`2\`), atau \`DELETE /api/v1/cache/clear\` untuk mengosongkan seluruh cache terjemahan pada backend.

## Validasi & Batas Input

Seluruh payload request divalidasi oleh skema Pydantic sebelum diteruskan ke Ollama:

| Parameter | Batasan |
| --- | --- |
| **Jumlah Item per Batch** | Minimal **1**, maksimal **20** item |
| **Total Karakter per Request** | Maksimal **40.000** karakter gabungan seluruh item |
| **Panjang \`items[].id\`** | **1–128** karakter dan tidak boleh duplikat dalam satu request |
| **Panjang \`items[].text\`** | **1–4.000** karakter per item |
| **Panjang Nama \`model\`** | Maksimal **200** karakter dan mengikuti pola nama model Ollama |
| **Nilai \`mode\` yang Sah** | \`translate\`, \`explain\`, atau \`subtitle\` |

## Channel WebSocket

Empat endpoint WebSocket terautentikasi tersedia di bawah prefix \`/api/v1/ws/\`:

- \`WS /api/v1/ws/health\`
- \`WS /api/v1/ws/models\`
- \`WS /api/v1/ws/translate\`
- \`WS /api/v1/ws/cache\`

Koneksi harus berasal dari \`Origin\` yang diizinkan dan mengirim pesan autentikasi berikut paling lambat **5 detik** setelah terhubung:

\`\`\`json
{
  "action": "auth",
  "token": "<MARS_API_TOKEN>"
}
\`\`\`

## Kode Error HTTP

| HTTP Status | Error \`code\` | Penyebab Umum |
| --- | --- | --- |
| \`401\` | \`AUTH_INVALID\` | Header \`X-Mars-Token\` tidak disertakan atau tidak cocok |
| \`403\` | \`ORIGIN_FORBIDDEN\` | Header \`Origin\` tidak masuk daftar yang diizinkan |
| \`404\` | \`MODEL_NOT_ACTIVE\` / \`MODEL_NOT_FOUND\` | Model yang diminta belum diaktifkan atau belum terpasang di Ollama |
| \`422\` | \`VALIDATION_ERROR\` | Payload melanggar batas Pydantic (ID duplikat, >20 item, >4.000 karakter, atau \`mode\` tidak valid) |
| \`502\` | \`GPU_REQUIRED\` / \`OLLAMA_MODEL_ERROR\` / \`OLLAMA_UNAVAILABLE\` | Gagal verifikasi GPU, error internal Ollama, atau daemon Ollama tidak dapat dijangkau |
| \`503\` | \`status: "degraded"\` | Ollama atau model GPU belum siap saat \`GET /api/v1/health/\` dipanggil |
| \`504\` | \`OLLAMA_TIMEOUT\` | Waktu respons Ollama melewati batas \`REQUEST_TIMEOUT\` |

## Konfigurasi Lingkungan

Daftar lengkap variabel konfigurasi bawaan yang dapat disesuaikan melalui \`server/.env\`:

\`\`\`env
APP_NAME=Mars Web Translator AI
APP_ENV=development
API_V1_PREFIX=/api/v1
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=mars-translator-gemma4:latest
OLLAMA_CONNECT_TIMEOUT=5
REQUEST_TIMEOUT=120
MAX_BATCH_ITEMS=20
MAX_BATCH_CHARS=4000
DEFAULT_NUM_CTX=4096
DEFAULT_NUM_PREDICT=2048
MARS_API_TOKEN=replace-with-at-least-32-random-characters
MARS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173
\`\`\`

> [!TIP]
> Perubahan pada konfigurasi model, prompt, glossary, atau parameter inferensi otomatis menghasilkan \`translation_profile\` baru sehingga hasil cache dari konfigurasi lama tidak ikut terbaca.
`,
  },
  {
    slug: "roadmap",
    title: "Roadmap & Evaluasi",
    description:
      "Status capaian v0.3.0-dev.1, hasil pengujian otomatis, cakupan dataset evaluasi v3, rencana pengembangan, dan solusi masalah umum.",
    badge: "Status Proyek · v0.3.0-dev.1",
    content: `## Status Rilis Saat Ini

Versi aktif **v0.3.0-dev.1** adalah *development snapshot* dengan fondasi backend, extension, dan harness evaluasi yang sudah terintegrasi penuh.

> [!NOTE]
> Rilis stabil ditargetkan setelah benchmark *live* pada golden dataset menggunakan \`mars-translator-gemma4:latest\` tercatat lengkap dan verifikasi browser nyata pada beragam situs dokumentasi selesai.

| Area | Status | Ringkasan Capaian |
| --- | --- | --- |
| **Extension Manifest V3 (\`v1.2\`)** | Selesai | UI 100% offline, telemetri GPU di Popup, model switcher, jeda per situs (\`disabledHosts\`), dan preset RTX 4060. |
| **Backend FastAPI & Cache V2** | Selesai | Autentikasi \`X-Mars-Token\`, validasi Origin, SQLite WAL V2 (\`get_batch\`), serta \`translation_profile\`. |
| **Integrasi Ollama Gemma 4** | Selesai | Model \`mars-translator-gemma4:latest\` (\`num_ctx=4096\`), Flash Attention, \`q8_0\` KV cache, dan safe VRAM switching. |
| **QA Pipeline & Glossary** | Selesai | Sanitasi delimiter, XML unescape, deteksi prompt leak/Bahasa Inggris/Mandarin, fallback per item, dan glossary regex. |
| **Unit Test Suite** | Selesai | Backend (\`pytest\`: **95 tests**) dan extension (\`node --test\`: **17 tests**). |
| **Golden Dataset V3 & Eval Runner** | Selesai | Skrip \`scripts/run_eval.py\` (\`--offline\` & \`--live\`) lengkap dengan scorer teknis dan pengukur latensi. |
| **Live Benchmark & Uji Browser** | Dalam Progres | Pengukuran p50/p95 \`mars-translator-gemma4:latest\` dan verifikasi lintas situs dokumentasi serta platform video. |

## Rencana Pengembangan

Peningkatan prioritas setelah baseline evaluasi *live* selesai:

- **Otomasi Laporan Komparasi:** Pembuatan laporan otomatis lintas versi model, revisi prompt, dan pembaruan glossary.
- **Fine-Tuning Opsional:** Penyesuaian adapter QLoRA pada \`dataset/clean/train.jsonl\` apabila masih ditemukan celah domain setelah evaluasi Gemma 4.
- **Packaging & Markup Extension:** Pembuatan skrip build \`.zip\` siap rilis beserta ikon, serta dukungan placeholder tag HTML inline (\`<code>\`, \`<strong>\`, \`<a>\`) untuk kalimat multi-segmen yang panjang.
- **Lisensi & Kontainerisasi:** Penambahan berkas \`LICENSE\`, aset tangkapan layar/diagram resmi, serta dukungan opsional Docker untuk backend FastAPI.

## Pengujian & Evaluasi Model

Dataset versi 3 telah dibersihkan dan dideduplikasi menjadi tiga split terpisah (statistik ringkas tersedia di \`dataset/stats.json\`):

| Split Dataset | Jumlah Pasangan | Peran |
| --- | --- | --- |
| **Train** | **1.071** | Data latih dan penyusunan pola terjemahan teknis |
| **Validation** | **120** | Penyetelan parameter dan validasi prompt |
| **Eval (\`dataset/eval/eval.jsonl\`)** | **200** | *Golden dataset* khusus pengukuran objektif (tidak dicampur ke data latih) |

Skrip \`scripts/run_eval.py\` mengukur kualitas menggunakan metrik \`chrF\`, \`Token F1\`, \`Technical Preservation Rate\` (kode, URL, CLI flag, placeholder, *camelCase*/*snake_case*), deteksi *prompt leak*, *QA rejection rate*, latensi \`p50\`/\`p95\`, dan *fallback rate*.

Menjalankan seluruh unit test backend dan extension:

\`\`\`powershell
cd server
.\\venv\\Scripts\\python.exe -m pytest -q

cd ..
node --test extension\\tests\\*.test.js
\`\`\`

Menjalankan evaluasi golden dataset dalam mode **offline** maupun **live**:

\`\`\`powershell
# Mode offline: memvalidasi referensi golden terhadap sanitasi, QA, dan glossary
.\\server\\venv\\Scripts\\python.exe scripts\\run_eval.py --offline

# Mode live: menguji inferensi aktual ke Ollama lokal dan menyimpan laporan JSON
.\\server\\venv\\Scripts\\python.exe scripts\\run_eval.py --live --limit 50 --output eval_report.json
\`\`\`

## Batasan & Troubleshooting

### Batasan Sistem

- **Ketergantungan GPU:** Kecepatan terjemahan dan panjang konteks bergantung pada VRAM lokal; Ollama wajib berjalan dengan \`size_vram > 0\`.
- **Label UI Mikro:** Label antarmuka yang sangat pendek (\`< 4\` karakter) sengaja dilewati oleh pemindai DOM agar ikon, tombol kecil, dan badge tata letak tidak bergeser.

### Penanganan Masalah Umum

| Gejala / Error | Penyebab Utama | Langkah Penyelesaian |
| --- | --- | --- |
| \`503 degraded\` pada \`GET /api/v1/health/\` | Ollama belum aktif, model belum terpasang, atau tidak berjalan di VRAM | Jalankan \`ollama list\` dan \`ollama ps\`, lalu pastikan \`size_vram > 0\` atau restart dengan \`.\\scripts\\start_all.ps1\`. |
| Error \`401\` atau \`403\` | Token API tidak cocok atau \`Origin\` ditolak | Samakan nilai \`MARS_API_TOKEN\` di \`server/.env\` dengan kolom Token API di Pengaturan Extension. |
| Teks kembali ke Bahasa Inggris asli | Teks dideteksi tidak perlu diterjemahkan atau ditolak QA Pipeline | Periksa log backend (\`.runtime/server.log\`) untuk melihat alasan penolakan QA. |
| Model \`mars-translator-gemma4:latest\` belum tersedia | Model belum dibangun dari \`Modelfile\` | Jalankan \`.\\scripts\\create_model.ps1\` dari root repositori. |
`,
  },
];

function cleanHeadingText(raw: string): string {
  return raw
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[`*_~]/g, "")
    .trim();
}

export function extractHeadings(markdown: string): TocHeading[] {
  const lines = markdown.split(/\r?\n/);
  const headings: TocHeading[] = [];
  const seenIds = new Map<string, number>();
  let inCodeBlock = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("```") || trimmed.startsWith("~~~")) {
      inCodeBlock = !inCodeBlock;
      continue;
    }

    if (inCodeBlock) {
      continue;
    }

    const match = trimmed.match(/^(#{2,3})\s+(.+?)\s*#*$/);
    if (!match) {
      continue;
    }

    const level = match[1].length as 2 | 3;
    const rawText = match[2].trim();
    const text = cleanHeadingText(rawText);
    const baseId = slugifyHeading(rawText) || "section";

    const nextCount = (seenIds.get(baseId) ?? 0) + 1;
    seenIds.set(baseId, nextCount);
    const id = nextCount === 1 ? baseId : `${baseId}-${nextCount}`;

    headings.push({ id, text, level });
  }

  return headings;
}

export function getAllDocSlugs(): string[] {
  return DOCS_NAV.map((item) => item.slug);
}

export function getDocBySlug(slug: string): DocPage | null {
  const entry = RAW_DOCS.find((doc) => doc.slug === slug);
  if (!entry) {
    return null;
  }

  return {
    slug: entry.slug,
    title: entry.title,
    description: entry.description,
    badge: entry.badge,
    content: entry.content,
    headings: extractHeadings(entry.content),
  };
}

export function getPrevNextDocs(slug: string): {
  prev: DocNavItem | null;
  next: DocNavItem | null;
} {
  const index = DOCS_NAV.findIndex((item) => item.slug === slug);
  if (index === -1) {
    return { prev: null, next: null };
  }

  return {
    prev: index > 0 ? DOCS_NAV[index - 1] : null,
    next: index < DOCS_NAV.length - 1 ? DOCS_NAV[index + 1] : null,
  };
}
