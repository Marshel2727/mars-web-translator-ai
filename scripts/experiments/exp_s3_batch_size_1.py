#!/usr/bin/env python3
"""Experiment S3 BS-1: Batch size ablation with batch_size=1 (500 Ollama calls/run).

Scientific protocol:
  - Dataset  : dataset/eval/eval.jsonl (N=500)
  - Model    : mars-translator-gemma4:latest
  - Mode     : --qa-mode mask --batch-size 1
  - Decoding : --temperature 0.0 --top-p 1.0
  - Stability: --warmup-batches 1 --repeats 3 --shuffle-seed 42
  - Output   : Artikel/eval_results/s3_bs1.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "S3-BS1",
    "title": "Skenario 3: Ablasi Ukuran Batch BS-1 (Per Item, 500 Batch)",
    "description": "Evaluasi throughput, latensi, dan fallback rate pada batch_size=1 (T=0.0, top_p=1.0, warmup=1, n=3, shuffle_seed=42).",
    "runner": "venv",
    "script": "scripts/run_eval.py",
    "args": [
        "--live",
        "--dataset",
        "dataset/eval/eval.jsonl",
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
        "1",
        "--output",
        "Artikel/eval_results/s3_bs1.json",
    ],
    "dataset": "dataset/eval/eval.jsonl",
    "outputs": ["Artikel/eval_results/s3_bs1.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "excel_target": "Tabel6_Model_Batch_Cache Blok B, Grafik_Evaluasi_Bab3",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
