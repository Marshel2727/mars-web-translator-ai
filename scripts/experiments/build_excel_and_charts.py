#!/usr/bin/env python3
"""Build all Bab 3 Excel sheets, Markdown/CSV defect reports, and publication charts.

Pipeline (executed with system Python containing openpyxl & Pillow):
  1. Refresh `Artikel/eval_results/live_browser_db_audit.json` via `scripts/export_live_db_audit.py`
     (skip with `--skip-db`).
  2. Regenerate `Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx`,
     `Artikel/eval_results/qa_defect_comparison.md`, and `.csv` via `scripts/compare_qa_defects.py`
     (checks Excel lock file `Artikel/~$Data_Evaluasi_Bab3_MarsTranslator.xlsx` first).
  3. Render 300-DPI SVG & PNG figures (`gambar5`, `gambar6`) via `scripts/generate_charts.py`
     (skip with `--skip-charts`).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any, Sequence

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run_experiment_cli  # noqa: E402

EXPERIMENT_SPEC: dict[str, Any] = {
    "code": "Build-Excel-Charts",
    "title": "Regenerasi Workbook Excel Bab 3, Laporan Cacat QA, dan Grafik Publikasi",
    "description": (
        "Menjalankan export_live_db_audit.py, compare_qa_defects.py, dan generate_charts.py "
        "secara berurutan menggunakan Python sistem (openpyxl + Pillow)."
    ),
    "runner": "system",
    "dataset": "Artikel/eval_results/*.json",
    "outputs": [
        "Artikel/eval_results/live_browser_db_audit.json",
        "Artikel/eval_results/qa_defect_comparison.md",
        "Artikel/eval_results/qa_defect_comparison.csv",
        "Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx",
        "Artikel/assets/gambar5_evaluasi_s2_s3.png",
        "Artikel/assets/gambar6_streaming_cache_subtitel.png",
    ],
    "env": {"NO_PROXY": "127.0.0.1,localhost"},
    "steps": [
        {
            "name": "Tahap 1: Audit DB & Log Live (export_live_db_audit.py)",
            "runner": "system",
            "script": "scripts/export_live_db_audit.py",
            "args": [],
            "outputs": ["Artikel/eval_results/live_browser_db_audit.json"],
        },
        {
            "name": "Tahap 2: Bangun Excel Bab 3 + Markdown/CSV (compare_qa_defects.py)",
            "runner": "system",
            "script": "scripts/compare_qa_defects.py",
            "args": [
                "--input",
                "QA-Off=Artikel/eval_results/s1_off_t0.json",
                "--input",
                "QA-On=Artikel/eval_results/s1_mask_t0.json",
                "--markdown",
                "Artikel/eval_results/qa_defect_comparison.md",
                "--csv",
                "Artikel/eval_results/qa_defect_comparison.csv",
                "--xlsx",
                "Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx",
            ],
            "outputs": [
                "Artikel/eval_results/qa_defect_comparison.md",
                "Artikel/eval_results/qa_defect_comparison.csv",
                "Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx",
            ],
            "lock_check": "Artikel/~$Data_Evaluasi_Bab3_MarsTranslator.xlsx",
        },
        {
            "name": "Tahap 3: Render Grafik Publikasi 300 DPI (generate_charts.py)",
            "runner": "system",
            "script": "scripts/generate_charts.py",
            "args": [],
            "outputs": [
                "Artikel/assets/figcraft/gambar5_evaluasi_s2_s3.svg",
                "Artikel/assets/gambar5_evaluasi_s2_s3.png",
                "Artikel/assets/figcraft/gambar6_streaming_cache_subtitel.svg",
                "Artikel/assets/gambar6_streaming_cache_subtitel.png",
            ],
        },
    ],
    "excel_target": "Seluruh 10 sheet + Artikel/assets/gambar5 & gambar6",
}


def main(argv: Sequence[str] | None = None) -> int:
    flags_parser = argparse.ArgumentParser(add_help=False)
    flags_parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Skip step 1 (export_live_db_audit.py).",
    )
    flags_parser.add_argument(
        "--skip-charts",
        action="store_true",
        help="Skip step 3 (generate_charts.py).",
    )
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    parsed, _ = flags_parser.parse_known_args(raw_argv)

    filtered_steps = []
    for step in EXPERIMENT_SPEC["steps"]:
        script_path = step["script"]
        if parsed.skip_db and script_path.endswith("export_live_db_audit.py"):
            continue
        if parsed.skip_charts and script_path.endswith("generate_charts.py"):
            continue
        filtered_steps.append(step)

    effective_spec = {**EXPERIMENT_SPEC, "steps": filtered_steps}
    return run_experiment_cli(effective_spec, raw_argv, extra_parser=flags_parser)


if __name__ == "__main__":
    raise SystemExit(main())
