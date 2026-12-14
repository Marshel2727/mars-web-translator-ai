#!/usr/bin/env python3
"""Experiment Live WebVTT Subtitle E2E (Blok B): Cold vs Warm translation & RTF.

Scientific protocol:
  - Input  : dataset/eval/sample_tech_lecture.vtt (45 cues, 180s lecture)
  - Mode   : mode="subtitle" on local FastAPI + Ollama
  - Output : Artikel/eval_results/live_subtitle_e2e.json & Artikel/eval_results/sample_tech_lecture_id.vtt
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "Live-Subtitle-VTT",
    "title": "Uji Langsung Blok B: Penerjemahan Subtitel WebVTT Nyata (Cold vs Warm)",
    "description": (
        "Menguji integritas timestamp (100%), Real-Time Factor (RTF < 1.0), TTPR token teknis, "
        "dan validasi parser WebVTT pada 45 cue kuliah teknis."
    ),
    "runner": "venv",
    "script": "scripts/run_live_e2e_suite.py",
    "args": [
        "--subtitle-e2e",
        "--subtitle-output",
        "Artikel/eval_results/live_subtitle_e2e.json",
        "--vtt",
        "dataset/eval/sample_tech_lecture.vtt",
        "--vtt-out",
        "Artikel/eval_results/sample_tech_lecture_id.vtt",
    ],
    "dataset": "dataset/eval/sample_tech_lecture.vtt",
    "outputs": [
        "Artikel/eval_results/live_subtitle_e2e.json",
        "Artikel/eval_results/sample_tech_lecture_id.vtt",
    ],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Uji_Langsung_E2E_Web Blok B, Grafik_Evaluasi_Bab3 Chart 5",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
