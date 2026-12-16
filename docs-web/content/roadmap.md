---
title: Roadmap & Evaluasi
description: Status capaian v0.3.0-dev.1, hasil pengujian otomatis, cakupan dataset evaluasi v3, rencana pengembangan, dan solusi masalah umum.
badge: Status Proyek · v0.3.0-dev.1
---

## Status Rilis Saat Ini

Versi aktif **v0.3.0-dev.1** adalah *development snapshot* dengan fondasi backend, extension, dan harness evaluasi yang sudah terintegrasi penuh.

> [!NOTE]
> Rilis stabil ditargetkan setelah benchmark *live* pada golden dataset menggunakan `mars-translator-gemma4:latest` tercatat lengkap dan verifikasi browser nyata pada beragam situs dokumentasi selesai.

| Area | Status | Ringkasan Capaian |
| --- | --- | --- |
| **Extension Manifest V3 (`v1.2`)** | Selesai | UI 100% offline, telemetri GPU di Popup, model switcher, jeda per situs (`disabledHosts`), dan preset RTX 4060. |
| **Backend FastAPI & Cache V2** | Selesai | Autentikasi `X-Mars-Token`, validasi Origin, SQLite WAL V2 (`get_batch`), serta `translation_profile`. |
| **Integrasi Ollama Gemma 4** | Selesai | Model `mars-translator-gemma4:latest` (`num_ctx=4096`), Flash Attention, `q8_0` KV cache, dan safe VRAM switching. |
| **QA Pipeline & Glossary** | Selesai | Sanitasi delimiter, XML unescape, deteksi prompt leak/Bahasa Inggris/Mandarin, fallback per item, dan glossary regex. |
| **Unit Test Suite** | Selesai | Backend (`pytest`: **95 tests**) dan extension (`node --test`: **17 tests**). |
| **Golden Dataset V3 & Eval Runner** | Selesai | Skrip `scripts/run_eval.py` (`--offline` & `--live`) lengkap dengan scorer teknis dan pengukur latensi. |
| **Live Benchmark & Uji Browser** | Dalam Progres | Pengukuran p50/p95 `mars-translator-gemma4:latest` dan verifikasi lintas situs dokumentasi serta platform video. |

## Rencana Pengembangan

Peningkatan prioritas setelah baseline evaluasi *live* selesai:

- **Otomasi Laporan Komparasi:** Pembuatan laporan otomatis lintas versi model, revisi prompt, dan pembaruan glossary.
- **Fine-Tuning Opsional:** Penyesuaian adapter QLoRA pada `dataset/clean/train.jsonl` apabila masih ditemukan celah domain setelah evaluasi Gemma 4.
- **Packaging & Markup Extension:** Pembuatan skrip build `.zip` siap rilis beserta ikon, serta dukungan placeholder tag HTML inline (`<code>`, `<strong>`, `<a>`) untuk kalimat multi-segmen yang panjang.
- **Lisensi & Kontainerisasi:** Penambahan berkas `LICENSE`, aset tangkapan layar/diagram resmi, serta dukungan opsional Docker untuk backend FastAPI.

## Pengujian & Evaluasi Model

Dataset versi 3 telah dibersihkan dan dideduplikasi menjadi tiga split terpisah (statistik ringkas tersedia di `dataset/stats.json`):

| Split Dataset | Jumlah Pasangan | Peran |
| --- | --- | --- |
| **Train** | **1.071** | Data latih dan penyusunan pola terjemahan teknis |
| **Validation** | **120** | Penyetelan parameter dan validasi prompt |
| **Eval (`dataset/eval/eval.jsonl`)** | **200** | *Golden dataset* khusus pengukuran objektif (tidak dicampur ke data latih) |

Skrip `scripts/run_eval.py` mengukur kualitas menggunakan metrik `chrF`, `Token F1`, `Technical Preservation Rate` (kode, URL, CLI flag, placeholder, *camelCase*/*snake_case*), deteksi *prompt leak*, *QA rejection rate*, latensi `p50`/`p95`, dan *fallback rate*.

Menjalankan seluruh unit test backend dan extension:

```powershell
cd server
.\venv\Scripts\python.exe -m pytest -q

cd ..
node --test extension\tests\*.test.js
```

Menjalankan evaluasi golden dataset dalam mode **offline** maupun **live**:

```powershell
# Mode offline: memvalidasi referensi golden terhadap sanitasi, QA, dan glossary
.\server\venv\Scripts\python.exe scripts\run_eval.py --offline

# Mode live: menguji inferensi aktual ke Ollama lokal dan menyimpan laporan JSON
.\server\venv\Scripts\python.exe scripts\run_eval.py --live --limit 50 --output eval_report.json
```

## Batasan & Troubleshooting

### Batasan Sistem

- **Ketergantungan GPU:** Kecepatan terjemahan dan panjang konteks bergantung pada VRAM lokal; Ollama wajib berjalan dengan `size_vram > 0`.
- **Label UI Mikro:** Label antarmuka yang sangat pendek (`< 4` karakter) sengaja dilewati oleh pemindai DOM agar ikon, tombol kecil, dan badge tata letak tidak bergeser.

### Penanganan Masalah Umum

| Gejala / Error | Penyebab Utama | Langkah Penyelesaian |
| --- | --- | --- |
| `503 degraded` pada `GET /api/v1/health/` | Ollama belum aktif, model belum terpasang, atau tidak berjalan di VRAM | Jalankan `ollama list` dan `ollama ps`, lalu pastikan `size_vram > 0` atau restart dengan `.\scripts\start_all.ps1`. |
| Error `401` atau `403` | Token API tidak cocok atau `Origin` ditolak | Samakan nilai `MARS_API_TOKEN` di `server/.env` dengan kolom Token API di Pengaturan Extension. |
| Teks kembali ke Bahasa Inggris asli | Teks dideteksi tidak perlu diterjemahkan atau ditolak QA Pipeline | Periksa log backend (`.runtime/server.log`) untuk melihat alasan penolakan QA. |
| Model `mars-translator-gemma4:latest` belum tersedia | Model belum dibangun dari `Modelfile` | Jalankan `.\scripts\create_model.ps1` dari root repositori. |
