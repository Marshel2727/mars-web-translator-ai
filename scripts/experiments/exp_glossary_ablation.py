#!/usr/bin/env python3
"""Experiment Glossary Ablation: Live G-Off vs G-On on glossary_stress.jsonl (2 steps).

Scientific protocol:
  - Dataset  : dataset/eval/glossary_stress.jsonl (215 items, 1 per v3.0 glossary rule)
  - Model    : mars-translator-gemma4:latest
  - Step 1   : --qa-mode mask --no-glossary (G-Off) -> Artikel/eval_results/glossary_live_off.json
  - Step 2   : --qa-mode mask (G-On default)        -> Artikel/eval_results/glossary_live_on.json
  - Decoding : --temperature 0.0 --top-p 1.0 --warmup-batches 1 --repeats 1 --batch-size 10
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "Glossary-Ablation",
    "title": "Tabel 5 Blok B: Ablasi Glosarium Live (G-Off vs G-On, 215 Aturan)",
    "description": (
        "Membandingkan penerjemahan live pada dataset/eval/glossary_stress.jsonl dengan "
        "glosarium dimatikan (--no-glossary) dan diaktifkan penuh (T=0.0, top_p=1.0, warmup=1, n=1)."
    ),
    "runner": "venv",
    "dataset": "dataset/eval/glossary_stress.jsonl",
    "outputs": [
        "Artikel/eval_results/glossary_live_off.json",
        "Artikel/eval_results/glossary_live_on.json",
    ],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "steps": [
        {
            "name": "Tahap 1: G-Off Live (--no-glossary)",
            "runner": "venv",
            "script": "scripts/run_eval.py",
            "args": [
                "--live",
                "--dataset",
                "dataset/eval/glossary_stress.jsonl",
                "--qa-mode",
                "mask",
                "--no-glossary",
                "--temperature",
                "0.0",
                "--top-p",
                "1.0",
                "--warmup-batches",
                "1",
                "--repeats",
                "1",
                "--batch-size",
                "10",
                "--output",
                "Artikel/eval_results/glossary_live_off.json",
            ],
            "outputs": ["Artikel/eval_results/glossary_live_off.json"],
        },
        {
            "name": "Tahap 2: G-On Live (215 aturan glosarium aktif)",
            "runner": "venv",
            "script": "scripts/run_eval.py",
            "args": [
                "--live",
                "--dataset",
                "dataset/eval/glossary_stress.jsonl",
                "--qa-mode",
                "mask",
                "--temperature",
                "0.0",
                "--top-p",
                "1.0",
                "--warmup-batches",
                "1",
                "--repeats",
                "1",
                "--batch-size",
                "10",
                "--output",
                "Artikel/eval_results/glossary_live_on.json",
            ],
            "outputs": ["Artikel/eval_results/glossary_live_on.json"],
        },
    ],
    "excel_target": "Tabel5_Ablasi_Glosarium Blok B",
}


def main(argv: Sequence[str] | None = None) -> int:
    return run_experiment_cli(EXPERIMENT_SPEC, argv)


if __name__ == "__main__":
    raise SystemExit(main())
