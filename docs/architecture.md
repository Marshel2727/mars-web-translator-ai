# Architecture

Mars Web Translator AI is a local-first browser translation system. It uses a Chromium Manifest V3 extension to scan page text and video subtitles, a FastAPI backend to coordinate caching, QA, and glossary rules, and Ollama to run a local custom translator model on GPU.

## Goals

- Translate technical documentation pages and video subtitles from English to Indonesian.
- Prioritize text visible in the user's viewport and translate remaining page content in the background.
- Preserve technical terms, code, commands, URLs, placeholders (`{{CODE_0}}`, `{variable}`), and API identifiers.
- Keep all inference, UI assets, and caching 100% local without cloud translation APIs.
- Minimize redundant LLM calls through client/server deduplication and profile-bound caching.

## High-Level Flow

```text
Web Page / Video Player
  |
  | DOM text nodes / intercepted VTT & YouTube subtitles
  v
Extension Content Scripts + Service Worker (attaches X-Mars-Token)
  |
  | Deduplicated batch request (mode: translate | explain | subtitle)
  v
FastAPI Backend
  |
  +--> SQLite Cache V2 (single-query get_batch by translation_profile)
  |      |
  |      +--> Hit: return cached translations immediately
  |      +--> Miss: intra-batch dedup -> Prompt Builder -> Ollama Client
  |                                                        |
  |                                                        v
  |                                         Gemma 4 (GPU, num_ctx=4096)
  |                                                        |
  |                                                        v
  |                                         Sanitizer + QA Pipeline + Glossary
  v
DOM Text / Subtitle Replacement
```

## Main Components

### Browser Extension (`extension/` — WXT + React 19 + TypeScript + Tailwind CSS v4)

- **`entrypoints/background.ts` & `lib/background/`**: Exclusive holder of `MARS_API_TOKEN` (from `chrome.storage.local`); proxies allowlisted backend HTTP requests (`backend_http.ts`: `translate`, `health`, `models`, `activateModel`, `cacheStats`, `clearServerCache`), manages WebSocket streaming (`ws_stream_client.ts`), session cache (`session_cache.ts`), native host controls & badges (`native_and_badge.ts`), and context menu actions (`worker_logic.ts`).
- **`lib/content/dom_scanner.ts`**: Traverses DOM text nodes with `TreeWalker`, using a per-scan `WeakMap` cache for parent visibility/viewport checks to prevent layout thrashing, skipping syntax-highlighted/code blocks and code-like tokens while retaining short inline prose fragments.
- **`lib/content/viewport_translator.ts` & `lib/content/viewport/`**: Coordinates priority (viewport) and background queues (`queue_scheduler.ts`) with client-side intra-batch deduplication and streaming/batch execution (`batch_executor.ts`).
- **`lib/content/text_replacer.ts`**: Applies translations while preserving surrounding whitespace, manages persistent `chrome.storage.local` V2 cache bound to `translation_profile`, and restores original text.
- **`lib/content/subtitle_translator.ts`, `lib/content/subtitle/`, & `entrypoints/interceptor.ts`**: Intercepts WebVTT, HTML5 `<track>`, and YouTube timedtext subtitles and translates them using contextual `mode="subtitle"`.
- **`entrypoints/content.ts`, `lib/content/observer_and_spa.ts`, & `lib/content/runtime_controller.ts`**: Manages SPA navigation hooks, `MutationObserver` (filtering out internal `[data-mars-ui="true"]` elements), AI chat exclusions, and per-site `disabledHosts`.
- **`entrypoints/popup/`, `entrypoints/options/`, & `components/{popup,options}/`**: Offline React UI (no external font fetches) displaying live GPU percentage telemetry, model switching, per-site pause toggle, native server ON/OFF controls, and RTX 4060-friendly inference presets (`num_ctx=4096`, `num_predict=512..2048`).

### FastAPI Backend (`server/`)

- **`app/main.py` & `app/core/security.py`**: Enforces `X-Mars-Token`, validates extension/dev origins, verifies GPU residency at startup, and initializes SQLite cache.
- **`app/services/translator_service.py` & `app/services/translation/`**: Orchestrates Indonesian language skipping (`language_detector.py`), single-query batch cache lookup (`get_batch`), intra-batch deduplication, chunking (`batch_chunker.py`, `MAX_BATCH_CHARS=4000`), inline code guarding (`inline_code_guard.py`), numbered-list parsing (`[1]..[N]`), per-item fallback, XML entity unescaping, QA checks (`qa_validator.py`: empty, prompt leak, Chinese chars, technical token/URL preservation, untranslated English), and compiled glossary post-processing.
- **`app/services/cache_service.py`**: Async SQLite WAL cache (`schema_version = 2`) keyed by `(text_hash, mode, translation_profile)`.
- **`app/services/profile_service.py`**: Computes a 64-char SHA-256 `translation_profile` from profile version, `PROMPT_VERSION`, `GlossaryService.digest()`, model name, and generation options.
- **`app/services/model_service.py` & `app/clients/ollama_client.py`**: Lists installed models, switches models safely on 8 GB GPUs (unloads old model first, verifies GPU on new model, rolls back on failure), reports `gpu_percent`/`vram_bytes`, and logs token/s telemetry.

### Ollama Model (`Modelfile`)

- **Official custom model**: `mars-translator-gemma4:latest`
- **Base model**: `gemma4:e4b-it-qat`
- **Default parameters**: `num_ctx=4096`, `repeat_penalty=1`, `temperature=0.1`, `top_k=20`, `top_p=0.9`
- **System prompt**: Structured production prompt enforcing data-vs-instruction boundaries (anti-prompt-injection), strict code/URL/placeholder preservation, Indonesian technical localization, edge-case identity passthrough, and compatibility across `translate`, `subtitle`, and `explain`.

## Local-First Design

- Page and subtitle text is processed strictly on `127.0.0.1`.
- UI styles and scripts ship locally in the extension bundle.
- Model execution is GPU-enforced (`size_vram > 0`) with `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` configured by `scripts/start_all.ps1`.
