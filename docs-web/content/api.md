---
title: Referensi API
description: Dokumentasi lengkap endpoint REST, channel WebSocket, autentikasi X-Mars-Token, batas validasi Pydantic, kode error, dan konfigurasi server.
badge: Backend API · /api/v1
---

## Ringkasan Endpoint

Seluruh layanan backend FastAPI tersedia di bawah prefix `/api/v1` dengan autentikasi token lokal.

| Protokol | Endpoint | Fungsi |
| --- | --- | --- |
| `GET` | `/api/v1/health/` | Memeriksa kesiapan Ollama, model aktif, dan status VRAM GPU |
| `GET` | `/api/v1/models/` | Mengambil daftar model terpasang dan model aktif saat ini |
| `POST` | `/api/v1/models/active` | Mengganti model aktif dengan verifikasi VRAM dan rollback aman |
| `POST` | `/api/v1/translate/batch` | Menerjemahkan atau menjelaskan 1–20 teks dalam satu batch |
| `GET` | `/api/v1/cache/stats` | Melihat jumlah entri, ukuran database SQLite, dan versi skema |
| `DELETE` | `/api/v1/cache/clear` | Menghapus seluruh entri cache terjemahan pada backend |
| `WS` | `/api/v1/ws/health` | Pemantauan status kesehatan server secara *real-time* |
| `WS` | `/api/v1/ws/models` | Sinkronisasi daftar dan status model secara *real-time* |
| `WS` | `/api/v1/ws/translate` | Kanal terjemahan interaktif melalui WebSocket |
| `WS` | `/api/v1/ws/cache` | Pemantauan dan kontrol cache melalui WebSocket |

## Base URL & Autentikasi

Pada lingkungan pengembangan lokal, server mendengarkan alamat berikut:

```text
Base URL : http://127.0.0.1:8000
Prefix   : /api/v1
```

Setiap permintaan REST wajib menyertakan header `X-Mars-Token` yang nilainya sama dengan `MARS_API_TOKEN` di `server/.env` (minimal 32 karakter), serta berasal dari `Origin` yang diizinkan (`chrome-extension://...` atau `MARS_ALLOWED_ORIGINS`):

```http
X-Mars-Token: <MARS_API_TOKEN>
```

## Endpoint REST

### Health Check

```http
GET /api/v1/health/
```

Mengembalikan status HTTP `200 OK` hanya apabila Ollama aktif, model terpasang, dan Ollama melaporkan `size_vram > 0`. Jika salah satu syarat belum terpenuhi, backend mengembalikan HTTP `503` dengan `"status": "degraded"`.

Contoh respons `200 OK`:

```json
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
```

Contoh uji cepat melalui PowerShell:

```powershell
$token = (Get-Content .\server\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ -Headers @{ "X-Mars-Token" = $token }
```

### Manajemen Model

```http
GET /api/v1/models/
POST /api/v1/models/active
```

Endpoint `GET` mengembalikan daftar model Ollama terpasang dan nilai `active_model` dari `server/app/data/active_model.json`. Endpoint `POST` mengganti model aktif dengan melepas model lama terlebih dahulu, memverifikasi `size_vram > 0`, dan melakukan *rollback* otomatis jika gagal.

Contoh request body `POST /api/v1/models/active`:

```json
{
  "model": "mars-translator-gemma4:latest"
}
```

Contoh respons `200 OK`:

```json
{
  "status": "ok",
  "active_model": "mars-translator-gemma4:latest"
}
```

### Batch Translation

```http
POST /api/v1/translate/batch
```

Memproses **1–20 item** dalam satu permintaan dengan lookup cache SQLite tunggal (`get_batch`), deduplikasi intra-batch, validasi QA Pipeline, *fallback* per item, dan pascapemrosesan glossary.

| Field | Tipe | Wajib | Keterangan |
| --- | --- | --- | --- |
| `mode` | string | Tidak | `"translate"` (bawaan), `"explain"`, atau `"subtitle"` |
| `items` | array | Ya | Daftar berisi `1` hingga `20` objek item (total maks. `40.000` karakter) |
| `items[].id` | string | Ya | Identifier unik dalam batch (`1..128` karakter) |
| `items[].text` | string | Ya | Teks sumber yang akan diproses (`1..4.000` karakter) |
| `model` | string | Tidak | Harus sama dengan model aktif saat ini (`404 MODEL_NOT_ACTIVE` jika berbeda) |
| `options` | object | Tidak | Parameter Ollama opsional: `num_ctx`, `num_predict`, `temperature`, `top_p`, `keep_alive` |

Contoh request body:

```json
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
```

Contoh respons `200 OK`:

```json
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
```

Contoh panggilan lengkap via PowerShell:

```powershell
$token = (Get-Content .\server\.env | Where-Object { $_ -match '^MARS_API_TOKEN=' }) -replace '^MARS_API_TOKEN=', ''

$body = @{
  mode = "translate"
  items = @(
    @{ id = "item-1"; text = "Run npm install before starting the FastAPI server." },
    @{ id = "item-2"; text = "The API is available at http://127.0.0.1:8000." }
  )
  options = @{ temperature = 0.1; top_p = 0.9 }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/translate/batch" `
  -Headers @{ "X-Mars-Token" = $token } `
  -ContentType "application/json" `
  -Body $body
```

### Manajemen Cache

```http
GET /api/v1/cache/stats
DELETE /api/v1/cache/clear
```

Gunakan `GET /api/v1/cache/stats` untuk memantau jumlah baris tersimpan (`total_entries`), ukuran file SQLite (`db_size_bytes`), dan `schema_version` (`2`), atau `DELETE /api/v1/cache/clear` untuk mengosongkan seluruh cache terjemahan pada backend.

## Validasi & Batas Input

Seluruh payload request divalidasi oleh skema Pydantic sebelum diteruskan ke Ollama:

| Parameter | Batasan |
| --- | --- |
| **Jumlah Item per Batch** | Minimal **1**, maksimal **20** item |
| **Total Karakter per Request** | Maksimal **40.000** karakter gabungan seluruh item |
| **Panjang `items[].id`** | **1–128** karakter dan tidak boleh duplikat dalam satu request |
| **Panjang `items[].text`** | **1–4.000** karakter per item |
| **Panjang Nama `model`** | Maksimal **200** karakter dan mengikuti pola nama model Ollama |
| **Nilai `mode` yang Sah** | `translate`, `explain`, atau `subtitle` |
| **`options.num_ctx`** | Integer **128–65.536** (opsional) |
| **`options.num_predict`** | Integer **1–2.048** (opsional) |
| **`options.temperature`** | Float **0.0–2.0** (opsional) |
| **`options.top_p`** | Float **0.0–1.0** (opsional) |
| **`options.keep_alive`** | `"0"` atau durasi seperti `"30m"`, `"1h"`, `"10s"`, `"500ms"` (maks. 32 karakter) |

## Channel WebSocket

Empat endpoint WebSocket terautentikasi tersedia di bawah prefix `/api/v1/ws/`:

| Channel | Action Klien | Event Respons Utama |
| --- | --- | --- |
| `WS /api/v1/ws/health` | `ping` | `pong` (status kesehatan, Ollama, model aktif, `translation_profile`) |
| `WS /api/v1/ws/models` | `list`, `set_active` | `models_list`, `active_model_changed` |
| `WS /api/v1/ws/translate` | `translate` (opsional `request_id`, `micro_batch_size`), `cancel` | `translated_item`, `batch_done`, `cancelled` |
| `WS /api/v1/ws/cache` | `get_stats`, `clear` | `cache_stats`, `cache_cleared` |

Koneksi harus berasal dari `Origin` yang diizinkan (jika tidak, server mengirim `ORIGIN_FORBIDDEN` dan menutup koneksi dengan kode `4403`) serta mengirim pesan autentikasi berikut paling lambat **5 detik** setelah terhubung (jika gagal atau melewati batas waktu, server mengirim `AUTH_REQUIRED` / `AUTH_INVALID` dan menutup koneksi dengan kode `4401`):

```json
{
  "action": "auth",
  "token": "<MARS_API_TOKEN>"
}
```

Setelah terautentikasi, server membalas `{"event": "authenticated", "channel": "<nama-channel>"}`.

## Kode Error HTTP

| HTTP Status | Error `code` | Penyebab Umum |
| --- | --- | --- |
| `401` | `AUTH_INVALID` | Header `X-Mars-Token` tidak disertakan atau tidak cocok |
| `403` | `ORIGIN_FORBIDDEN` | Header `Origin` tidak masuk daftar yang diizinkan |
| `404` | `MODEL_NOT_ACTIVE` / `MODEL_NOT_FOUND` | Model yang diminta belum diaktifkan atau belum terpasang di Ollama |
| `422` | `VALIDATION_ERROR` | Payload melanggar batas Pydantic (ID duplikat, >20 item, >4.000 karakter, atau `mode` tidak valid) |
| `502` | `GPU_REQUIRED` / `OLLAMA_MODEL_ERROR` / `OLLAMA_UNAVAILABLE` | Gagal verifikasi GPU, error internal Ollama, atau daemon Ollama tidak dapat dijangkau |
| `503` | `status: "degraded"` | Ollama atau model GPU belum siap saat `GET /api/v1/health/` dipanggil |
| `504` | `OLLAMA_TIMEOUT` | Waktu respons Ollama melewati batas `REQUEST_TIMEOUT` |

## Konfigurasi Lingkungan

Daftar lengkap variabel konfigurasi bawaan yang dapat disesuaikan melalui `server/.env`:

```env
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
```

> [!TIP]
> Perubahan pada konfigurasi model, prompt, glossary, atau parameter inferensi otomatis menghasilkan `translation_profile` baru sehingga hasil cache dari konfigurasi lama tidak ikut terbaca.
