---
title: Roadmap & Evaluasi
description: Status capaian v0.3.0-dev.1, hasil pengujian otomatis, cakupan korpus evaluasi, rencana pengembangan, dan solusi masalah umum.
badge: Status Proyek · v0.3.0-dev.1
---

## Status Rilis Saat Ini

Versi aktif **v0.3.0-dev.1** adalah *development snapshot* dengan fondasi backend, extension, dan harness evaluasi yang sudah terintegrasi penuh.

> [!NOTE]
> Rilis stabil ditargetkan setelah benchmark *live* pada golden dataset menggunakan `mars-translator-gemma4:latest` tercatat lengkap dan verifikasi browser nyata pada beragam situs dokumentasi selesai.

| Area | Status | Ringkasan Capaian |
| --- | --- | --- |
| **Extension Manifest V3 (`v1.2`)** | Selesai | WXT + React 19 + TypeScript + Tailwind CSS v4, UI 100% offline, telemetri GPU di Popup, model switcher, jeda per situs (`disabledHosts`), ikon rilis, script `npm run zip`, dan preset RTX 4060. |
| **Backend FastAPI & Cache V2** | Selesai | Autentikasi `X-Mars-Token`, validasi Origin, SQLite WAL V2 (`get_batch`), WebSocket streaming, serta `translation_profile`. |
| **Integrasi Ollama Gemma 4** | Selesai | Model `mars-translator-gemma4:latest` (`num_ctx=4096`), Flash Attention, `q8_0` KV cache, dan safe VRAM switching. |
| **QA Pipeline & Glossary** | Selesai | Sanitasi delimiter, XML unescape, deteksi prompt leak/Bahasa Inggris/Mandarin, fallback per item, dan 215 aturan glossary regex terkompilasi (v3.0). |
| **Unit Test Suite** | Selesai | Backend (`pytest` lintas 10 modul uji) dan extension (`vitest` + `tsc --noEmit`). |
| **Korpus Evaluasi & Eval Runner** | Selesai | Skrip `scripts/run_eval.py` (`--offline` & `--live`) serta korpus `dataset/eval/` lengkap dengan scorer teknis dan pengukur latensi. |
| **Live Benchmark & Uji Browser** | Dalam Progres | Pengukuran p50/p95 `mars-translator-gemma4:latest` lintas model/konfigurasi dan verifikasi lintas situs dokumentasi serta platform video. |

## Rencana Pengembangan

Peningkatan prioritas setelah baseline evaluasi *live* selesai:

- **Otomasi Laporan Komparasi:** Pembuatan laporan otomatis lintas versi model, revisi prompt, dan pembaruan glossary secara *live*.
- **Markup Inline Multi-Segmen:** Dukungan placeholder tag HTML inline (`<code>`, `<strong>`, `<a>`) untuk kalimat dokumentasi multi-segmen yang panjang.
- **Lisensi & Kontainerisasi:** Penambahan berkas `LICENSE`, tangkapan layar/demo resmi, serta dukungan opsional Docker untuk backend FastAPI.

## Pengujian & Evaluasi Model

Korpus evaluasi resmi berada di `dataset/eval/` dan dirancang untuk evaluasi terotomasi tanpa *fine-tuning* bobot model (rincian sumber URL dan kurasi tersedia di `dataset/eval/SOURCES.md`):

| Berkas Korpus | Jumlah Item | Peran |
| --- | --- | --- |
| **`dataset/eval/eval.jsonl`** | **500** | *Golden dataset* utama (200 segmen dokumentasi dasar + 100 variasi kondisi + 200 uji ketangguhan & adversarial) |
| **`dataset/eval/glossary_stress.jsonl`** | **215** | Uji tekanan terminologi 1:1 terhadap seluruh 215 aturan pada `server/app/data/glossary.json` |
| **`dataset/eval/glossary_negative_guards.jsonl`** | **200** | Korpus penjaga negatif untuk memastikan nol *false positive* pada istilah umum dan span terproteksi |

Skrip `scripts/run_eval.py` mengukur kualitas menggunakan metrik `chrF`, `Token F1`, `Technical Preservation Rate` (kode, URL, CLI flag, placeholder, *camelCase*/*snake_case*), deteksi *prompt leak*, *QA rejection rate*, latensi `p50`/`p95`, dan *fallback rate*.

Menjalankan seluruh unit test backend dan extension:

```powershell
cd server
.\venv\Scripts\python.exe -m pytest -q

cd ..\extension
npm run compile
npm test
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
