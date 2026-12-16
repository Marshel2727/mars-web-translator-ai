#!/usr/bin/env python3
"""Experiment S4-Warm: SQLite WAL V2 warm-cache efficiency benchmark (2 steps).

Scientific protocol:
  - Step 1 (Warm-Fill): populate production SQLite cache via --use-cache (repeats=1, warmup=0)
  - Step 2 (Measure)  : measure 100% cache-hit latency & speedup (warmup=1, repeats=3, shuffle_seed=42, BS=10)
  - Decoding          : --temperature 0.0 --top-p 1.0
  - Output            : Artikel/eval_results/s4_warm_bs10.json
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "S4-Warm",
    "title": "Skenario 4: Efisiensi Warm Cache SQLite WAL V2 (2 Tahap)",
    "description": (
        "Tahap 1 mengisi cache SQLite produksi dengan --use-cache; Tahap 2 mengukur "
        "latensi & speedup cache hit 100% (T=0.0, top_p=1.0, warmup=1, n=3, shuffle_seed=42, BS=10)."
    ),
    "runner": "venv",
    "dataset": "dataset/eval/eval.jsonl",
    "outputs": ["Artikel/eval_results/s4_warm_bs10.json"],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "steps": [
        {
            "name": "Tahap 1: Warm-fill cache SQLite (--use-cache, 1 pass)",
            "runner": "venv",
            "script": "scripts/run_eval.py",
            "args": [
                "--live",
                "--dataset",
                "dataset/eval/eval.jsonl",
                "--qa-mode",
                "mask",
                "--use-cache",
                "--temperature",
                "0.0",
                "--top-p",
                "1.0",
                "--warmup-batches",
                "0",
                "--repeats",
                "1",
                "--batch-size",
                "10",
            ],
            "outputs": [],
        },
        {
            "name": "Tahap 2: Pengukuran Warm Cache terukur (warmup=1, n=3, shuffle_seed=42)",
            "runner": "venv",
            "script": "scripts/run_eval.py",
            "args": [
                "--live",
                "--dataset",
                "dataset/eval/eval.jsonl",
                "--qa-mode",
                "mask",
                "--use-cache",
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
                "Artikel/eval_results/s4_warm_bs10.json",
            ],
            "outputs": ["Artikel/eval_results/s4_warm_bs10.json"],
        },
    ],
    "excel_target": "Tabel6_Model_Batch_Cache Blok C, Grafik_Evaluasi_Bab3",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
