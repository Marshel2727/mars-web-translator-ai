#!/usr/bin/env python3
"""Live end-to-end (black-box) test suite for Mars Web Translator AI.

Covers two empirical validation blocks against a running local FastAPI server
(`127.0.0.1:8000`) + Ollama GPU backend:
  - Blok A (`--api-e2e`): Auth/CORS rejection (401/403), health/GPU check (200),
    REST batch latency vs WebSocket `/api/v1/ws/translate` Time-to-First-Wave (TTFW),
    invalid model switch rejection/rollback, and HTTP cache hit + SHA-256 profile invalidation.
  - Blok B (`--subtitle-e2e`): Real WebVTT subtitle file translation (`mode="subtitle"`),
    timestamp integrity audit, Real-Time Factor (RTF), TTPR, and Cold vs Warm cache speed.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from e2e_core import (  # noqa: E402
    DEFAULT_API_OUT,
    DEFAULT_BASE_URL,
    DEFAULT_EVAL_DATASET,
    DEFAULT_EXTENSION_ORIGIN,
    DEFAULT_SUB_OUT,
    DEFAULT_VTT_OUT,
    DEFAULT_VTT_PATH,
    _http_to_ws_url,
    _print_api_summary,
    _print_sub_summary,
    compute_subtitle_metrics,
    load_api_token,
    parse_webvtt,
    render_webvtt,
    run_api_e2e,
    run_subtitle_e2e,
    timestamp_to_seconds,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run live black-box E2E tests against Mars Web Translator FastAPI & Ollama."
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="FastAPI server base URL.")
    parser.add_argument("--token", default=None, help="Optional X-Mars-Token override.")
    parser.add_argument("--api-e2e", action="store_true", help="Run Blok A (API/Security/WebSocket E2E).")
    parser.add_argument("--subtitle-e2e", action="store_true", help="Run Blok B (WebVTT subtitle E2E).")
    parser.add_argument("--api-output", default=str(DEFAULT_API_OUT), help="JSON output path for Blok A.")
    parser.add_argument("--subtitle-output", default=str(DEFAULT_SUB_OUT), help="JSON output path for Blok B.")
    parser.add_argument("--vtt", default=str(DEFAULT_VTT_PATH), help="Input WebVTT file path.")
    parser.add_argument("--vtt-out", default=str(DEFAULT_VTT_OUT), help="Output translated WebVTT path.")
    parser.add_argument("--chunk-size", type=int, default=15, help="Cues per subtitle batch request (1-20).")
    return parser


async def _async_main(args: argparse.Namespace) -> int:
    run_a = args.api_e2e or (not args.api_e2e and not args.subtitle_e2e)
    run_b = args.subtitle_e2e or (not args.api_e2e and not args.subtitle_e2e)
    token = load_api_token(args.token)

    if run_a:
        api_rpt = await run_api_e2e(args.base_url, token, Path(args.api_output))
        _print_api_summary(api_rpt)
        print(f"Saved Blok A JSON -> {args.api_output}")

    if run_b:
        sub_rpt = await run_subtitle_e2e(
            args.base_url,
            token,
            Path(args.vtt),
            Path(args.vtt_out),
            Path(args.subtitle_output),
            chunk_size=args.chunk_size,
        )
        _print_sub_summary(sub_rpt)
        print(f"Saved Blok B JSON -> {args.subtitle_output}")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return asyncio.run(_async_main(args))


__all__ = [
    "DEFAULT_API_OUT",
    "DEFAULT_BASE_URL",
    "DEFAULT_EVAL_DATASET",
    "DEFAULT_EXTENSION_ORIGIN",
    "DEFAULT_SUB_OUT",
    "DEFAULT_VTT_OUT",
    "DEFAULT_VTT_PATH",
    "REPO_ROOT",
    "_async_main",
    "_http_to_ws_url",
    "_print_api_summary",
    "_print_sub_summary",
    "build_arg_parser",
    "compute_subtitle_metrics",
    "load_api_token",
    "main",
    "parse_webvtt",
    "render_webvtt",
    "run_api_e2e",
    "run_subtitle_e2e",
    "timestamp_to_seconds",
]


if __name__ == "__main__":
    raise SystemExit(main())
