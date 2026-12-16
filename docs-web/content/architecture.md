---
title: Arsitektur
description: Rancangan sistem local-first: alur pemrosesan 6 tahap, Extension Manifest V3, backend FastAPI, cache SQLite V2, dan runtime GPU Ollama.
badge: Desain Sistem · Local-First
---

## Prinsip Desain Local-First

**Mars Web Translator AI** dirancang agar seluruh pemindaian halaman web, intersepsi subtitle, penyimpanan cache, dan inferensi model AI berjalan sepenuhnya di komputer lokal pada alamat `127.0.0.1`. Tidak ada teks halaman maupun riwayat bacaan yang dikirim ke layanan terjemahan cloud.

> [!NOTE]
> Seluruh aset antarmuka extension dibundel secara lokal (*100% offline*) tanpa memuat font eksternal, sehingga tetap responsif dan menjaga privasi di jaringan terbatas.

## Alur Pemrosesan End-to-End

Setiap permintaan terjemahan melewati enam tahap terkoordinasi mulai dari halaman web hingga pembaruan DOM:

![Diagram Alur Arsitektur End-to-End Mars Web Translator AI (100% Lokal di 127.0.0.1)](/images/architecture-flow)

| Tahap | Komponen | Tanggung Jawab Utama |
| --- | --- | --- |
| **1. Pemindaian** | DOM Scanner & Interceptor | Memindai node teks via `TreeWalker` dengan prioritas *viewport*, atau mencegat trek subtitle WebVTT dan YouTube. |
| **2. Pengiriman** | Service Worker MV3 | Melakukan deduplikasi intra-batch (maks. 20 item) dan mengirim request melalui WebSocket streaming (`/api/v1/ws/translate`) atau fallback HTTP dengan header `X-Mars-Token`. |
| **3. Cache Lookup** | SQLite Cache V2 | Menjalankan satu query `get_batch()` berbasis kunci `(text_hash, mode, translation_profile)`. |
| **4. Inferensi GPU** | Ollama Client & Gemma 4 | Mengirim item *cache miss* ke `mars-translator-gemma4:latest` di GPU dengan `num_ctx=4096`. |
| **5. Validasi QA** | Sanitizer, QA & Glossary | Membersihkan output, unescape entitas XML, memvalidasi token teknis, dan menerapkan glossary terkompilasi. |
| **6. Penyimpanan** | Dual-Layer Cache & DOM | Menyimpan hasil valid ke cache SQLite dan browser, lalu mengganti teks di halaman sambil menjaga spasi asli. |

## Komponen Utama

### Browser Extension

Client browser dibangun di atas **Chrome Extension Manifest V3 (`v1.2`, WXT + React 19 + TypeScript + Tailwind CSS v4)** dengan fokus pada efisiensi DOM dan kestabilan antarmuka:

- **Pemindai DOM Berbasis `WeakMap`:** `TreeWalker` memanfaatkan cache visibilitas `WeakMap` per siklus pemindaian untuk mencegah *layout thrashing*, melewati blok kode, dan mempertahankan fragmen teks inline pendek.
- **Antrean Prioritas Viewport:** Teks yang sedang terlihat di layar diterjemahkan terlebih dahulu sebelum sisa halaman diproses di latar belakang.
- **Dukungan SPA & Pengecualian:** Menangani perubahan navigasi *Single-Page Application* (SPA), memfilter elemen internal `[data-mars-ui="true"]` pada `MutationObserver`, mengecualikan antarmuka AI chat, dan menyediakan jeda per situs (`disabledHosts`).
- **Interceptor Subtitle Kontekstual:** Mencegat subtitle HTML5 `<track>`, WebVTT, dan YouTube *timedtext* untuk diterjemahkan lintas cue menggunakan mode `subtitle`.
- **Popup Telemetri:** Menampilkan persentase beban GPU (`gpu_percent`), pemilih model aktif, serta tombol kontrol ON/OFF server lokal.

### Backend FastAPI

Lapisan backend bertugas mengoordinasikan keamanan akses lokal, cache dua lapis, manajemen memori GPU, dan kendali mutu output:

- **Profil Terjemahan (`translation_profile`):** Hash SHA-256 sepanjang 64 karakter yang diturunkan dari versi profil, `PROMPT_VERSION`, `GlossaryService.digest()`, nama model aktif, dan parameter generasi. Setiap perubahan konfigurasi otomatis mengisolasi cache baru.
- **Penggantian Model Aman untuk GPU 8 GB:** Sebelum memuat model baru, backend melepas model lama dari VRAM, memeriksa `size_vram > 0` pada model baru, dan melakukan *rollback* otomatis apabila verifikasi GPU gagal.
- **QA Pipeline & Fallback:** Menolak keluaran kosong, kebocoran instruksi prompt (*prompt leak*), kemunculan karakter Mandarin tak terduga, hilangnya URL atau token teknis penting, serta hasil panjang yang masih terdeteksi berbahasa Inggris. Jika format daftar bernomor batch tidak valid, sistem otomatis melakukan *fallback* per item.
- **Glossary Terkompilasi:** Menyeragamkan istilah teknis pascavalidasi menggunakan pola regex yang dikompilasi saat inisialisasi layanan.

### Runtime Ollama & Model

Model resmi `mars-translator-gemma4:latest` diturunkan dari `gemma4:e4b-it-qat` dan dijalankan dengan **Flash Attention** (`OLLAMA_FLASH_ATTENTION=1`) serta **KV Cache `q8_0`** (`OLLAMA_KV_CACHE_TYPE=q8_0`).

System prompt memisahkan batas data dan instruksi secara tegas (*anti-prompt-injection*) serta mendukung tiga mode kerja:

| Mode | Kegunaan |
| --- | --- |
| `translate` | Menerjemahkan dokumentasi teknis Inggris → Indonesia sambil mempertahankan blok kode, perintah CLI, URL, placeholder (`{{CODE_0}}`, `{variable}`), dan nama API. |
| `explain` | Menjelaskan potongan teks teknis yang dipilih ke dalam **5 poin terstruktur** Bahasa Indonesia. |
| `subtitle` | Menerjemahkan subtitle video secara kontekstual lintas *cue* yang berurutan. |

## Keamanan & Privasi

Seluruh komunikasi extension ke backend dibatasi oleh empat lapis pengamanan berikut:

1. **Penyimpanan Token Terisolasi:** `MARS_API_TOKEN` disimpan eksklusif di `chrome.storage.local` (bukan `storage.sync`) dan hanya disisipkan oleh service worker pada header `X-Mars-Token`.
2. **Validasi Origin Ketat:** Origin `chrome-extension://...` dan daftar `MARS_ALLOWED_ORIGINS` diverifikasi secara terpisah di backend.
3. **Autentikasi WebSocket:** Koneksi WebSocket wajib menyelesaikan pesan `auth` dalam batas waktu 5 detik setelah terbuka.
4. **Kebersihan Repositori:** Berkas `.env`, database SQLite (`translation_cache.db`), log runtime, dan bobot model dikecualikan dari Git.
