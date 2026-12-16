# API Documentation

This document describes the FastAPI backend used by Mars Web Translator AI. The backend acts as a local translation API between the browser extension and the local Ollama runtime.

## Base URL & Authentication

Development server:

```text
http://127.0.0.1:8000
```

Default API prefix:

```text
/api/v1
```

Every REST endpoint requires the shared token header configured in `server/.env` (`MARS_API_TOKEN`, minimum 32 characters):

```http
X-Mars-Token: <MARS_API_TOKEN>
```

Browser requests also undergo Origin validation (`chrome-extension://...` or `MARS_ALLOWED_ORIGINS`).

---

## REST Endpoints

### Health Check

```http
GET /api/v1/health/
```

Returns HTTP `200` only when Ollama is reachable, the active model is installed, and Ollama reports VRAM usage (`size_vram > 0`). Otherwise returns HTTP `503` with `"status": "degraded"`.

Example `200 OK` response:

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

---

### List Installed Models

```http
GET /api/v1/models/
```

Lists installed Ollama models and the persisted active model from `server/app/data/active_model.json`.

Example response:

```json
{
  "active_model": "mars-translator-gemma4:latest",
  "models": [
    "gemma4:e4b-it-qat",
    "mars-translator-gemma4:latest"
  ]
}
```

---

### Set Active Model

```http
POST /api/v1/models/active
```

Switches the active Ollama model safely for constrained-VRAM GPUs: unloads the previous model first, loads the requested model, verifies GPU usage (`size_vram > 0`), rolls back to the previous model on GPU verification failure, and persists the new active model.

Request body:

```json
{
  "model": "mars-translator-gemma4:latest"
}
```

Example response:

```json
{
  "status": "ok",
  "active_model": "mars-translator-gemma4:latest"
}
```

---

### Batch Translate

```http
POST /api/v1/translate/batch
```

Translates or explains up to `20` items in a single request, with single-query SQLite caching (`translation_profile`-aware), intra-batch deduplication, QA validation, per-item fallback, and compiled glossary post-processing.

#### Request Body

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

#### Request Fields

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `mode` | string | No | `"translate"` (default), `"explain"`, or `"subtitle"`. |
| `items` | array | Yes | `1` to `20` items (`40,000` max total characters). |
| `items[].id` | string | Yes | Unique item ID (`1..128` chars). |
| `items[].text` | string | Yes | Source text (`1..4000` chars). |
| `model` | string | No | Optional model name; if provided, must match the active model (`404 MODEL_NOT_ACTIVE` otherwise). |
| `options` | object | No | Optional Ollama parameters: `num_ctx` (`128..65536`), `num_predict` (`1..2048`), `temperature` (`0.0..2.0`), `top_p` (`0.0..1.0`), `keep_alive` (`"0"` or `<number>(ms\|s\|m\|h)`, max 32 chars). |

#### Response Body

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

---

### Cache Stats & Clear

```http
GET /api/v1/cache/stats
DELETE /api/v1/cache/clear
```

Inspects total cached rows, SQLite file size, and schema version (`2`), or clears all backend cache entries.

---

## WebSocket Endpoints

Authenticated WebSocket channels are exposed under `/api/v1/ws/`:

| Channel | Client Actions | Primary Events |
| --- | --- | --- |
| `WS /api/v1/ws/health` | `ping` | `pong` |
| `WS /api/v1/ws/models` | `list`, `set_active` | `models_list`, `active_model_changed` |
| `WS /api/v1/ws/translate` | `translate` (optional `request_id`, `micro_batch_size`), `cancel` | `translated_item`, `batch_done`, `cancelled` |
| `WS /api/v1/ws/cache` | `get_stats`, `clear` | `cache_stats`, `cache_cleared` |

Clients must originate from an allowed origin (otherwise closed with code `4403` and `ORIGIN_FORBIDDEN`) and send `{"action": "auth", "token": "<MARS_API_TOKEN>"}` within 5 seconds of connection (otherwise closed with code `4401` and `AUTH_REQUIRED` / `AUTH_INVALID`). Upon success, the server responds with `{"event": "authenticated", "channel": "<channel>"}`.

---

## Error Responses

| HTTP Status | Error `code` | Cause |
| --- | --- | --- |
| `401` | `AUTH_INVALID` | Missing or invalid `X-Mars-Token` header. |
| `403` | `ORIGIN_FORBIDDEN` | Disallowed `Origin` header. |
| `404` | `MODEL_NOT_ACTIVE` / `MODEL_NOT_FOUND` | Requested model is not active or not installed in Ollama. |
| `422` | `VALIDATION_ERROR` | Payload violates Pydantic limits (duplicate IDs, >20 items, >4000 chars, invalid `mode` or `options`). |
| `502` | `GPU_REQUIRED` / `OLLAMA_MODEL_ERROR` / `OLLAMA_UNAVAILABLE` | Model failed GPU check or Ollama returned an error / is unreachable. |
| `503` | — (`status: "degraded"`) | Returned by `/api/v1/health/` when Ollama or GPU model is not ready. |
| `504` | `OLLAMA_TIMEOUT` | Ollama exceeded `REQUEST_TIMEOUT`. |

---

## Configuration (`server/.env`)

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
