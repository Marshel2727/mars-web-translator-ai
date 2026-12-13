# Susunan Artikel *MarsTranslator* Berdasarkan Templat Resmi JICOM UNPAM vs BETRIK ITPA

Dokumen ini disusun langsung dari pembacaan kedua templat `.docx` di folder `Artikel/Template/`:
1. `Jicom -Template 2024 (Mentahan).docx` (JICOM UNPAM)
2. `TEMPLETE JURNAL BETRIK baru (mentahan).docx` (BETRIK ITPA)

---

## 1. Perbandingan Aturan Teknis Kedua Templat

| Komponen | **JICOM UNPAM (2024)** | **BETRIK ITPA (Baru)** |
| --- | --- | --- |
| **Kertas & Kolom** | A4 (`21 x 29,7 cm`), 1 kolom | A4, 1 kolom pada isi utama |
| **Font & Spasi Isi** | *Times New Roman* `11 pt`, **spasi `1.0` (single)**, indentasi paragraf `1 cm` | *Times New Roman* `11 pt`, **spasi `1.5`** (kecuali sub-bab `3.1 Hasil` ditulis `1.0` spasi) |
| **Panjang Artikel** | **8–12 halaman** | **8–15 halaman** |
| **Judul** | Bahasa Indonesia, **10–15 kata**, `16 pt` | *Capitalize Each Word*, **maks. 12 kata**, `16 pt` Bold Center |
| **Penulis** | Maksimal **5 penulis**, `11 pt` Bold | Format `Author1, Author2` + wajib baris **Penulis Korespondensi: nama, email** |
| **Abstrak & Abstract** | **150–200 kata**, `10 pt` *cetak miring (italic)* di dalam tabel templat | **150–300 kata**, `10 pt` *justify* spasi `1.0` (Abstrak tegak, Abstract miring) |
| **Kata Kunci** | **3–5 kata kunci**, pemisah titik koma (`;`), cetak miring | **Minimal 5 kata kunci**, pemisah koma (`,`), **wajib urut abjad** |
| **Tabel & Gambar** | Caption tabel **di atas** (`10 pt` center); caption gambar **di bawah** (`9 pt` center) | Caption tabel **di atas** (`10 pt` Bold center) + **wajib baris `Sumber : ...` di bawah tabel**; gambar **di bawah** (`10 pt` Bold center) |
| **Rumus Matematika** | Equation / MathType (*Cambria Math* `11 pt`), center, bernomor `(1)`, `(2)` | Mengikuti standar templat Word |
| **Gaya Sitasi** | **IEEE Style** (`[1]`, urut sesuai kemunculan) via Mendeley/Zotero | **IEEE Style** (`[1]`) via Mendeley |
| **Aturan Pustaka** | Min. **10 pustaka** (buku maks. 10 thn, jurnal/prosiding maks. 5 thn) + **WAJIB merujuk min. 1 artikel terbitan JICOM** | Min. **10 rujukan**, maks. **5 tahun terakhir** |

---

## 2. Susunan Artikel *MarsTranslator* — Versi Templat **JICOM UNPAM**

- **Judul (11–12 kata, masuk rentang 10–15 kata):**  
  `MarsTranslator: Arsitektur Ekstensi Peramban untuk Penerjemahan Dokumentasi Teknis Berbasis LLM Lokal Terkelola-Cache`
- **Abstrak (150–200 kata, *italic*):** Latar belakang kebutuhan penerjemahan dokumentasi teknis privat $\rightarrow$ arsitektur *MarsTranslator* (Chrome MV3 + FastAPI + Ollama `gemma4:e4b-it-qat` + *profile-bound SQLite cache*) $\rightarrow$ hasil evaluasi kuantitatif (`dataset v3.0`, latensi *cold vs warm cache*, `chrF`, pelestarian token teknis) $\rightarrow$ kesimpulan singkat.
- **Kata Kunci (3–5, pemisah `;`, *italic*):**  
  *Ekstensi Peramban; LLM Lokal; Cache Profil; Dokumentasi Teknis; Gemma 4*
- **Struktur Bab (11 pt Bold Center, penomoran 1..4):**
  1. **Pendahuluan**
     - Latar belakang masalah dokumentasi teknis berbahasa Inggris bagi pengembang Indonesia dan risiko privasi layanan *cloud*.
     - Masalah teknis LLM lokal mentah: latensi berulang, kerusakan *placeholder*/kode/URL, serta risiko *false-hit* pada *semantic cache*.
     - *State of the art* (digabung ke Pendahuluan): mengulas studi LLM lokal, dokumentasi teknis OSS, *semantic/prompt caching*, *Manifest V3*, dan terjemahan subtitel (termasuk `2024.wmt-1.17.pdf` + **wajib sisipkan 1 sitasi artikel dari JICOM UNPAM**).
     - Tujuan & kontribusi utama *MarsTranslator*.
  2. **Metode Penelitian** *(sub-bab dicetak miring, penomoran 2 digit)*
     - *2.1 Arsitektur Sistem Keseluruhan* (diagram alur 3 lapis MV3 $\leftrightarrow$ FastAPI `127.0.0.1:8000` $\leftrightarrow$ Ollama GPU + penjelasan keamanan `X-Mars-Token`).
     - *2.2 Pemindaian DOM Prioritas-Viewport & Subtitel Kontekstual* (`dom_scanner.js` `TreeWalker` + `WeakMap`, SPA `MutationObserver`, dan `subtitle_translator.js`).
     - *2.3 Manajemen Cache Terikat-Profil & Deduplikasi Berlapis* (persamaan (1) hash SHA-256 `translation_profile`, SQLite WAL V2 `get_batch`, dan `chrome.storage.local` V2).
     - *2.4 Pemaketan Batch, Pipeline QA & Pengelolaan VRAM* (batch 20 item/`4000` karakter, *fallback* per-item, validasi token teknis/URL/`{{CODE_0}}`, glosarium terkompilasi, FlashAttention + KV `q8_0`).
     - *2.5 Dataset Kurasi dan Skenario Pengujian* (`dataset v3.0`: 3.669 mentah $\rightarrow$ 1.391 terdeduplikasi; `eval=200` + `scripts/run_eval.py`).
  3. **Hasil dan Pembahasan**
     - *3.1 Pengujian Kualitas Terjemahan & Pelestarian Token Teknis* (tabel perbandingan metrik `chrF`, Token F1, *technical token preservation*, QA *rejection rate*, *batch fallback rate*).
     - *3.2 Pengujian Efisiensi Cache, Latensi & Memori GPU* (grafik/tabel *cold vs warm cache*, variasi ukuran *batch*, VRAM pada 8 GB GPU).
     - *3.3 Pembahasan* (analisis komparatif dengan studi terdahulu, *trade-off* kunci deterministik vs semantik, keterbatasan ketergantungan GPU).
  4. **Kesimpulan** *(disarankan poin-poin bernomor)*
     - Poin 1–3 hasil & kontribusi utama beserta angka evaluasi, diikuti kelebihan/kekurangan sistem serta arah pengembangan lanjutan (mis. RAG-MT lintas dokumen).
- **Ucapan Terima Kasih** *(opsional)*
- **Daftar Pustaka** *(IEEE Style urut kemunculan sitasi, minimal 10 pustaka $\le 5$ tahun untuk jurnal, termasuk min. 1 artikel JICOM)*

---

## 3. Susunan Artikel *MarsTranslator* — Versi Templat **BETRIK ITPA**

- **Judul (maks. 12 kata, *Capitalize Each Word*, Bold `16 pt` Center):**  
  `MarsTranslator: Ekstensi Peramban Penerjemahan Dokumentasi Teknis Berbasis LLM Lokal Terkelola-Cache` *(10 kata — aman di bawah batas 12 kata)*
- **Identitas Penulis:** Nama Penulis tanpa gelar + Afiliasi + `Sur-el` + baris wajib `Penulis Korespondensi: ...`
- **Abstrak & Abstract (150–300 kata, `10 pt` Justify spasi `1.0`):** Masalah, urgensi, metode/arsitektur, serta hasil angka evaluasi nyata.
- **Kata kunci (minimal 5, pemisah koma `,`, WAJIB URUT ABJAD):**  
  `Cache Profil, Dokumentasi Teknis, Ekstensi Peramban, Gemma 4, LLM Lokal`
- **Keywords (minimal 5, urut abjad):**  
  `Browser Extension, Gemma 4, Local LLM, Profile Cache, Technical Documentation`
- **Struktur Bab (`12 pt` Bold Center, penomoran 1..5):**
  1. **PENDAHULUAN** *(spasi `1.5`)*
     - Latar belakang & urgensi penerjemahan dokumentasi perangkat lunak privat di Indonesia.
     - Kesenjangan *state of the art* (gabungkan ringkasan kajian terdahulu: LLM lokal, struktur dokumentasi teknis, caching, DOM/MV3, subtitel).
     - Hipotesis/solusi yang diajukan (*MarsTranslator*) beserta sitasi IEEE.
  2. **METODOLOGI PENELITIAN** *(spasi `1.5`)*
     - `2.1 Arsitektur Sistem Lokal dan Keamanan Komunikasi` (sertakan Gambar 1: Diagram Arsitektur 3-Lapis).
     - `2.2 Strategi Pemindaian DOM, Prioritas Viewport, dan Mode Subtitel`
     - `2.3 Desain Cache Terikat-Profil dan Deduplikasi Dua Tingkat`
     - `2.4 Inferensi Ter-Batch, Pipeline QA, dan Glosarium Terkompilasi`
     - `2.5 Korpus Evaluasi dan Parameter Pengujian` (sertakan Tabel 1: Ringkasan `dataset v3.0` lengkap dengan baris `Sumber : Olahan Peneliti (2026)` di bawah tabel).
  3. **HASIL DAN PEMBAHASAN**
     - `3.1 Hasil` *(perhatikan aturan templat: sub-bab ini ditulis dalam spasi **`1.0`**)* — sajikan Tabel 2 (Hasil Evaluasi Kualitas & Fidelitas Token Teknis) dan Gambar 2 (Grafik Latensi *Cold vs Warm Cache* & Batching).
     - `3.2 Pembahasan` — uraikan temuan utama, pengaruh *profile-bound cache*, efektivitas *QA pipeline*, serta komparasi dengan penelitian terdahulu.
  4. **KESIMPULAN** *(spasi `1.5`)* — ringkasan jawaban atas tujuan penelitian dan rencana pengembangan lanjutan.
  5. **UCAPAN TERIMA KASIH**
- **DAFTAR RUJUKAN** *(IEEE Style via Mendeley, minimal 10 rujukan maks. 5 tahun terakhir)*
