# Mars Web Translator AI

![Status](https://img.shields.io/badge/status-development-orange)
![Version](https://img.shields.io/badge/version-v0.3.0--dev.1-blue)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-local-009688?logo=fastapi&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-Gemma4-111111)

Penerjemah dokumentasi web lokal berbasis Chrome Extension, FastAPI, Ollama, dan model **Gemma 4** (`gemma4:e4b-it-qat`). Teks halaman dan subtitle video diproses di komputer sendiri; kode, URL, command, nama API, placeholder, dan istilah teknis dipertahankan.

Project ini dibuat sebagai penerjemah lokal untuk dokumentasi software dan AI. Isi halaman tidak perlu dikirim ke layanan penerjemahan cloud karena inferensi dilakukan oleh Ollama di komputer pengguna.

> [!IMPORTANT]
> Versi saat ini adalah **v0.3.0-dev.1**. Project mewajibkan model aktif berjalan di GPU; fallback CPU sengaja tidak disediakan.

## Komponen utama

- Chrome/Brave/Edge Extension Manifest V3 (`v1.2`, WXT + React + TypeScript) untuk teks halaman dan subtitle video.
- FastAPI di `127.0.0.1:8000`.
- Ollama dengan model resmi `mars-translator-gemma4:latest`, berbasis `gemma4:e4b-it-qat`.
- Cache browser V2 dan cache SQLite backend V2 yang terikat pada model, prompt, glossary, dan parameter inferensi (`translation_profile`).
- Token bersama `X-Mars-Token`, validasi Origin, dan verifikasi serta telemetri GPU (`gpu_percent`, `vram_bytes`).

## Fitur utama

- Menerjemahkan teks halaman dari Bahasa Inggris ke Bahasa Indonesia (mode `translate`).
- Menjelaskan teks teknis dalam 5 poin terstruktur (mode `explain`).
- Menerjemahkan subtitle video secara kontekstual lintas cue berurutan (mode `subtitle`).
- Memprioritaskan teks yang terlihat di viewport dan melanjutkan halaman di background dengan cache layout `WeakMap` serta deduplikasi intra-batch di extension dan backend.
- Jeda/aktifkan terjemahan otomatis per situs (`disabledHosts`) langsung dari Popup atau Pengaturan.
- Memproses maksimal 20 potongan teks per batch.
- Menjaga code, command, URL, path, placeholder (`{{CODE_0}}`, `{variable}`), nama API, class, function, parameter, dan istilah teknis.
- Menangani perubahan navigasi pada single-page application (SPA).
- Melakukan fallback per item ketika format batch dari model tidak valid.
- Menyimpan hasil dalam cache browser dan SQLite backend dengan single-query batch lookup (`get_batch`).
- Mengubah `translation_profile` saat model, prompt, glossary, atau parameter inferensi berubah.
- Menolak prompt leak, output kosong, karakter Mandarin, token teknis/URL yang hilang, dan hasil panjang yang masih terdeteksi sebagai Bahasa Inggris.
- Melepas model lama sebelum memuat model baru (dengan rollback otomatis) agar aman untuk GPU 8 GB VRAM, serta menampilkan persentase GPU pada Popup.

## Arsitektur

```mermaid
flowchart LR
    A[Halaman web atau subtitle] --> B[Chrome Extension MV3]
    B -->|Batch + X-Mars-Token| C[FastAPI lokal]
    C --> D{Cache translation profile}
    D -->|Cache hit| C
    D -->|Cache miss| E[Prompt + Deduplikasi + Ollama Client]
    E --> F[Gemma 4 di GPU]
    F --> G[Sanitasi + QA Pipeline]
    G --> H[Glossary]
    H --> D
    C --> B
    B --> A
```

Alur pemrosesan:

1. Extension memindai teks yang memenuhi syarat di halaman (atau mencegat subtitle video).
2. Teks dideduplikasi lalu dikirim dalam batch melalui service worker dengan header `X-Mars-Token` ke FastAPI lokal.
3. Backend memeriksa cache SQLite dalam satu query menggunakan `translation_profile`.
4. Cache miss dideduplikasi kembali dan diteruskan ke model `mars-translator-gemma4:latest` melalui Ollama.
5. Output dibersihkan (termasuk unescape XML entity), divalidasi oleh QA pipeline, dan dikoreksi oleh glossary yang sudah dikompilasi.
6. Hasil valid disimpan ke cache lalu dikembalikan ke halaman.

## Teknologi

| Bagian | Teknologi |
|---|---|
| Browser client | Chrome Extension Manifest V3 — WXT 0.21, React 19, TypeScript, Tailwind CSS v4 (100% lokal tanpa font eksternal) |
| Kontrol server | Native Messaging (`com.mars.translator`) |
| Backend | Python, FastAPI, Uvicorn |
| Model runtime | Ollama (Flash Attention + KV Cache `q8_0`) |
| Model dasar | `gemma4:e4b-it-qat` |
| Model aplikasi | `mars-translator-gemma4:latest` |
| Cache backend | SQLite dan `aiosqlite` |
| HTTP client | `httpx` |
| Validasi | Pydantic |
| Pengujian | Pytest dan Vitest |

## Struktur project

```text
mars-web-translator-ai/
├── extension/                  # Chrome Extension MV3 (WXT + React + TypeScript + Tailwind CSS v4)
│   ├── entrypoints/            # background.ts, content.ts, interceptor.ts, popup/, options/
│   ├── components/             # Komponen UI React (popup/, options/)
│   ├── lib/                    # Logika background/ dan content/
│   ├── utils/                  # API client, constants, language detector, settings, types
│   ├── public/                 # Ikon extension (icon/*.png)
│   └── tests/                  # Unit test extension (*.test.ts, Vitest)
├── native_host/                # Native Messaging host (com.mars.translator) & installer Windows
├── server/
│   ├── app/
│   │   ├── api/v1/endpoints/  # Health, models, translate, cache, WebSocket
│   │   ├── clients/           # Ollama client
│   │   ├── core/              # Config, prompt, error, security
│   │   ├── data/              # Active model dan glossary
│   │   ├── schemas/           # Request dan response models
│   │   ├── services/          # Translator, cache, model, glossary, profile
│   │   └── utils/             # Deteksi bahasa
│   └── tests/                 # Unit test backend
├── scripts/                   # Build model, startup, dan eval runner
├── dataset/eval/              # Korpus evaluasi, uji glosarium, dan dokumentasi sumber
├── docs/                      # Dokumentasi teknis
├── mars_translator_adapter/   # Artefak eksperimen Qwen2.5 terdahulu
├── Modelfile                  # Konfigurasi model resmi Gemma 4
└── README.md
```

## Persyaratan

- Windows 10/11 dengan GPU yang didukung Ollama (direkomendasikan minimal 8 GB VRAM, seperti RTX 4060).
- Python 3.11 atau lebih baru.
- Node.js dan npm (untuk build dan pengujian extension WXT).
- Ollama (`>= 0.30.5` untuk dukungan `gemma4`).
- Chrome, Brave, atau browser Chromium lain.

Project sengaja tidak menyediakan fallback CPU. Backend tidak dijalankan oleh `start_all.ps1` apabila model aktif tidak mempunyai `size_vram > 0` pada `/api/ps`.

## Clone repository

```powershell
git clone https://github.com/Marshel2727/mars-web-translator-ai.git
cd mars-web-translator-ai
```

## Instalasi backend

```powershell
cd "C:\project AI\mars-web-translator-ai\server"
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item ..\.env.example .\.env
```

Buat token acak:

```powershell
.\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Salin hasilnya ke `server/.env`:

```env
MARS_API_TOKEN=token-yang-sama-dengan-pengaturan-ekstensi
```

Token minimal 32 karakter dan tidak boleh dimasukkan ke Git. Origin web untuk development dapat diatur melalui `MARS_ALLOWED_ORIGINS`; Origin `chrome-extension://...` divalidasi terpisah.

## Membuat model Gemma 4

```powershell
cd "C:\project AI\mars-web-translator-ai"
.\scripts\create_model.ps1
```

Untuk Linux/macOS (bash):

```bash
./scripts/create_model.sh
```

Script menarik `gemma4:e4b-it-qat`, membangun `mars-translator-gemma4:latest` dari `Modelfile`, lalu menampilkan konfigurasi model. Parameter resmi saat ini adalah `num_ctx=4096`, `repeat_penalty=1`, `temperature=0.1`, `top_k=20`, dan `top_p=0.9` dengan system prompt terstruktur anti-injection.

Folder `mars_translator_adapter/` adalah artefak LoRA lama untuk Qwen2.5 3B. Adapter tersebut tidak kompatibel dan tidak diterapkan ke model Gemma 4.

## Menjalankan project

```powershell
cd "C:\project AI\mars-web-translator-ai"
.\scripts\start_all.ps1
```

Urutan startup:

1. membaca `server/app/data/active_model.json` sebagai sumber model aktif (`mars-translator-gemma4:latest`);
2. menjalankan Ollama hanya jika belum aktif (mengaktifkan `OLLAMA_FLASH_ATTENTION=1` dan `OLLAMA_KV_CACHE_TYPE=q8_0`);
3. memastikan model terpasang;
4. memuat model dan memeriksa `size_vram` melalui `/api/ps`;
5. menjalankan FastAPI hanya jika verifikasi GPU berhasil;
6. melepas model satu kali saat shutdown dan hanya menghentikan Ollama apabila script yang memulainya.

## Memasang extension

Build extension terlebih dahulu:

```powershell
cd "C:\project AI\mars-web-translator-ai\extension"
npm install
npm run build
```

Untuk mode development dengan HMR & auto-reload browser, jalankan `npm run dev`.

1. Buka `chrome://extensions`, `brave://extensions`, atau `edge://extensions`.
2. Aktifkan Developer Mode.
3. Klik **Load unpacked** dan pilih folder `extension/.output/chrome-mv3`.
4. Buka halaman **Pengaturan** Mars Translator.
5. Isi Server URL `http://127.0.0.1:8000`.
6. Salin nilai `MARS_API_TOKEN` dari `server/.env` ke kolom Token API lalu simpan (preset default **Seimbang** memakai `num_ctx=4096`, `num_predict=1024`).

Token disimpan di `chrome.storage.local`, tidak di `storage.sync`, dan hanya service worker yang menambahkannya ke request backend.

### Kontrol server ON/OFF dari Popup (Native Messaging, Windows)

1. Salin **Extension ID** (32 karakter huruf kecil `a-p`) dari `chrome://extensions`, `brave://extensions`, atau `edge://extensions`.
2. Jalankan `native_host\install_host.bat` (tanpa hak Admin) dan masukkan Extension ID tersebut (pisahkan dengan koma jika memakai lebih dari satu browser). Installer akan membuat `native_host\com.mars.translator.json` dan mendaftarkan host `com.mars.translator` di registry `HKCU` untuk Chrome, Brave, dan Edge.
3. Buka popup extension lalu gunakan tombol **Nyalakan** / **Matikan** untuk menyalakan atau menghentikan Ollama, model GPU, dan FastAPI dari browser. Jalankan `native_host\uninstall_host.bat` kapan saja untuk menghentikan server dan menghapus registrasi host.

## API

Semua endpoint REST memerlukan header:

```http
X-Mars-Token: <MARS_API_TOKEN>
```

Endpoint utama:

- `GET /api/v1/health/`
- `GET /api/v1/models/`
- `POST /api/v1/models/active`
- `POST /api/v1/translate/batch`
- `GET /api/v1/cache/stats`
- `DELETE /api/v1/cache/clear`
- WebSocket: `/api/v1/ws/health`, `/api/v1/ws/models`, `/api/v1/ws/translate`, `/api/v1/ws/cache`

### Contoh batch translation

```powershell
$token = (Get-Content .\server\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''

$body = @{
  mode = "translate"
  items = @(
    @{
      id = "item-1"
      text = "Run npm install before starting the FastAPI server."
    },
    @{
      id = "item-2"
      text = "The API is available at http://127.0.0.1:8000."
    }
  )
  options = @{
    temperature = 0.1
    top_p = 0.9
  }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/translate/batch" `
  -Headers @{ "X-Mars-Token" = $token } `
  -ContentType "application/json" `
  -Body $body
```

Contoh PowerShell health check:

```powershell
$token = (Get-Content .\server\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ -Headers @{ 'X-Mars-Token' = $token }
```

Health mengembalikan HTTP 200 hanya ketika Ollama tersedia, model aktif terpasang, dan model berjalan di GPU (lengkap dengan `gpu_percent`, `vram_bytes`, dan `size_bytes`). Kondisi dependensi yang belum siap mengembalikan HTTP 503 dengan status `degraded`.

Respons terjemahan menyertakan `translation_profile`. Nilai ini berubah ketika model, prompt, glossary, atau parameter pembangkitan berubah sehingga cache lama tidak digunakan untuk konfigurasi baru.

## Batas input

- Maksimal 20 item per batch.
- ID maksimal 128 karakter.
- Teks maksimal 4.000 karakter per item.
- Total teks maksimal 40.000 karakter per request.
- Nama model maksimal 200 karakter dan harus mengikuti pola nama Ollama.
- Mode valid: `translate`, `explain`, `subtitle`.

## Quality assurance

Sebelum hasil dikembalikan ke extension, backend:

- membersihkan delimiter dan instruksi prompt yang tidak sengaja muncul serta unescape XML entity;
- menolak hasil kosong, prompt leak, dan token teknis/URL penting yang hilang;
- mendeteksi keluaran yang masih berupa Bahasa Inggris;
- menolak karakter Mandarin yang tidak diharapkan;
- menerapkan glossary regex terkompilasi setelah hasil lolos validasi;
- melakukan fallback per item ketika output batch tidak dapat diparse;
- menyimpan hasil valid menggunakan `translation_profile` yang sesuai.

Unit test memeriksa perilaku deterministik tersebut. Folder `dataset/eval/` menyediakan split evaluasi yang dapat diukur melalui `scripts/run_eval.py`.

## Keamanan dan privasi

- Inferensi dilakukan secara lokal melalui Ollama.
- REST API memerlukan token `X-Mars-Token`.
- Origin browser dan request extension divalidasi secara terpisah.
- Token disimpan di `chrome.storage.local`, bukan `storage.sync`.
- File `.env`, database SQLite, log, dan model weights tidak dimasukkan ke Git.
- `X-Mars-Token` adalah kontrol akses localhost, bukan cloud API key, tetapi tetap tidak boleh dipublikasikan.

## Dataset

Korpus evaluasi berada di `dataset/eval/` dan digunakan untuk evaluasi terotomasi serta pengujian unit tanpa *fine-tuning* bobot model:

- `dataset/eval/eval.jsonl`: 300 pasangan segmen evaluasi (200 segmen dokumentasi teknis resmi lintas 11 situs sumber terbuka + 100 segmen variasi kondisi *whitespace*/multiline, HTML/XML/JSX/generics/entities, kode berpagar/JSON/SQL/regex/error/operator, placeholder/template, CLI/path/URL/semver/unit, UI *microcopy*, *technical subtitles*, serta AI/GPU/Chrome MV3) untuk evaluasi mutu (`chrF`, `Token F1`), pelestarian token teknis (`TTPR`), dan audit QA.
- `dataset/eval/glossary_stress.jsonl`: 41 segmen uji tekanan terminologi untuk ablasi aturan pada `glossary.json`.
- `dataset/eval/glossary_negative_guards.jsonl`: korpus penjaga negatif untuk memastikan aturan glosarium tidak mengubah istilah di luar konteks.
- `dataset/eval/SOURCES.md`: dokumentasi lengkap sumber URL resmi, rincian 300 segmen evaluasi, dan proses kurasi referensi.

## Roadmap

- [x] FastAPI backend lokal.
- [x] Chrome Extension Manifest V3.
- [x] Gemma 4 (`gemma4:e4b-it-qat`) melalui Ollama.
- [x] Cache berbasis `translation_profile` & single-query `get_batch`.
- [x] Sanitasi output, QA pipeline, validasi token teknis/URL, dan glossary terkompilasi.
- [x] Token, Origin, model, GPU telemetry, dan safe VRAM switching.
- [x] Mode khusus `subtitle`, preset RTX 4060, dan jeda per situs (`disabledHosts`).
- [x] Unit test backend (`pytest`) dan extension (`vitest`).
- [x] Korpus evaluasi resmi (`eval.jsonl`), uji glosarium (`glossary_stress.jsonl`), dan penjaga negatif.
- [x] Eval runner untuk golden dataset.
- [x] Baseline semantic fidelity dan naturalness.
- [x] Scorer untuk code, URL, placeholder, struktur, dan prompt leak.
- [ ] Perbandingan antarversi model, prompt, dan glossary secara live.
- [x] Pengukuran latency p50/p95, fallback rate, dan konsistensi beberapa run.

## Pengujian

```powershell
cd "C:\project AI\mars-web-translator-ai\server"
.\venv\Scripts\python.exe -m pytest -q

cd ..\extension
npm run compile   # Typecheck TypeScript (tsc --noEmit)
npm test          # Unit test Vitest (vitest run)
```

`extension/lib/content/page_scanner.ts` masih eksperimental, sengaja tidak dimuat oleh entrypoint, dan tidak menggunakan mode API `fix`.

## Evaluasi model (Eval Runner)

Evaluasi terhadap golden dataset (`dataset/eval/eval.jsonl`) tersedia melalui `scripts/run_eval.py` dengan metrik `chrF`, `Token F1`, `Technical Preservation Rate` (code, URL, CLI flag, placeholder, camelCase/snake_case), deteksi prompt leak, dan QA rejection rate.

Mode **offline** (memvalidasi referensi golden terhadap sanitasi output, QA pipeline, dan glossary):

```powershell
.\server\venv\Scripts\python.exe scripts\run_eval.py --offline
```

Mode **live** (menjalankan `TranslatorService.translate_batch` ke Ollama lokal dan mengukur latency p50/p95 serta fallback rate):

```powershell
.\server\venv\Scripts\python.exe scripts\run_eval.py --live --limit 50 --output eval_report.json
```

Opsi utama:

- `--dataset <path>`: path dataset JSONL (default: `dataset/eval/eval.jsonl`).
- `--limit <int>`: membatasi jumlah item yang dievaluasi.
- `--output <json_path>`: menyimpan laporan lengkap dalam format JSON.
- `--batch-size <int>`: ukuran batch untuk mode `--live` (default: `10`).

## Troubleshooting

### Health mengembalikan `503 degraded`

Pastikan Ollama berjalan, model aktif tersedia, dan model menggunakan VRAM:

```powershell
ollama list
ollama ps
```

### API mengembalikan `401` atau `403`

Pastikan token di `server/.env` sama dengan token pada pengaturan extension. Untuk request browser, pastikan Origin diizinkan oleh backend.

### Hasil kembali menjadi teks asli

Teks mungkin terdeteksi tidak perlu diterjemahkan atau output model ditolak oleh QA pipeline. Periksa log backend untuk melihat alasan penolakan.

### Model belum tersedia

```powershell
.\scripts\create_model.ps1
```

## Status rilis

Versi **v0.3.0-dev.1** adalah development snapshot. Rilis stabil baru sebaiknya dibuat setelah baseline eval live lengkap dengan `mars-translator-gemma4:latest` tersedia dan pemeriksaan browser nyata selesai.

---

Dibuat untuk membantu membaca dokumentasi software dan AI secara lokal, privat, dan tetap aman bagi struktur teknis halaman.
