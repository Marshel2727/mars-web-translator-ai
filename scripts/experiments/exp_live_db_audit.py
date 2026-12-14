#!/usr/bin/env python3
"""Experiment Live DB & Log Audit (Blok D + Analisis_Database_Live).

Scientific protocol:
  - Sources: server/data/translation_cache.db (read-only) & .runtime/server.log
  - Scope  : Multi-session chronological audit (>=600s idle gap), preserving Session 1
             server_log_inference (673/701 HTTP 200) if rotated out of latest log.
  - Output : Artikel/eval_results/live_browser_db_audit.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "Live-DB-Audit",
    "title": "Audit Empiris Database SQLite Live & Log Ollama",
    "description": (
        "Mengekspor statistik lintas sesi dari server/data/translation_cache.db dan "
        ".runtime/server.log ke Artikel/eval_results/live_browser_db_audit.json."
    ),
    "runner": "venv",
    "script": "scripts/export_live_db_audit.py",
    "args": [
        "--db",
        "server/data/translation_cache.db",
        "--log",
        ".runtime/server.log",
        "--output",
        "Artikel/eval_results/live_browser_db_audit.json",
    ],
    "dataset": "server/data/translation_cache.db",
    "outputs": ["Artikel/eval_results/live_browser_db_audit.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Uji_Langsung_E2E_Web Blok D, Analisis_Database_Live",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
