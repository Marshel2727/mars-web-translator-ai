#!/usr/bin/env python3
"""Experiment S1-A: Baseline LLM without sanitization, QA, or glossary (QA-Off).

Scientific protocol:
  - Dataset  : dataset/eval/eval.jsonl (N=500 pairs, 680 technical tokens)
  - Model    : mars-translator-gemma4:latest (default Modelfile model)
  - Mode     : --qa-mode off (no XML unescape, no masking, no QA gate, no glossary)
  - Decoding : --temperature 0.0 --top-p 1.0 (greedy deterministic decoding)
  - Stability: --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10 (cold cache)
  - Output   : Artikel/eval_results/s1_off_t0.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "S1-A",
    "title": "Skenario 1-A: Baseline LLM Tanpa Sanitasi/QA/Glosarium (QA-Off)",
    "description": (
        "Evaluasi live korpus N=500 tanpa lapisan sanitasi, gerbang QA, maupun glosarium "
        "pada protokol decoding terkunci (T=0.0, top_p=1.0, warmup=1, n=3, shuffle_seed=42)."
    ),
    "runner": "venv",
    "script": "scripts/run_eval.py",
    "args": [
        "--live",
        "--dataset",
        "dataset/eval/eval.jsonl",
        "--qa-mode",
        "off",
        "--temperature",
        "0.0",
        "--top-p",
        "1.0",
        "--warmup-batches",
        "1",
        "--repeats",
        "3",
        "--shuffle-seed",
        "42",
        "--batch-size",
        "10",
        "--output",
        "Artikel/eval_results/s1_off_t0.json",
    ],
    "dataset": "dataset/eval/eval.jsonl",
    "outputs": ["Artikel/eval_results/s1_off_t0.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Tabel3_Mutu_dan_Model, Audit_Kerusakan_QA, Tabel7_Kualitatif",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
