# Direktori `scripts/` — Otomasi Evaluasi, Eksperimen, dan Pelaporan MarsTranslator

Direktori ini mengorganisasi seluruh skrip evaluasi, eksperimen reprodusibel, pelaporan Excel/grafik, serta operasional peladen lokal MarsTranslator ke dalam **arsitektur 2 lapis** dengan paket builder Excel terpisah:

1. **Lapis 1 — Mesin Inti (`scripts/`)**: berisi skrip mesin pengolah data (*runner* evaluasi, *suite* uji *live* E2E, auditor *database* SQLite, *probe* DOM peramban, pembanding cacat QA, serta generator grafik 300 DPI) dan skrip operasional *server*/model Ollama.
2. **Lapis 2 — 15 Skrip Eksperimen 1-ke-1 (`scripts/experiments/`)**: pembungkus eksperimen deklaratif (1 skrip = 1 skenario/tahap laporan Bab 3) yang mengunci seluruh parameter protokol (`--temperature 0.0`, `--top-p 1.0`, `--warmup-batches 1`, `--repeats 3`), mendukung `--dry-run`, dan memanggil mesin inti di Lapis 1 tanpa duplikasi logika.
3. **Paket Builder Excel Modular (`scripts/excel_report/`)**: memecah penyusunan workbook 10 *sheet* `Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx` menjadi modul terstruktur berdasarkan tema (`styles`, `sheets_eval`, `sheets_live`, `sheets_charts`) yang diorkestrasi oleh `scripts/compare_qa_defects.py`.

---

## Peta Lengkap Berkas

### 1. 6 Skrip Mesin Inti Data (`scripts/`)

| Berkas | Peran Utama |
|---|---|
| `scripts/run_eval.py` | *Runner* utama evaluasi *offline* (`--offline`) dan *live* (`--live`) untuk metrik `chrF`, `Token F1`, `TTPR`, `QA` (`--qa-mode {off,base,mask}`), glosarium (`--no-glossary`), *warm-up*, dan pengulangan `n = 3`. |
| `scripts/run_live_e2e_suite.py` | *Suite* uji kotak-hitam *live* terhadap FastAPI + Ollama: Blok A (`--api-e2e`: autentikasi, CORS, REST vs WebSocket TTFW, *rollback* model, *cache*) dan Blok B (`--subtitle-e2e`: WebVTT, RTF, integritas *timestamp*). |
| `scripts/export_live_db_audit.py` | Mengekstrak audit multi-sesi kronologis dari `server/data/translation_cache.db` dan log inferensi `.runtime/server.log` ke `Artikel/eval_results/live_browser_db_audit.json`. |
| `scripts/browser_dom_probe.js` | Skrip *DevTools Console* peramban (Blok C) untuk mengukur `translated_nodes`, pelestarian `<pre>`/`<code>`, dan latensi *cold*/*warm* di halaman dokumentasi nyata. |
| `scripts/compare_qa_defects.py` | Mengaudit dan membandingkan cacat keluaran antar-konfigurasi QA (`QA-Off` vs `QA-On`), merender laporan Markdown/CSV, serta mengorkestrasi pembaruan workbook Excel melalui `scripts/excel_report/`. |
| `scripts/generate_charts.py` | Menghasilkan figur publikasi SVG + PNG 300 DPI (`Gambar 5` dan `Gambar 6` pada `Artikel/assets/`) langsung dari JSON evaluasi di `Artikel/eval_results/`. |

### 2. Paket Modular Excel (`scripts/excel_report/`)

| Modul | Peran Utama |
|---|---|
| `scripts/excel_report/__init__.py` | Titik masuk paket; mengekspor `update_excel_workbook(...)` dengan urutan baku 10 *sheet*. |
| `scripts/excel_report/styles.py` | Palet warna, tipografi, gaya *header* tabel, estimasi tinggi baris otomatis (`_estimate_row_height`), tata letak cetak A4 *landscape*, dan utilitas grafik *native* `openpyxl`. |
| `scripts/excel_report/sheets_eval.py` | Pembangun *sheet* evaluasi inti: `Checklist_Data_Bab3`, `Tabel3_Mutu_dan_Model`, `Tabel5_Ablasi_Glosarium`, `Tabel6_Model_Batch_Cache`, `Tabel7_Kualitatif`, `Ringkasan_Uji_Unit_3_1`, dan `Audit_Kerusakan_QA`. |
| `scripts/excel_report/sheets_live.py` | Pembangun *sheet* observasi *live*: `Uji_Langsung_E2E_Web` dan `Analisis_Database_Live` (beserta 2 grafik DB). |
| `scripts/excel_report/sheets_charts.py` | Pembangun *sheet* `Grafik_Evaluasi_Bab3` (5 tabel formula dan 6 grafik *native* Excel). |

### 3. 15 Skrip Eksperimen 1-ke-1 (`scripts/experiments/`)

Seluruh skrip di bawah memanfaatkan helper bersama `scripts/experiments/_common.py`. Untuk rincian matriks parameter terkunci, prasyarat, serta perintah lengkap tiap skenario, lihat [scripts/experiments/README.md](experiments/README.md).

| Kode | Berkas Skrip |
|---|---|
| `S1-A` | `scripts/experiments/exp_s1a_qa_off.py` |
| `S1-B` | `scripts/experiments/exp_s1b_qa_on.py` |
| `S2-B` | `scripts/experiments/exp_s2b_gemma4_2b.py` |
| `S2-C` | `scripts/experiments/exp_s2c_qwen35_4b.py` |
| `S2-D` | `scripts/experiments/exp_s2d_qwen3_8b.py` |
| `S2-E` | `scripts/experiments/exp_s2e_gemma4_12b.py` |
| `S3-BS1` | `scripts/experiments/exp_s3_batch_size_1.py` |
| `S3-BS5` | `scripts/experiments/exp_s3_batch_size_5.py` |
| `S3-BS20` | `scripts/experiments/exp_s3_batch_size_20.py` |
| `S4-Warm` | `scripts/experiments/exp_s4_warm_cache.py` |
| `Glosarium` | `scripts/experiments/exp_glossary_ablation.py` |
| `E2E API/WS` | `scripts/experiments/exp_live_api_ws.py` |
| `E2E Subtitel` | `scripts/experiments/exp_live_subtitle_vtt.py` |
| `Audit DB` | `scripts/experiments/exp_live_db_audit.py` |
| `Build Excel & Charts` | `scripts/experiments/build_excel_and_charts.py` |

### 4. 5 Skrip Operasional Server & Model (`scripts/`)

| Berkas | Peran Utama |
|---|---|
| `scripts/create_model.ps1` | Membangun model kustom Ollama `mars-translator-gemma4:latest` dari `Modelfile` pada Windows PowerShell. |
| `scripts/create_model.sh` | Membangun model kustom Ollama `mars-translator-gemma4:latest` dari `Modelfile` pada shell POSIX/Linux/macOS. |
| `scripts/start_server.ps1` | Menjalankan peladen FastAPI lokal (`127.0.0.1:8000`) via `server\venv` pada Windows PowerShell. |
| `scripts/start_server.sh` | Menjalankan peladen FastAPI lokal (`127.0.0.1:8000`) pada shell POSIX/Linux/macOS. |
| `scripts/start_all.ps1` | Menyalakan layanan Ollama lokal dan peladen FastAPI secara berurutan pada Windows PowerShell. |

---

## Aturan Lingkungan Python (Windows PowerShell 5.1)

- **Gunakan `server\venv\Scripts\python.exe` (dan `server\venv\Scripts\pytest.exe`)** untuk:
  - Evaluasi *offline* dan *live* (`scripts/run_eval.py`, `scripts/run_live_e2e_suite.py`, `scripts/experiments/exp_*.py`).
  - Menjalankan peladen FastAPI dan seluruh pengujian unit `pytest`.
- **Gunakan `python` sistem** untuk:
  - Tugas pelaporan yang bergantung pada pustaka `openpyxl` dan `Pillow` (`PIL`), yakni `scripts/compare_qa_defects.py`, `scripts/generate_charts.py`, dan `scripts/experiments/build_excel_and_charts.py`.
  - *(Catatan: `build_excel_and_charts.py` otomatis memakai `python` sistem untuk membangun audit DB, workbook Excel, dan grafik SVG/PNG.)*

---

## Perintah Cepat

Regenerasi penuh audit DB, laporan `.md`/`.csv`, workbook `.xlsx` (10 *sheet*), dan figur publikasi SVG/PNG:

```powershell
python scripts\experiments\build_excel_and_charts.py
```

Menjalankan *suite* pengujian unit untuk skrip evaluasi, pelaporan Excel, *live* E2E, dan validasi 15 skrip eksperimen:

```powershell
server\venv\Scripts\pytest.exe server\tests\test_eval_runner.py server\tests\test_compare_qa_defects.py server\tests\test_live_e2e_suite.py server\tests\test_experiment_scripts.py -q
```
