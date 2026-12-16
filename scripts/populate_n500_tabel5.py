#!/usr/bin/env python3
"""Populate ONLY Tabel5_Ablasi_Glosarium (Blok A & Blok B) into Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx.

Populates:
  - Tabel5_Ablasi_Glosarium (via build_tabel5_glossary_sheet), using:
    * Blok A: offline controlled replay of 215 glossary rules via compare_qa_defects.collect_glossary_replay_reports()
    * Blok B: live 215-item ablation from Artikel/eval_results/glossary_live_off.json & glossary_live_on.json

Leaves all other sheets (Checklist_Data_Bab3, Tabel3_Mutu_dan_Model, Tabel6_Model_Batch_Cache,
Tabel7_Kualitatif, Uji_Langsung_E2E_Web, Analisis_Database_Live, Grafik_Evaluasi_Bab3,
Ringkasan_Uji_Unit_3_1, Audit_Kerusakan_QA) untouched, and never modifies
Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import compare_qa_defects as _cqd  # noqa: E402
from excel_report import DESIRED_SHEET_ORDER, WorkbookContext, _rpt_val  # noqa: E402
from excel_report.sheets_eval import build_tabel5_glossary_sheet  # noqa: E402
from excel_report.styles import build_excel_theme  # noqa: E402

DEFAULT_XLSX = REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx"
ARCHIVE_XLSX = REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator.xlsx"
EVAL_DIR = REPO_ROOT / "Artikel" / "eval_results"


def _load_verified_live_glossary_reports(
    eval_dir: Path = EVAL_DIR,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load and verify glossary_live_off.json and glossary_live_on.json (215 items)."""
    specs = (
        ("glossary_live_off.json", False),
        ("glossary_live_on.json", True),
    )
    loaded: list[dict[str, Any]] = []
    for fname, expected_enabled in specs:
        path = eval_dir / fname
        if not path.exists():
            raise FileNotFoundError(f"Missing required glossary report: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("total_items") != 215:
            raise AssertionError(
                f"{path} has total_items={data.get('total_items')!r}, expected 215"
            )
        if data.get("target_term_total") != 215:
            raise AssertionError(
                f"{path} has target_term_total={data.get('target_term_total')!r}, expected 215"
            )
        if data.get("glossary_enabled") is not expected_enabled:
            raise AssertionError(
                f"{path} has glossary_enabled={data.get('glossary_enabled')!r}, expected {expected_enabled!r}"
            )
        if data.get("mode") != "live":
            raise AssertionError(f"{path} has mode={data.get('mode')!r}, expected 'live'")
        if data.get("temperature") != 0.0:
            raise AssertionError(
                f"{path} has temperature={data.get('temperature')!r}, expected 0.0"
            )
        loaded.append(data)
    return loaded[0], loaded[1]


def populate_n500_tabel5(
    xlsx_path: Path = DEFAULT_XLSX,
    eval_dir: Path = EVAL_DIR,
) -> Path:
    """Populate Tabel5_Ablasi_Glosarium (Blok A & Blok B) into ``xlsx_path``."""
    import openpyxl

    if not xlsx_path.exists():
        raise FileNotFoundError(f"Target workbook not found: {xlsx_path}")
    if xlsx_path.resolve() == ARCHIVE_XLSX.resolve():
        raise ValueError(f"Refusing to modify archive workbook: {ARCHIVE_XLSX}")

    live_off, live_on = _load_verified_live_glossary_reports(eval_dir)
    replay_off, replay_on = _cqd.collect_glossary_replay_reports()

    if replay_off.get("total_items") != 215 or replay_off.get("glossary_changed_count") != 0:
        raise AssertionError(
            "Unexpected offline replay_off metrics: "
            f"total_items={replay_off.get('total_items')!r}, "
            f"glossary_changed_count={replay_off.get('glossary_changed_count')!r}"
        )
    if (
        replay_on.get("total_items") != 215
        or replay_on.get("glossary_changed_count") != 215
        or replay_on.get("target_term_accuracy_pct") != 100.0
        or replay_on.get("token_regression_count") != 0
    ):
        raise AssertionError(
            "Unexpected offline replay_on metrics: "
            f"total_items={replay_on.get('total_items')!r}, "
            f"glossary_changed_count={replay_on.get('glossary_changed_count')!r}, "
            f"target_term_accuracy_pct={replay_on.get('target_term_accuracy_pct')!r}, "
            f"token_regression_count={replay_on.get('token_regression_count')!r}"
        )

    wb = openpyxl.load_workbook(xlsx_path)
    th = build_excel_theme()

    ctx = WorkbookContext(
        wb=wb,
        theme=th,
        summaries=[],
        affected=[],
        off_summary={},
        on_summary={},
        off_report={},
        on_report={},
        base_report=None,
        tok_items=340,
        total_items=500,
        off_label="QA-Off",
        on_label="QA-On",
        effective_pytest_counts={},
        effective_vitest_counts={},
        glossary_replay_off=replay_off,
        glossary_replay_on=replay_on,
        glossary_live_off=live_off,
        glossary_live_on=live_on,
        n_glossary_rules=215,
        n_live_glossary_rules=215,
        live_api_rpt=None,
        live_sub_rpt=None,
        live_web_rpt=None,
        live_db_audit=None,
        s2_specs=[],
        s2_reports={},
        s3_bs1_rpt=None,
        s3_bs5_rpt=None,
        s3_bs20_rpt=None,
        s4_cold_rpt={},
        s4_cold_src="",
        s4_warm_rpt=None,
        s4_warm_src="",
        defect_categories=_cqd.DEFECT_CATEGORIES,
        table5_default_ids=_cqd.TABLE5_DEFAULT_IDS,
        rpt_val=_rpt_val,
        format_fallback_failsafe_cell=_cqd._format_fallback_failsafe_cell,
        build_table5_note=_cqd._build_table5_note,
        status_badge=_cqd._status_badge,
    )

    build_tabel5_glossary_sheet(ctx)

    ordered_sheets = [wb[name] for name in DESIRED_SHEET_ORDER if name in wb.sheetnames]
    extra_sheets = [wb[name] for name in wb.sheetnames if name not in DESIRED_SHEET_ORDER]
    wb._sheets = ordered_sheets + extra_sheets

    wb.save(xlsx_path)
    return xlsx_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Populate Tabel5_Ablasi_Glosarium into Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx."
    )
    parser.add_argument(
        "--xlsx",
        type=Path,
        default=DEFAULT_XLSX,
        help="Target N=500 workbook path.",
    )
    parser.add_argument(
        "--eval-dir",
        type=Path,
        default=EVAL_DIR,
        help="Directory containing glossary eval JSON files.",
    )
    args = parser.parse_args(argv)
    out = populate_n500_tabel5(args.xlsx, args.eval_dir)
    print(f"Populated Tabel5_Ablasi_Glosarium into: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
