---
title: Mulai Cepat
description: Langkah demi langkah menyiapkan backend FastAPI, membangun model lokal Gemma 4 di GPU, dan menghubungkan Chrome Extension.
badge: Panduan Instalasi · v0.3.0-dev.1
---

## Persyaratan Sistem

Sebelum memulai instalasi, pastikan perangkat lokal Anda memenuhi kebutuhan minimum berikut agar inferensi model berjalan stabil di GPU.

| Komponen | Spesifikasi Minimum / Rekomendasi |
| --- | --- |
| **Sistem Operasi** | Windows 10 / 11 (64-bit) |
| **GPU & VRAM** | GPU yang didukung Ollama, direkomendasikan minimal **8 GB VRAM** (contoh: NVIDIA RTX 4060) |
| **Python** | Python **3.11** atau lebih baru |
| **Node.js & npm** | Node.js **20+** & npm (untuk build Chrome Extension WXT) |
| **Runtime LLM** | Ollama **>= 0.30.5** (mendukung arsitektur `gemma4`) |
| **Browser** | Google Chrome, Brave, Microsoft Edge, atau browser berbasis Chromium lainnya |

> [!IMPORTANT]
> **Kebijakan GPU-Only:** Proyek ini sengaja tidak menyediakan mode *CPU fallback*. Skrip `start_all.ps1` menolak menjalankan backend FastAPI apabila model aktif tidak melaporkan `size_vram > 0` pada endpoint `/api/ps`.

## Instalasi Backend

Clone repositori, buat *virtual environment* Python terisolasi di dalam folder `server/`, lalu pasang seluruh dependensi yang dibutuhkan.

1. Clone repositori dan masuk ke direktori `server`:

```powershell
git clone https://github.com/Marshel2727/mars-web-translator-ai.git
cd mars-web-translator-ai\server
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item ..\.env.example .\.env
```

2. Buat token autentikasi acak (`MARS_API_TOKEN`) minimal **32 karakter**:

```powershell
.\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

3. Salin hasil token ke berkas `server/.env`:

```env
MARS_API_TOKEN=tempel-token-acak-minimal-32-karakter
```

> [!WARNING]
> Jangan pernah menyertakan berkas `.env` atau nilai `MARS_API_TOKEN` ke dalam commit Git. Untuk mengizinkan origin web tambahan saat pengembangan, atur variabel `MARS_ALLOWED_ORIGINS` di `server/.env`.

## Pembuatan Model Gemma 4

Kembali ke direktori root repositori, lalu jalankan skrip pembuatan model untuk menarik model dasar dan membangun image resmi dari `Modelfile`.

```powershell
cd ..
.\scripts\create_model.ps1
```

Untuk lingkungan Linux atau macOS, gunakan skrip shell berikut:

```bash
./scripts/create_model.sh
```

### Spesifikasi Model Resmi

Tabel berikut merangkum konfigurasi bawaan yang tertulis di `Modelfile`:

| Parameter | Nilai Bawaan |
| --- | --- |
| **Base Model** | `gemma4:e4b-it-qat` |
| **Model Aplikasi** | `mars-translator-gemma4:latest` |
| **Context Window (`num_ctx`)** | `4096` |
| **Temperature** | `0.1` |
| **Top-K / Top-P** | `20` / `0.9` |
| **Repeat Penalty** | `1` |

> [!NOTE]
> Folder `mars_translator_adapter/` merupakan artefak eksperimen LoRA untuk Qwen2.5 3B terdahulu. Adapter tersebut tidak kompatibel dan tidak diterapkan pada model Gemma 4.

## Menjalankan Layanan Lokal

Jalankan skrip orkestrasi utama dari root proyek untuk menyalakan Ollama dan server FastAPI dalam satu perintah:

```powershell
.\scripts\start_all.ps1
```

Saat dijalankan, `start_all.ps1` mengeksekusi lima tahap berikut secara berurutan:

1. Membaca nama model aktif dari `server/app/data/active_model.json`.
2. Menyalakan layanan Ollama (jika belum berjalan) dengan `OLLAMA_FLASH_ATTENTION=1` dan `OLLAMA_KV_CACHE_TYPE=q8_0`.
3. Memastikan image `mars-translator-gemma4:latest` sudah tersedia di daftar model lokal.
4. Memuat model ke memori dan memverifikasi `size_vram > 0` melalui `/api/ps`.
5. Menjalankan server FastAPI pada `http://127.0.0.1:8000` setelah verifikasi GPU berhasil.

## Pemasangan Chrome Extension

Extension dibangun menggunakan **WXT + React + TypeScript + Tailwind CSS v4**, sehingga perlu dibuild terlebih dahulu sebelum dimuat ke browser Chromium:

```powershell
cd extension
npm install
npm run build
```

> [!NOTE]
> Untuk pengembangan dengan *Hot Module Replacement* (HMR) dan *auto-reload* browser, jalankan `npm run dev` di dalam folder `extension/`.

Setelah build selesai dan server backend aktif, pasang extension Manifest V3 ke browser Anda:

1. Buka `chrome://extensions`, `brave://extensions`, atau `edge://extensions`.
2. Aktifkan sakelar **Developer Mode** di pojok kanan atas.
3. Klik **Load unpacked**, lalu pilih folder `extension/.output/chrome-mv3` di dalam repositori.
4. Buka halaman **Pengaturan** extension Mars Translator.
5. Isi **Server URL** dengan `http://127.0.0.1:8000` dan tempel `MARS_API_TOKEN` dari `server/.env`, lalu simpan.

> [!TIP]
> Preset bawaan **Seimbang** pada pengaturan extension memakai `num_ctx=4096` dan `num_predict=1024`, yang dirancang optimal untuk GPU dengan kapasitas 8 GB VRAM.

### Kontrol Server dari Popup

Untuk menyalakan dan mematikan Ollama serta FastAPI langsung dari tombol **Nyalakan / Matikan** di Popup extension pada Windows:

1. Salin **Extension ID** (32 karakter huruf kecil `a-p`) dari halaman `chrome://extensions`.
2. Jalankan `native_host\install_host.bat` tanpa hak Administrator, lalu masukkan Extension ID tersebut (pisahkan dengan koma jika dipakai di lebih dari satu browser).
3. Skrip akan membuat `native_host\com.mars.translator.json` dan mendaftarkan host `com.mars.translator` pada registry `HKCU`.
4. Jalankan `native_host\uninstall_host.bat` kapan saja apabila ingin mencabut registrasi native host.
