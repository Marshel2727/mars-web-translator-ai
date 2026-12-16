#!/usr/bin/env python3
"""Experiment S2-C: Model comparison using qwen3.5:4b (4B).

Scientific protocol:
  - Dataset  : dataset/eval/eval.jsonl (N=500)
  - Model    : qwen3.5:4b (Ollama base model, prompts.py, think=False)
  - Mode     : --qa-mode mask
  - Decoding : --temperature 0.0 --top-p 1.0
  - Stability: --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10
  - Output   : Artikel/eval_results/s2_qwen35_4b.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "S2-C",
    "title": "Skenario 2-C: Pembandingan Model qwen3.5:4b (4B)",
    "description": "Evaluasi kualitas & latensi model qwen3.5:4b dengan pipeline QA-Mask (T=0.0, top_p=1.0, warmup=1, n=3, shuffle_seed=42).",
    "runner": "venv",
    "script": "scripts/run_eval.py",
    "args": [
        "--live",
        "--dataset",
        "dataset/eval/eval.jsonl",
        "--model",
        "qwen3.5:4b",
        "--qa-mode",
        "mask",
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
        "Artikel/eval_results/s2_qwen35_4b.json",
    ],
    "dataset": "dataset/eval/eval.jsonl",
    "outputs": ["Artikel/eval_results/s2_qwen35_4b.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Tabel3_Mutu_dan_Model, Tabel6_Model_Batch_Cache",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
