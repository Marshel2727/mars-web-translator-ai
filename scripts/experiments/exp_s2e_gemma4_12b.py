#!/usr/bin/env python3
"""Experiment S2-E: Model comparison using gemma4:12b-it-qat (12B QAT, partial GPU offload).

Scientific protocol:
  - Dataset  : dataset/eval/eval.jsonl (N=500)
  - Model    : gemma4:12b-it-qat (70% GPU / 30% CPU RAM on RTX 4060 8 GB)
  - Mode     : --qa-mode mask
  - Decoding : --temperature 0.0 --top-p 1.0
  - Stability: --warmup-batches 1 --repeats 3 --shuffle-seed 42 --batch-size 10
  - Timeout  : REQUEST_TIMEOUT=300 (extended for partial CPU offload latency)
  - Output   : Artikel/eval_results/s2_12b.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "S2-E",
    "title": "Skenario 2-E: Pembandingan Model gemma4:12b-it-qat (12B QAT, Partial Offload)",
    "description": (
        "Evaluasi kualitas & latensi model gemma4:12b-it-qat dengan pipeline QA-Mask dan "
        "REQUEST_TIMEOUT=300 (T=0.0, top_p=1.0, warmup=1, n=3, shuffle_seed=42)."
    ),
    "runner": "venv",
    "script": "scripts/run_eval.py",
    "args": [
        "--live",
        "--dataset",
        "dataset/eval/eval.jsonl",
        "--model",
        "gemma4:12b-it-qat",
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
        "Artikel/eval_results/s2_12b.json",
    ],
    "dataset": "dataset/eval/eval.jsonl",
    "outputs": ["Artikel/eval_results/s2_12b.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost", "REQUEST_TIMEOUT": "300"},
    "excel_target": "Tabel3_Mutu_dan_Model, Tabel6_Model_Batch_Cache",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
