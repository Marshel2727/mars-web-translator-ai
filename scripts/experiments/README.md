# Skrip Eksperimen Reprodusibel Bab 3 (`scripts/experiments/`)

Direktori ini berisi **15 skrip eksperimen 1-ke-1** beserta utilitas bersama [`_common.py`](_common.py) untuk mereproduksi seluruh eksperimen Bab 3 (Skenario 1–4, Ablasi Glosarium, Uji E2E API/WebSocket/WebVTT, Audit Database SQLite Live, serta regenerasi Excel & grafik publikasi).

Setiap skrip mendukung flag `--dry-run` (atau `--print-json`) untuk mencetak spesifikasi JSON protokol ilmiah dan daftar perintah lengkap tanpa memanggil Ollama atau menimpa berkas hasil.

## Matriks Reproduksibilitas Eksperimen (1-ke-1)

| Kode | Skrip | Dataset / Input | Parameter Terkunci | Output | Target Excel / Jurnal |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `S1-A` | [`exp_s1a_qa_off.py`](exp_s1a_qa_off.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--live --qa-mode off --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10` | `Artikel/eval_results/s1_off_t0.json` | `Tabel3_Mutu_dan_Model`, `Audit_Kerusakan_QA`, `Tabel7_Kualitatif` |
| `S1-B` / `S2-A` / `S3-BS10` | [`exp_s1b_qa_on.py`](exp_s1b_qa_on.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--live --qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10` | `Artikel/eval_results/s1_mask_t0.json` | `Tabel3_Mutu_dan_Model`, `Tabel6_Model_Batch_Cache`, `Audit_Kerusakan_QA`, `Tabel7_Kualitatif` |
| `S2-B` | [`exp_s2b_gemma4_2b.py`](exp_s2b_gemma4_2b.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--model gemma4:e2b-it-qat --qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10` | `Artikel/eval_results/s2_e2b.json` | `Tabel3_Mutu_dan_Model`, `Tabel6_Model_Batch_Cache`, Gambar 5a |
| `S2-C` | [`exp_s2c_qwen35_4b.py`](exp_s2c_qwen35_4b.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--model qwen3.5:4b --qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10` | `Artikel/eval_results/s2_qwen35_4b.json` | `Tabel3_Mutu_dan_Model`, `Tabel6_Model_Batch_Cache`, Gambar 5a |
| `S2-D` | [`exp_s2d_qwen3_8b.py`](exp_s2d_qwen3_8b.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--model qwen3:8b --qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10` | `Artikel/eval_results/s2_qwen3_8b.json` | `Tabel3_Mutu_dan_Model`, `Tabel6_Model_Batch_Cache`, Gambar 5a |
| `S2-E` | [`exp_s2e_gemma4_12b.py`](exp_s2e_gemma4_12b.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--model gemma4:12b-it-qat --qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10`, `REQUEST_TIMEOUT=300` | `Artikel/eval_results/s2_12b.json` | `Tabel3_Mutu_dan_Model`, `Tabel6_Model_Batch_Cache`, Gambar 5a |
| `S3-BS1` | [`exp_s3_batch_size_1.py`](exp_s3_batch_size_1.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 1` | `Artikel/eval_results/s3_bs1.json` | `Tabel6_Model_Batch_Cache` Blok B, Gambar 5b |
| `S3-BS5` | [`exp_s3_batch_size_5.py`](exp_s3_batch_size_5.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 5` | `Artikel/eval_results/s3_bs5.json` | `Tabel6_Model_Batch_Cache` Blok B, Gambar 5b |
| `S3-BS20` | [`exp_s3_batch_size_20.py`](exp_s3_batch_size_20.py) | `dataset/eval/eval.jsonl` (`N=500`) | `--qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 20` | `Artikel/eval_results/s3_bs20.json` | `Tabel6_Model_Batch_Cache` Blok B, Gambar 5b |
| `S4-Warm` | [`exp_s4_warm_cache.py`](exp_s4_warm_cache.py) | `dataset/eval/eval.jsonl` (`N=500`) | 2 tahap: (1) warm-fill `--use-cache --warmup-batches 0 --repeats 1`; (2) ukur `--use-cache --warmup-batches 1 --repeats 3 --shuffle-seed 42`, `T=0.0`, `top_p=1.0`, `BS=10` | `Artikel/eval_results/s4_warm_bs10.json` | `Tabel6_Model_Batch_Cache` Blok C, Gambar 6b |
| `Glossary-Ablation` | [`exp_glossary_ablation.py`](exp_glossary_ablation.py) | `dataset/eval/glossary_stress.jsonl` (`N=215`) | 2 tahap: (1) `--no-glossary`; (2) default ON (`--qa-mode mask --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 1 --batch-size 10`) | `Artikel/eval_results/glossary_live_off.json`, `Artikel/eval_results/glossary_live_on.json` | `Tabel5_Ablasi_Glosarium` Blok B |
| `Live-API-WS` | [`exp_live_api_ws.py`](exp_live_api_ws.py) | FastAPI lokal (`127.0.0.1:8000`) | `run_live_e2e_suite.py --api-e2e` (`E2E-1..E2E-8`) | `Artikel/eval_results/live_api_e2e.json` | `Uji_Langsung_E2E_Web` Blok A, Gambar 6a |
| `Live-Subtitle-VTT` | [`exp_live_subtitle_vtt.py`](exp_live_subtitle_vtt.py) | `dataset/eval/sample_tech_lecture.vtt` (`45` cue) | `run_live_e2e_suite.py --subtitle-e2e` | `Artikel/eval_results/live_subtitle_e2e.json`, `Artikel/eval_results/sample_tech_lecture_id.vtt` | `Uji_Langsung_E2E_Web` Blok B, Gambar 6b |
| `Live-DB-Audit` | [`exp_live_db_audit.py`](exp_live_db_audit.py) | `server/data/translation_cache.db`, `.runtime/server.log` | `export_live_db_audit.py` (pemisahan sesi `>=600s`, pelestarian `server_log_inference` Sesi 1) | `Artikel/eval_results/live_browser_db_audit.json` | `Uji_Langsung_E2E_Web` Blok D, `Analisis_Database_Live` |
| `Build-Excel-Charts` | [`build_excel_and_charts.py`](build_excel_and_charts.py) | Seluruh JSON di `Artikel/eval_results/` | Python sistem (`openpyxl` + `Pillow`), cek kunci `~$Data_Evaluasi_Bab3_MarsTranslator.xlsx`, opsional `--skip-db` / `--skip-charts` | `Data_Evaluasi_Bab3_MarsTranslator.xlsx`, `.md`, `.csv`, `gambar5`, `gambar6` | Seluruh 10 sheet Excel + figur naskah JICOM |

---

## Perintah PowerShell Siap Salin

### 1. Inspeksi Protokol (`--dry-run`, aman tanpa eksekusi Ollama)

```powershell
Get-ChildItem scripts\experiments\*.py -Exclude _common.py | ForEach-Object {
    server\venv\Scripts\python.exe $_.FullName --dry-run
}
```

### 2. Menjalankan Eksperimen Tunggal (Butuh Ollama Aktif)

```powershell
$env:NO_PROXY = "127.0.0.1,localhost"

# Skenario 1 (QA-Off vs QA-Mask)
server\venv\Scripts\python.exe scripts\experiments\exp_s1a_qa_off.py
server\venv\Scripts\python.exe scripts\experiments\exp_s1b_qa_on.py

# Skenario 2 (Pembandingan 4 Model Pembanding; S2-A memakai s1_mask_t0.json)
server\venv\Scripts\python.exe scripts\experiments\exp_s2b_gemma4_2b.py
server\venv\Scripts\python.exe scripts\experiments\exp_s2c_qwen35_4b.py
server\venv\Scripts\python.exe scripts\experiments\exp_s2d_qwen3_8b.py
server\venv\Scripts\python.exe scripts\experiments\exp_s2e_gemma4_12b.py

# Skenario 3 (Variasi Batch Size; BS-10 memakai s1_mask_t0.json)
server\venv\Scripts\python.exe scripts\experiments\exp_s3_batch_size_1.py
server\venv\Scripts\python.exe scripts\experiments\exp_s3_batch_size_5.py
server\venv\Scripts\python.exe scripts\experiments\exp_s3_batch_size_20.py

# Skenario 4 & Ablasi Glosarium Live
server\venv\Scripts\python.exe scripts\experiments\exp_s4_warm_cache.py
server\venv\Scripts\python.exe scripts\experiments\exp_glossary_ablation.py
```

### 3. Uji Langsung FastAPI & WebVTT (Butuh Server FastAPI + Ollama Aktif)

```powershell
server\venv\Scripts\python.exe scripts\experiments\exp_live_api_ws.py
server\venv\Scripts\python.exe scripts\experiments\exp_live_subtitle_vtt.py
server\venv\Scripts\python.exe scripts\experiments\exp_live_db_audit.py
```

### 4. Meregenerasi Excel, Laporan Markdown/CSV, dan Grafik Publikasi

```powershell
python scripts\experiments\build_excel_and_charts.py
# Opsional: lewati audit DB atau render grafik
python scripts\experiments\build_excel_and_charts.py --skip-db --skip-charts
```

> **Catatan Arsip:** Berkas evaluasi historis versi awal (`N=200`: `s1_off.json`, `s1_on_bs10.json`, `s1_on_v1_bs10.json`, `s1_base_t0.json`) telah dipindahkan ke `Artikel/eval_results/archive_n200/` agar folder utama `Artikel/eval_results/` hanya memuat hasil resmi `N=300` dan `N=41`.
