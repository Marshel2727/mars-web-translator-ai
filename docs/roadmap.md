# Roadmap

This roadmap tracks the current state of Mars Web Translator AI and outlines remaining work before the project is considered release-ready.

## Completed

- Chrome/Brave/Edge extension using Manifest V3 (`v1.2`, WXT + React 19 + TypeScript + Tailwind CSS v4) with 100% offline UI (no external font dependencies), icons, and `.zip` packaging (`npm run zip`).
- Popup UI with translate, restore, subtitle detection/restore, live GPU % telemetry, model switcher, and 1-click per-site pause toggle.
- Options page with RTX 4060-friendly presets, `numPredict` (`128..2048`), `numCtx` (`512..32768`), `disabledHosts`, token management, and cache clearing.
- FastAPI backend server with `X-Mars-Token` authentication, Origin validation, structured error handling, and WebSocket endpoints.
- Ollama integration with custom `mars-translator-gemma4:latest` (`gemma4:e4b-it-qat`, `num_ctx=4096`) and Flash Attention / `q8_0` KV cache support.
- Safe 8 GB VRAM model switching (unload previous model before loading new model with automatic rollback).
- Batch translation (`translate`, `explain`, and contextual `subtitle` modes) with intra-batch deduplication and per-item fallback.
- Output sanitization, XML entity unescaping, QA pipeline (prompt leak, Chinese chars, English detection, technical token/URL preservation), and 215-rule compiled regex glossary (`GlossaryService` v3.0).
- Dual-layer caching: browser V2 cache (plus session cache) and backend SQLite WAL V2 cache with single-query `get_batch()` bound to `translation_profile`.
- Viewport-first DOM scanner with `WeakMap` parent caching, WebSocket streaming with HTTP fallback, SPA navigation handling, and filtered `MutationObserver`.
- Backend unit tests (`pytest` across 10 test suites) and extension unit tests (`vitest` + `tsc --noEmit`).
- Evaluation corpus (`dataset/eval/eval.jsonl` with 500 items, `glossary_stress.jsonl` with 215 items, `glossary_negative_guards.jsonl` with 200 items) and offline/live eval runner (`scripts/run_eval.py`).

## In Progress

- Running full live benchmark evaluations (`scripts/run_eval.py --live`) comparing `mars-translator-gemma4:latest` against prior models and logging p50/p95 latencies.
- Real-browser end-to-end verification across diverse technical documentation websites and video platforms.

## Planned Improvements

### Evaluation & Model Tuning
- Automate side-by-side comparison reports across model versions, prompt revisions, and glossary updates.

### Extension UX & Packaging
- Add inline block-level HTML tag placeholder wrapping (`<code>`, `<strong>`, `<a>`) for long multi-segment sentences.
- Add screenshots and demo GIF/video to docs (light/dark architecture diagrams are already included in `docs-web/public/images/`).
- Add `LICENSE` file and optional Docker support for the FastAPI backend.

## Known Limitations

- Translation speed and context window depend on local GPU VRAM (tuned for 8 GB GPUs with `num_ctx=4096`).
- Very small or ambiguous isolated UI labels (<4 chars) are intentionally skipped to avoid breaking layout icons/badges.
- Ollama must be running locally with a GPU (`size_vram > 0`) for translation to work.

## Portfolio Readiness Checklist

- [x] README completed.
- [x] `.gitignore` completed.
- [x] `.env.example` added.
- [x] Start scripts completed.
- [x] API docs completed.
- [x] Architecture docs completed.
- [x] Roadmap updated.
- [x] Backend error handling and GPU verification improved.
- [x] Automated backend & extension test suites passing.
- [ ] Live Gemma 4 golden eval benchmark recorded.
- [ ] Screenshots & demo video/GIF added.
- [ ] License added.
