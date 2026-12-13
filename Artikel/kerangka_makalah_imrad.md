# Kerangka Penulisan Makalah Ilmiah (Format IMRaD)

**Judul Terpilih (ID):**  
*MarsTranslator: Arsitektur Penerjemahan Dokumentasi Teknis Pelestari Struktur Kode Berbasis LLM Lokal pada Ekstensi Peramban*

**Judul (EN):**  
*MarsTranslator: A Local LLM-Based Code-Structure-Preserving Technical Documentation Translation Architecture in a Browser Extension*

Dokumen ini memetakan seluruh komponen teknis nyata di repositori `mars-web-translator-ai` ke struktur naskah jurnal standar (IMRaD) beserta penempatan sitasi terverifikasi dari [referensi_marstranslator.bib](file:///C:/project%20AI/mars-web-translator-ai/Artikel/referensi_marstranslator.bib) serta sinkronisasi terhadap struktur draf JICOM ([MarsTranslator_JICOM_Draft_Pendahuluan_15Ref.docx](file:///C:/project%20AI/mars-web-translator-ai/Artikel/MarsTranslator_JICOM_Draft_Pendahuluan_15Ref.docx)).

---

## Abstrak (Rekomendasi 180–220 kata)
- **Konteks & Masalah:** Pengembang non-penutur jati bahasa Inggris bergantung pada dokumentasi perangkat lunak sumber terbuka, referensi API berbasis web, serta video pembelajaran teknis berbahasa Inggris. Layanan terjemahan *cloud* menimbulkan risiko privasi data internal dan ketergantungan jaringan, serta kerap merusak cuplikan kode, URL, pemformatan *markup*, dan *placeholder*. Di sisi lain, eksekusi LLM lokal pada GPU konsumen berketerbatasan memori tanpa pengendalian struktur DOM, validasi pasca-generasi, serta manajemen *cache* rentan mengalami kerusakan sintaks teknis, inkonsistensi istilah, dan latensi berulang pada halaman aplikasi halaman tunggal (SPA).
- **Solusi (*MarsTranslator*):** Arsitektur penerjemahan dokumentasi teknis Inggris–Indonesia **100% lokal** yang memadukan ekstensi peramban **Chrome Manifest V3** berbasis **WXT + React + TypeScript + Tailwind CSS v4** (`dom_scanner.ts`, `viewport_translator.ts`, `text_replacer.ts`, `subtitle_translator.ts`, `interceptor.ts`), kontrol ON/OFF peladen lokal melalui *Native Messaging* senyap (`com.mars.translator`), *backend* **FastAPI** terproteksi `X-Mars-Token` dan validasi *Origin*, serta **Ollama** (`mars-translator-gemma4:latest` di atas `gemma4:e4b-it-qat`) dengan *Flash Attention* dan kuantisasi *KV cache* `q8_0` untuk menjaga stabilitas pada GPU konsumen. Ekstraksi DOM menggunakan *TreeWalker* sadar-kode berbantuan *WeakMap* dan prioritas *viewport*; keluaran ber-batch (maksimal 20 item) divalidasi oleh *QA pipeline* pelestari kode (termasuk normalisasi spasi kode inline dan masking deterministik `{{CODE_n}}` pada *fallback*/*retry* untuk mode `translate`/`subtitle`) dan dikoreksi glosarium terkompilasi dengan *fallback* per item; serta didukung *cache* deterministik terikat-profil (`translation_profile` SHA-256 pada SQLite WAL V2 dan `chrome.storage.local` V2) plus deduplikasi dua tingkat.
- **Protokol Evaluasi & Capaian Terverifikasi:** Pengujian terotomasi (**135 kasus `pytest`** pada 7 berkas *backend* dan **42 kasus `vitest`** pada ekstensi; **177 total** dengan kelulusan 100%) serta evaluasi korpus dokumentasi teknis resmi terkurasi ([SOURCES.md](file:///C:/project%20AI/mars-web-translator-ai/dataset/eval/SOURCES.md): **200** segmen *verbatim* berbahasa Inggris dari **25** URL dokumentasi resmi lintas **11** situs, di mana **115/200 (57,5%)** memuat **242** token teknis dalam 6 kelas, **0** duplikasi, dan **0** tumpang tindih dengan `train`/`val`; dievaluasi tanpa *fine-tuning*). Pada Skenario 1 (`BS-10`, RTX 4060 8 GB), mode *QA ON v2 (Opsi B)* meningkatkan segmen bersih dan utuh dari **98,50% (197/200)** pada *QA OFF* menjadi **100,00% (200/200)** dengan *technical token preservation rate* (**TTPR**) **1,0000** (`0` cacat nyata, `0` *fail-safe* tertinggal, `mean chrF` **79,36**, `mean Token F1` **82,03**, latensi batch p50/p95 **8.806,7 / 10.143,7 ms**, dan *throughput* **63,3 tok/s**), sementara Skenario 2, 3 (`BS-1/5/20`), dan 4 (*Cold/Warm Cache*) ditandai menunggu eksekusi (*pending* `—`).

---

## 1. Pendahuluan (*Introduction*)
1. **Latar Belakang Kesenjangan Bahasa Dokumentasi Teknis:**
   - Dominasi bahasa Inggris dalam dokumentasi tertulis perangkat lunak sumber terbuka (`README` dan `CONTRIBUTING`) menjadi hambatan nyata bagi pengembang non-penutur jati bahasa Inggris (`\cite{adejumo2026bridging}`). Dalam praktik pengembangan sehari-hari, kendala pemahaman serupa turut meluas ke referensi *application programming interface* (API) berbasis web dan video pembelajaran teknis.
   - Konteks bahasa Indonesia (`EN–ID`) pada domain TI menghadapi keterbatasan korpus paralel domain-khusus serta tingginya proporsi istilah serapan dan pengenal kode yang harus dipertahankan utuh (`\cite{tan2024nusamt}`).
2. **Kelemahan Solusi Eksisting (*Problem Statement*):**
   - **Layanan Cloud:** Risiko kebocoran kode/dokumen internal, biaya berulang, dan ketergantungan koneksi (`\cite{sandrini2025beyond,balashov2026analytics}`).
   - **LLM Lokal Tanpa Kontrol Struktur & Manajemen Inferensi:** Kerusakan *placeholder* (`{{CODE_0}}`, `{variable}`), URL, sintaks kode, dan *flag* CLI (`\cite{adejumo2026bridging,waghe2026structure,hoy2025latexmt,kleidermacher2026science}`); ketidakstabilan memori pada GPU konsumen berketerbatasan VRAM tanpa kuantisasi dan mekanisme pelepasan model; latensi berulang pada navigasi SPA; serta risiko *false-hit* pada *semantic similarity cache* murni ketika membedakan nama variabel/API kecil atau perubahan glosarium (`\cite{bang2023gptcache}`).
   - **Alternatif In-Browser WebGPU vs Sidecar Lokal:** Perbandingan pendekatan di dalam *sandbox* WebGPU (`\cite{ruan2026webllm}`) versus arsitektur *Chrome MV3 + Sidecar Lokal* untuk memanfaatkan akselerasi GGUF/CUDA pada GPU konsumen dan penyimpanan SQLite WAL persisten.
3. **Kontribusi Utama & Tujuan Penelitian:**
   - **Pilar Kontribusi:**
     1. Arsitektur **end-to-end 100% lokal** berbasis Chrome MV3 (WXT + React + TypeScript + Tailwind CSS v4) + *Native Messaging* senyap (`com.mars.translator`) + FastAPI + Ollama (`gemma4:e4b-it-qat`) dengan penegakan GPU (`size_vram > 0`), *Flash Attention*, KV `q8_0`, *safe VRAM switching*, serta kontrol akses (`X-Mars-Token`, validasi *Origin*).
     2. Pipeline **ekstraksi DOM sadar-kode & prioritas viewport** (`TreeWalker` + `WeakMap` + SPA `MutationObserver`), dukungan *subtitle* WebVTT/YouTube *timedtext*, **QA Pipeline** (anti-prompt-leak, filter aksara Mandarin, pelestarian token teknis/URL, normalisasi spasi kode inline, deteksi gagal-terjemah), glosarium terkompilasi, serta *per-item fallback* & *retry* dengan masking deterministik `{{CODE_n}}`.
     3. Mekanisme **Profile-Bound Deterministic Caching (V2)** berbasis SHA-256 (`translation_profile` yang mengikat `PROMPT_VERSION`, digest glosarium, identitas model, dan opsi generasi) pada klien dan SQLite WAL (*single-query batch lookup*) beserta deduplikasi dua tingkat untuk konsistensi hasil dan percepatan respons ulang.
   - **Tujuan Penelitian:**
     1. Merancang dan mengimplementasikan arsitektur penerjemahan dokumentasi teknis Inggris–Indonesia 100% lokal berbasis ekstensi peramban Manifest V3 dan *backend* LLM pada GPU konsumen yang mampu mempertahankan struktur DOM serta elemen kode secara utuh;
     2. Mengevaluasi kualitas terjemahan dan kontribusi *QA pipeline*, perbaikan Opsi B (normalisasi spasi kode inline + masking `{{CODE_n}}`), glosarium terkompilasi, serta mekanisme *fallback* per item dalam menjaga integritas token teknis; dan
     3. Menganalisis kinerja sistem meliputi latensi, *throughput*, efisiensi VRAM, serta dampak *batching* dan *caching* deterministik berbasis profil terhadap percepatan respons ulang.

---

## 2. Tinjauan Pustaka (*Related Work*)
1. **Penerjemahan Lokal & Privasi dengan LLM Terbuka:**
   - Eksplorasi kelayakan lokal (`\cite{sandrini2025beyond}`), *benchmarking* alur kerja rahasia via Ollama (`\cite{balashov2026analytics}`), inferensi di peramban (`\cite{ruan2026webllm}`), serta konteks MT Indonesia (`\cite{tan2024nusamt}`).
   - Model ringkas modern & dampak kuantisasi: Gemma 4 + QAT (`\cite{gemmateam2026gemma4}`), TranslateGemma (`\cite{finkelstein2026translategemma}`), dan perbedaan ketahanan QAT vs PTQ 4-bit (`\cite{marie2025ptq}`).
2. **Penerjemahan Dokumentasi Teknis, Pelestarian Struktur & Glosarium:**
   - Evaluasi kegagalan struktural LLM pada Markdown/URL/kode (`\cite{adejumo2026bridging,kleidermacher2026science}`), pemisahan teks-markup (`\cite{hoy2025latexmt,waghe2026structure}`), dan injeksi terminologi/glosarium (`\cite{moslem2023adaptive,bogoychev2023terminology,kim2024efficient,merx2025tulun,dirosa2026aidaterm}`).
3. **Caching, Translation Memory & Optimasi Inferensi LLM:**
   - *Semantic caching* terpusat vs lokal (`\cite{bang2023gptcache,gill2025meancache}`), *prompt/prefix KV cache* (`\cite{gim2024promptcache,zheng2024sglang}`), RAG-MT (`\cite{wang2025ragtrans}`), *batch prompting* + risiko *positional bias* (`\cite{cheng2023batchprompting,lin2024batchprompt}`), serta efisiensi memori GPU via FlashAttention-2 & kuantisasi KV-cache (`\cite{dao2024flashattention2,liu2024kivi}`).
4. **Ekstensi Peramban MV3, Pemrosesan DOM & Subtitel Kontekstual:**
   - Keamanan & *service worker* Manifest V3 (`\cite{pantelaios2024manifest,polcak2025manifest}`), kompleksitas representasi & pemangkasan DOM (`\cite{deng2022domlm,schiepanski2025d2snap,peters2026dom}`), serta terjemahan subtitel sadar-konteks (`\cite{appicharla2025beyond,pramodya2025subtitles,cui2026vividity}`).

---

## 3. Arsitektur dan Metodologi Sistem (*Proposed Architecture* — JICOM Bab 2)
1. **Tahapan Penelitian dan Arsitektur Tiga Lapis (*Local-First*):**
   - **Tahapan Penelitian:** Identifikasi Masalah $\rightarrow$ Perancangan Arsitektur & Kurasi Korpus $\rightarrow$ Implementasi Ekstensi MV3 & Peladen Lokal $\rightarrow$ Pengujian Unit & Evaluasi Empiris.
   - **Lapis Klien (Chrome Extension MV3 — WXT + React + TypeScript + Tailwind CSS v4):** `extension/entrypoints/` (`background.ts`, `content.ts`, `interceptor.ts`, `popup/App.tsx`, `options/App.tsx`), terhubung via `extension/lib/background/worker_logic.ts` (gateway tunggal `X-Mars-Token` dari `chrome.storage.local`, pembatasan URL `localhost`/`127.0.0.1`, *Native Messaging* senyap `com.mars.translator` via `native_host.exe` / `native_host.py`, pembaruan *badge* tab, dan menu konteks klik kanan).
   - **Lapis Orkestrasi & Cache (FastAPI `127.0.0.1:8000`):** Endpoint REST (`/api/v1/health/`, `/models/`, `/models/active`, `/translate/batch`, `/cache/stats`, `/cache/clear`) dan WebSocket (`/api/v1/ws/{translate,cache,models,health}`) dengan validasi *Origin* ekstensi MV3 dan otentikasi *constant-time*.
   - **Lapis Inferensi GPU (Ollama + `Modelfile`):** Model `mars-translator-gemma4:latest` di atas `gemma4:e4b-it-qat`, `num_ctx=4096`, `temperature=0.1`, `top_k=20`, `top_p=0.9`, `repeat_penalty=1`, `OLLAMA_FLASH_ATTENTION=1`, dan `OLLAMA_KV_CACHE_TYPE=q8_0`.
2. **Pemindaian DOM Sadar-Kode, Prioritas *Viewport* & Intersepsi Subtitel (`extension/lib/content/` & `extension/utils/`):**
   - `dom_scanner.ts`: Traversal `TreeWalker` selektif dengan *layout cache* `WeakMap` agar tidak memicu *layout thrashing*; mengecualikan blok kode/penyorot sintaks (`SKIP_SELECTOR`, `hasSyntaxHighlightAncestor`), token pengenal teknis (`isCodeLikeToken`), dan halaman berbahasa Indonesia (`language_detector.ts`).
   - `viewport_translator.ts`, `text_replacer.ts`, `tooltip.ts`, & `entrypoints/content.ts`: Antrean ganda (*priority* untuk *viewport* maks 40 node vs *background* maks 500 node), pemantauan navigasi SPA (`pushState`/`replaceState`/`popstate`/`hashchange` + `MutationObserver` + filter `[data-mars-ui="true"]`), daftar pengecualian per situs (`disabledHosts`) dan situs *AI chat* (`BLOCKED_HOSTS`), serta *tooltip* Shadow DOM aman-XSS.
   - `subtitle_translator.ts` & `entrypoints/interceptor.ts`: Intersepsi `fetch`, `XMLHttpRequest`, `TextTrack.prototype.addCue`, dan elemen `<track>` untuk format WebVTT serta YouTube `timedtext` JSON dengan terjemahan kontekstual lintas *cue* (`mode="subtitle"`).
3. **Pemaketan *Batch*, *QA Pipeline*, Glosarium Terkompilasi & *Fallback* Opsi B (`server/app/`, JICOM Subbab 2.3):**
   - `prompts.py` (`PROMPT_VERSION = "5"`) & `translator_service.py`: Pemaketan hingga `MAX_BATCH_ITEMS = 20` segmen / `MAX_BATCH_CHARS = 4000` dengan XML *escaping* anti-*prompt injection* dan format penomoran `[1]..[N]`; apabila parsing kelompok gagal atau item ditolak QA, sistem melakukan cadangan per butir (`_translate_items_individually`).
   - *QA Pipeline* pasca-generasi & normalisasi spasi kode inline (JICOM Subbab 2.3.2): *XML entity unescaping*, pembersihan pembatas/tag `<item>` sisa, penolakan *prompt leak*, keluaran kosong, karakter Mandarin (`CHINESE_CHAR_RE`), hilangnya *placeholder* `{{CODE_n}}` dan URL, serta deteksi segmen panjang yang masih berbahasa Inggris (`language_detector.py`). Pada revisi **Opsi B**, ditambahkan `_normalize_code_spacing` dan `_restore_inline_code_spans` untuk memulihkan spasi operator/delimiter (`=`, `!=`, `<`, `>`, dll. tanpa melonggarkan tanda hubung `-` seperti `Future-like` maupun *flag* CLI `--dry-run`) pada *span backtick* sehingga mencegah penolakan *false positive* (seperti `eval-168`).
   - Koreksi glosarium terkompilasi & *fallback* masking `{{CODE_n}}` (JICOM Subbab 2.3.3): Koreksi regex terkompilasi melalui `GlossaryService.apply` (`server/app/data/glossary.json`), serta mekanisme **Opsi B** berupa *masking* deterministik *inline-code* (`_mask_inline_code` / `_unmask_inline_code` menggunakan *placeholder* `{{CODE_n}}` non-kolisi) selama *fallback* per item (`_translate_items_individually`) maupun *retry* tertarget pada `translate()` ketika QA menolak karena `MISSING_TECH_TOKEN_FEEDBACK`; diterapkan hanya untuk mode `translate` dan `subtitle`, serta dikecualikan pada mode `explain` agar semantik kode tetap terlihat oleh LLM.
4. **Caching Deterministik Berbasis Profil & Pengelolaan VRAM (`cache_service.py`, `profile_service.py`, `model_service.py`, `text_replacer.ts`):**
   - Formulasi kunci cache komposit `(text_hash, mode, translation_profile)`, di mana `translation_profile` adalah hash SHA-256 dari `{version, prompt_version, glossary_digest, model, options}` (`num_ctx`, `num_predict`, `temperature`, `top_p`).
   - Pemilihan kunci deterministik dibandingkan *semantic cache* untuk mencegah *false-hit* ketika terdapat perubahan aturan glosarium, versi prompt, opsi generasi, atau perbedaan karakter kecil pada token API/kode.
   - Deduplikasi dua tingkat (klien di `viewport_translator.ts` dan peladen di `translator_service.py`), *single-query batch lookup* (`get_batch`) pada SQLite WAL (`schema_version = 2`), serta *cache* persisten klien V2 (`marsTranslationCacheV2` di `chrome.storage.local`, kapasitas 3.000 entri).
   - `model_service.py` & `ollama_client.py`: Penegakan wajib GPU (`size_vram > 0`, tanpa *CPU fallback*), *Flash Attention* & *KV cache* `q8_0`, pelepasan model aktif sebelum pemuatan model baru dengan *rollback* otomatis, serta telemetri `gpu_percent`, `vram_bytes`, dan `size_bytes` agar adaptif lintas kapasitas GPU konsumen.
   - Verifikasi rekayasa terotomasi saat ini mencakup **135 kasus uji *backend*** (`pytest` pada 7 berkas, termasuk `test_compare_qa_defects.py`) dan **42 kasus uji ekstensi** (`vitest` pada 7 berkas), total **177 kasus uji** dengan kelulusan 100%.

---

## 4. Desain Eksperimen dan Protokol Evaluasi (*Experimental Setup* — JICOM Subbab 2.5)
1. **Korpus Evaluasi Dokumentasi Teknis Resmi ([SOURCES.md](file:///C:/project%20AI/mars-web-translator-ai/dataset/eval/SOURCES.md), JICOM Subbab 2.5.1):**
   - **200** segmen berbahasa Inggris diambil secara *verbatim* dari **25 URL** dokumentasi teknis resmi lintas **11 situs** sumber terbuka (*Chrome Extensions Docs*, *Docker Docs*, *FastAPI Docs*, *Git Docs*, *MDN Web Docs*, *Ollama Docs*, *Pytest Docs*, *Python Docs*, *React Docs*, *TypeScript Docs*, dan *Vite Docs*) mencakup domain `documentation`, `programming`, `devops`, dan `ai`.
   - Sebanyak **115/200 (57,5%)** segmen memuat total **242 token teknis** across **6 kelas** — yaitu *inline code* `` `...` `` (pada 107 item), identifikasi `snake_case` (30 item), identifikasi `camelCase` (26 item), CLI `--flag` (18 item), URL `http://`/`https://` (12 item), dan template `{placeholder}` (4 item) — sedangkan **85/200 (42,5%)** merupakan prosa teknis tanpa token khusus; panjang segmen berkisar 5–58 kata (rata-rata 22,4 kata), terverifikasi **0** duplikasi internal dan **0** tumpang tindih dengan `dataset/clean/train.jsonl` maupun `dataset/clean/val.jsonl`, serta dievaluasi langsung tanpa *fine-tuning*.
2. **Lingkungan Perangkat Keras, Skalabilitas GPU & Skenario Ablasi (JICOM Subbab 2.5.2 & 2.5.3):**
   - **Lingkungan Uji (*Testbed* Representatif):** GPU konsumen 8 GB VRAM (RTX 4060, Ollama + `mars-translator-gemma4:latest` di atas `gemma4:e4b-it-qat`, FlashAttention + KV `q8_0`), dieksekusi melalui `scripts/run_eval.py`. Verifikasi terotomasi dijalankan penuh (**135 `pytest`** di 7 berkas + **42 `vitest`** di 7 berkas = **177** kasus uji).
   - **Skalabilitas Arsitektur Lintas Kelas GPU:**
     - **GPU >=12 GB VRAM:** *full GPU offload* (`gpu_percent = 100%`) dengan ruang lebih longgar untuk `num_ctx` atau model berparameter lebih besar melalui fitur ganti model aktif (`POST /models/active`).
     - **GPU 4–6 GB VRAM:** didukung melalui pemilihan model terkuantisasi lebih ringkas (kelas 1B–3B) dan penyesuaian preset `num_ctx = 2048`, serta indikator peringatan `gpu_percent < 100%` (*partial CPU/RAM offload*) pada antarmuka Popup.
     - **CPU-only:** ditolak secara eksplisit oleh *GPU gate* (`size_vram > 0`) demi menjaga responsivitas penerjemahan web dan *subtitle* waktu nyata.
   - **Skenario 1 (Ablasi *QA Pipeline* + Glosarium & Audit Kerusakan):** Membandingkan `S1-A` (*QA OFF*), `S1-B v1` (*QA ON v1* sebelum Opsi B), dan `S1-B v2` (*QA ON v2 Opsi B*) pada `BS-10`, dilengkapi audit kerusakan per kategori melalui `scripts/compare_qa_defects.py`.
   - **Skenario 2 (Perbandingan Model Lokal):** Membandingkan `mars-translator-gemma4:latest` (`gemma4:e4b-it-qat`) terhadap model lokal pembanding kelas 4B/8B (atau 12B) pada perangkat RTX 4060 8 GB yang sama (menunggu eksekusi).
   - **Skenario 3 (Kinerja Pemaketan *Batch*):** Variasi *batch size* (`BS-1`, `BS-5`, `BS-10`, `BS-20`) terhadap latensi batch & per item (p50/p95), *throughput* (`seg/s`, `tok/s`), dan *batch fallback rate* (`\cite{cheng2023batchprompting,lin2024batchprompt}`).
   - **Skenario 4 (Efisiensi *Cache* & VRAM):** Pengujian *Cold Cache* vs *Warm Cache* (`BS-10`) serta pengukuran konsumsi VRAM (`gpu_vram_mb` & `gpu_percent`).
3. **Metrik Evaluasi (`scripts/run_eval.py` & `scripts/compare_qa_defects.py`):**
   - **Akurasi Permukaan & Morfologi:** `chrF` (`\cite{popovic2017chrfpp}`) dan Token F1 (`0–100`).
   - **Fidelitas Struktural & Audit Cacat Deterministik (`scripts/compare_qa_defects.py`):** *Technical Token Preservation Rate* (`TTPR` pada 200 segmen & 115 segmen bertoken), *QA Rejection Rate*, *Prompt Leak Rate*, *Batch Fallback Rate*, jumlah **Segmen Bersih & Utuh (0 cacat)**, **Segmen Fail-Safe**, serta 7 kategori cacat: (1) bocor entitas XML / tag `<item>`, (2) token teknis rusak/hilang, (3) pergeseran spasi operator token, (4) kebocoran prompt internal, (5) kontaminasi aksara CJK, (6) keluaran kosong, dan (7) gagal terjemah diam-diam.
   - **Kinerja Sistem:** Persentil latensi batch & per item (p50/p95), *throughput* (`seg/s` dan `tok/s`), serta pemakaian VRAM (`gpu_vram_mb` dan `gpu_percent`).

---

## 5. Hasil, Pembahasan & Keterbatasan (*Results & Discussion* — JICOM Bab 3)
*Seluruh angka terisi di bawah ini bersumber langsung dari laporan live `s1_off.json`, `s1_on_v1_bs10.json`, `s1_on_bs10.json`, dan `qa_defect_comparison.md`. Skenario yang belum dijalankan (`S2`, `S3 BS-1/5/20`, `S4 Cold/Warm Cache`) ditandai eksplisit sebagai `—` tanpa angka fabrikasi.*

### 5.1 Ringkasan Evaluasi Mutu & VRAM (Skenario 1 & Skenario 2 — Tabel 3 JICOM)

| Konfigurasi / Model | Mean chrF | Mean Token F1 | TTPR (200) | TTPR (115 Bertoken) | Segmen Bersih & Utuh | VRAM (MB / GPU%) |
|---|---:|---:|---:|---:|---:|---:|
| `S1-A` (`QA OFF`, `BS-10`) | 79,63 | 82,23 | 0,9930 | 0,9878 | 197 (98,50%) | 2824,6 / 100% |
| `S1-B v1` (`QA ON v1`, Sebelum Opsi B, `BS-10`) | 78,85 | 81,40 | 1,0000 | 1,0000 | 198 (99,00%) | 2824,6 / 100% |
| `S1-B v2` (`QA ON v2 Opsi B`, `BS-10`) | **79,36** | **82,03** | **1,0000** | **1,0000** | **200 (100,00%)** | 2824,6 / 100% |
| Delta (`S1-B v2 − S1-A`) | −0,27 | −0,20 | +0,0070 | +0,0122 | +3 (+1,50 pp) | 0,0 / 0% |
| `S2-A` (Model Pembanding 4B) | — | — | — | — | — | — |
| `S2-B` (Model Pembanding 8B #1) | — | — | — | — | — | — |
| `S2-C` (Model Pembanding 8B #2) | — | — | — | — | — | — |

### 5.2 Audit Klasifikasi Kerusakan Keluaran (`Audit_Kerusakan_QA` — Tabel 4 JICOM)

| Metrik / Kategori Cacat | QA OFF (`s1_off.json`) | QA ON v1 (`s1_on_v1_bs10.json`) | QA ON v2 Opsi B (`s1_on_bs10.json`) |
|---|---:|---:|---:|
| Total Segmen Uji | 200 | 200 | 200 |
| Segmen Bersih & Utuh (0 Cacat) | 197 (98,50%) | 198 (99,00%) | **200 (100,00%)** |
| Segmen Rusak (>= 1 Cacat Nyata) | 3 (1,50%) | 0 (0,00%) | 0 (0,00%) |
| Segmen Fail-Safe (Ditolak QA, Kembali ke Asli) | 0 (0,00%) | 2 (1,00%) | 0 (0,00%) |
| Token Teknis Rusak / 242 | 3 | 0 | 0 |
| Cacat: Bocor Entitas XML / Tag `<item>` | 2 (`eval-76`, `eval-179`) | 0 | 0 |
| Cacat: Token Teknis Rusak / Hilang | 2 (`eval-55`, `eval-76`) | 0 | 0 |
| Cacat Lainnya (Spasi Operator, Prompt Leak, CJK, Kosong, Gagal Diam-Diam) | 0 | 0 | 0 |
| Batch Fallback Calls | 0 (0,00%) | 2 (10,00%) | 1 (5,00%) |

### 5.3 Kinerja Pemaketan *Batch* & Efisiensi *Cache* (Skenario 3 & 4 — Tabel 5 JICOM)

| Skenario / Konfigurasi | Total Waktu (s) | Batch p50 / p95 (ms) | Per-Item p50 / p95 (ms) | Throughput (seg/s) | Throughput (tok/s) | Fallback Calls |
|---|---:|---:|---:|---:|---:|---:|
| `BS-1` (Skenario 3) | — | — | — | — | — | — |
| `BS-5` (Skenario 3) | — | — | — | — | — | — |
| `BS-10` (`QA ON v2 Opsi B`) | 177,39 | 8806,7 / 10143,7 | 880,7 / 1014,4 | 1,13 seg/s | 63,3 tok/s | 1 (5,00%) |
| `BS-20` (Skenario 3) | — | — | — | — | — | — |
| `Cold Cache (BS-10)` (Skenario 4) | — | — | — | — | — | — |
| `Warm Cache (BS-10)` (Skenario 4) | — | — | — | — | — | — |

*(Catatan pembanding internal Skenario 1 pada `BS-10`: `QA OFF` mencatat 189,50 s, p50/p95 batch 9303,1 / 11376,7 ms, 1,06 seg/s, 54,4 tok/s; `QA ON v1` mencatat 197,68 s, p50/p95 batch 9615,9 / 12811,7 ms, 1,01 seg/s, 54,5 tok/s, 2 fallback.)*

### 5.4 Perbandingan Kualitatif Sampel Dokumentasi Resmi (Tabel 6 JICOM)
- **`eval-76`** (*TypeScript generics*): `QA OFF` membocorkan entitas XML `&lt;number&gt;` dan `&lt;U&gt;` (`TTPR=0,60`, `chrF=82,44`); `QA ON v2 (Opsi B)` memulihkan menjadi `Array<number>` dan `T<U>` (`TTPR=1,00`, `chrF=86,64`).
- **`eval-179`** (*Git `--fixup=`*): `QA OFF` membocorkan `&lt;commit&gt;` (`chrF=72,07`, `TTPR=1,00`); `QA ON v2 (Opsi B)` memulihkan `<commit>` secara bersih (`chrF=82,01`, `TTPR=1,00`).
- **`eval-55`** (*Python asyncio `Future-like`*): `QA OFF` merusak `` `Future-like` `` menjadi `` `Future` `` (`TTPR=0,00`, `chrF=69,76`); `QA ON v1` menolak dan kembali *fail-safe* ke teks Inggris asli (`chrF=35,12`); `QA ON v2 (Opsi B)` berhasil menerjemahkan utuh via *masking* `{{CODE_n}}` menjadi *"Objek `Future-like` yang menjalankan coroutine Python. Tidak aman untuk thread."* (`TTPR=1,00`, `chrF=80,09`).
- **`eval-168`** (*Python venv `sys.prefix!= sys.base_prefix`*): `QA OFF` bersih (`chrF=94,64`); `QA ON v1` mengalami penolakan *false positive* akibat perubahan spasi operator (`chrF=44,63`); `QA ON v2 (Opsi B)` menerima hasil bersih (`chrF=94,64`, `TTPR=1,00`) berkat `_normalize_code_spacing` + `_restore_inline_code_spans`.
- **`eval-98`** (*FastAPI path `/users/{user_id}`*): Baik `QA OFF` maupun `QA ON v2 (Opsi B)` menjaga seluruh token `` `/users/{user_id}` ``, `` `/users/me` ``, `` `user_id` ``, dan `` `"me"` `` secara utuh (`TTPR=1,00`, `chrF=64,12`).

### 5.5 Diskusi Keterbatasan & Pengembangan Lanjutan
- **Kontribusi Komponen pada Dokumentasi Umum:** Glosarium bawaan (`glossary.json`) berorientasi pada istilah spesifik domain/UI sehingga mencatat `0/200` *hit* pada korpus dokumentasi resmi lintas situs; hal ini menegaskan bahwa peningkatan segmen bersih dari `98,50%` menjadi `100,00%` pada Skenario 1 murni didorong oleh sanitasi entitas XML, *QA pipeline*, serta mekanisme Opsi B (`_normalize_code_spacing`, `_restore_inline_code_spans`, dan *masking* `{{CODE_n}}`).
- **Keterbatasan Perangkat Uji & Status Skenario Lanjutan:** Evaluasi live saat ini dieksekusi pada satu kelas GPU konsumen 8 GB VRAM (RTX 4060) dengan penegakan wajib GPU (`size_vram > 0`, tanpa *CPU fallback*), dan komparasi penuh lintas model (`S2`), ukuran *batch* (`S3`: `BS-1/5/20`), serta *Cold/Warm Cache* (`S4`) akan dilengkapi setelah pengisian sel `—` pada Tabel 3 dan Tabel 5.
- **Agenda Lanjutan:** *Benchmarking* lintas kelas GPU (4–6 GB, >=16 GB, serta *unified memory*), perluasan glosarium dinamis berbasis RAG-MT lintas halaman (`\cite{wang2025ragtrans}`), serta pemanfaatan penuh jalur WebSocket dan *prefix KV reuse* pada level *runtime* (`\cite{gim2024promptcache,zheng2024sglang}`).

---

## 6. Kesimpulan (*Conclusion* — JICOM Bab 4)
- Ringkasan pencapaian arsitektur *MarsTranslator* dalam menghadirkan penerjemahan dokumentasi teknis Inggris–Indonesia yang **100% lokal dan privat**, mampu **melestarikan struktur DOM serta elemen kode secara utuh** (dibuktikan oleh tercapainya **100,00% segmen bersih dan utuh (200/200)** serta **TTPR 1,0000** pada 242 token teknis di Skenario 1 dengan *QA ON v2 Opsi B*, turun dari 3 segmen rusak pada *QA OFF* dan 2 segmen *fail-safe* pada *QA ON v1*, serta didukung kelulusan 100% pada **177** kasus uji terotomasi), dan berjalan stabil pada GPU konsumen 8 GB VRAM (`2824,6 MB`, `100% GPU`). Finalisasi butir kesimpulan komparatif lintas model, *batching*, dan *cache* akan diselesaikan setelah eksekusi Skenario 2, 3, dan 4 lengkap.
