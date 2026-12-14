#!/usr/bin/env python3
"""Experiment Live API & WebSocket E2E (Blok A): Security, REST batch, and WS streaming.

Scientific protocol:
  - Target : Local FastAPI server (127.0.0.1:8000) + Ollama
  - Tests  : E2E-1..E2E-8 (401 auth, 403 origin, GPU health, REST 20-seg vs WS TTFW, rollback, cache invalidation)
  - Output : Artikel/eval_results/live_api_e2e.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "Live-API-WS",
    "title": "Uji Langsung Blok A: FastAPI, Keamanan Origin/Token & WebSocket Streaming",
    "description": (
        "Menjalankan 8 skenario black-box (E2E-1..E2E-8) langsung pada peladen FastAPI "
        "lokal dan mengukur TTFW WebSocket vs total REST batch 20 segmen."
    ),
    "runner": "venv",
    "script": "scripts/run_live_e2e_suite.py",
    "args": [
        "--api-e2e",
        "--api-output",
        "Artikel/eval_results/live_api_e2e.json",
    ],
    "dataset": None,
    "outputs": ["Artikel/eval_results/live_api_e2e.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Uji_Langsung_E2E_Web Blok A, Grafik_Evaluasi_Bab3 Chart 6",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
