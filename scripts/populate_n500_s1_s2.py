#!/usr/bin/env python3
"""Populate ONLY N=500 S1 & S2 results into Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx.

Populates:
  - Tabel3_Mutu_dan_Model (via build_tabel3_sheet)
  - Tabel7_Kualitatif (via build_tabel7_qualitative_sheet)
  - Audit_Kerusakan_QA (via build_audit_sheet)
  - Tabel6_Model_Batch_Cache Blok A only (rows 6..10: S2-A..S2-E), leaving Blok B (S3)
    and Blok C (S4) as blank yellow TODO cells with guarded formulas intact
  - Checklist_Data_Bab3 rows 7, 8, 9, 13 only -> SUDAH ADA

Leaves Tabel5_Ablasi_Glosarium, Uji_Langsung_E2E_Web, Analisis_Database_Live,
Ringkasan_Uji_Unit_3_1, and Grafik_Evaluasi_Bab3 (including all 8 native charts) untouched,
and never modifies Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx.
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
from excel_report.sheets_eval import (  # noqa: E402
    build_audit_sheet,
    build_tabel3_sheet,
    build_tabel7_qualitative_sheet,
)
from excel_report.styles import _estimate_row_height, build_excel_theme  # noqa: E402

DEFAULT_XLSX = REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx"
ARCHIVE_XLSX = REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator.xlsx"
EVAL_DIR = REPO_ROOT / "Artikel" / "eval_results"

REQUIRED_JSONS: tuple[str, ...] = (
    "s1_off_t0.json",
    "s1_mask_t0.json",
    "s2_e2b.json",
    "s2_qwen35_4b.json",
    "s2_qwen3_8b.json",
    "s2_12b.json",
)


def _load_verified_n500_reports(eval_dir: Path = EVAL_DIR) -> dict[str, dict[str, Any]]:
    """Load the 6 S1/S2 JSON reports and assert total_items == 500 and shuffle_seed == 42."""
    reports: dict[str, dict[str, Any]] = {}
    for fname in REQUIRED_JSONS:
        path = eval_dir / fname
        if not path.exists():
            raise FileNotFoundError(f"Missing required N=500 report: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        total_items = data.get("total_items")
        shuffle_seed = data.get("shuffle_seed")
        if total_items != 500:
            raise AssertionError(
                f"{path} has total_items={total_items!r}, expected 500"
            )
        if shuffle_seed != 42:
            raise AssertionError(
                f"{path} has shuffle_seed={shuffle_seed!r}, expected 42"
            )
        reports[fname] = data
    return reports


def _round_ms(v: float) -> float:
    return round(v, 2) if abs(v) < 10.0 else round(v, 1)


def _populate_tabel6_blok_a_only(
    ws6: Any,
    th: Any,
    on_report: dict[str, Any],
    s2_reports: dict[str, dict[str, Any]],
) -> None:
    """Populate ONLY Blok A (rows 6..10) in Tabel6_Model_Batch_Cache."""
    seed = on_report.get("shuffle_seed")
    seed_note = f", shuffle_seed={seed}" if seed is not None else ""
    ws6["A2"].value = (
        f"Protokol terkunci: temperature=0.0, top_p=1.0, 1 warm-up batch dibuang, n=3 ulangan (rata-rata){seed_note}. "
        "Blok A (S2) terisi dari JSON N=500; sel kuning Blok B & C menunggu hasil evaluasi baru N=500."
    )
    ws6["A24"].value = (
        f"Catatan: ᵃ S2-A dan BS-10 merujuk konfigurasi default mars-translator-gemma4:latest (BS=10, N=500, n=3{seed_note}). "
        "ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload (70% GPU / 30% CPU RAM) pada RTX 4060 8 GB. "
        "Nilai N/A pada kolom Kecepatan (tok/s) untuk Warm Cache menandakan 0 panggilan inferensi Ollama karena seluruh segmen dilayani dari cache SQLite lokal."
    )

    t6_num_fmts = {
        2: "0.00",
        3: "#,##0.0",
        4: "#,##0.0",
        5: "#,##0.0",
        6: "#,##0.0",
        7: "0.00",
        8: "0.0",
        9: "0.00",
        10: '0.00"x"',
    }
    blok_a_rows: tuple[tuple[int, dict[str, Any], str], ...] = (
        (6, on_report, '=IF(AND(ISNUMBER(B6),B6>0),1,"")'),
        (7, s2_reports["S2-B"], '=IF(AND(ISNUMBER(B7),ISNUMBER($B$6),B7>0),$B$6/B7,"")'),
        (8, s2_reports["S2-C"], '=IF(AND(ISNUMBER(B8),ISNUMBER($B$6),B8>0),$B$6/B8,"")'),
        (9, s2_reports["S2-D"], '=IF(AND(ISNUMBER(B9),ISNUMBER($B$6),B9>0),$B$6/B9,"")'),
        (10, s2_reports["S2-E"], '=IF(AND(ISNUMBER(B10),ISNUMBER($B$6),B10>0),$B$6/B10,"")'),
    )

    for row_idx, rpt, speedup_formula in blok_a_rows:
        row_fill = th.alt_fill if (row_idx % 2 == 0) else th.white_fill
        tok_s = _rpt_val(rpt, "tokens_per_sec", 0.0)
        tok_cell: Any = "N/A" if (rpt.get("use_cache") and tok_s == 0.0) else round(tok_s, 1)
        metric_vals = [
            round(_rpt_val(rpt, "total_elapsed_s", 0.0), 2),
            _round_ms(_rpt_val(rpt, "latency_p50_ms", 0.0)),
            _round_ms(_rpt_val(rpt, "latency_p95_ms", 0.0)),
            _round_ms(_rpt_val(rpt, "per_item_latency_p50_ms", 0.0)),
            _round_ms(_rpt_val(rpt, "per_item_latency_p95_ms", 0.0)),
            round(_rpt_val(rpt, "segments_per_sec", 0.0), 2),
            tok_cell,
            round(_rpt_val(rpt, "fallback_rate", 0.0), 2),
        ]
        for offset, val in enumerate(metric_vals):
            c_idx = 2 + offset
            cell = ws6.cell(row=row_idx, column=c_idx)
            cell.value = val
            cell.fill = row_fill
            if c_idx in (3, 4, 5, 6) and isinstance(val, (int, float)) and abs(float(val)) < 10.0:
                cell.number_format = "0.00"
            elif c_idx in t6_num_fmts:
                cell.number_format = t6_num_fmts[c_idx]

        j_cell = ws6.cell(row=row_idx, column=10)
        j_cell.value = speedup_formula
        j_cell.number_format = '0.00"x"'
        j_cell.fill = row_fill

        k_cell = ws6.cell(row=row_idx, column=11)
        k_cell.value = f"rata-rata n={rpt.get('repeats', 1)} (T=0.0, warmup={rpt.get('warmup_batches', 0)})"
        k_cell.fill = row_fill


def _update_checklist_s1_s2_rows(ws_chk: Any, th: Any, ctx: WorkbookContext) -> None:
    """Update ONLY rows 7, 8, 9, 13 of Checklist_Data_Bab3 to SUDAH ADA."""
    from openpyxl.styles import Alignment

    seed = ctx.on_report.get("shuffle_seed")
    seed_suffix = f", shuffle_seed={seed}" if seed is not None else ""
    chk_widths = [5.0, 23.0, 24.0, 42.0, 20.0, 58.0, 16.0]

    ws_chk["D13"].value = (
        f"Keluaran mentah S1-A ({ctx.off_label}) vs S1-B ({ctx.on_label}) + audit kerusakan QA "
        f"untuk sampel resmi N={ctx.total_items} ({', '.join(ctx.table5_default_ids)})"
    )
    source_notes = {
        7: f"Terisi dari Artikel/eval_results/s1_off_t0.json (N={ctx.total_items}, T=0.0, warmup=1, n=3{seed_suffix}).",
        8: f"Terisi dari Artikel/eval_results/s1_mask_t0.json (N={ctx.total_items}, T=0.0, warmup=1, n=3{seed_suffix}).",
        9: (
            "Terisi dari s1_mask_t0.json (S2-A) + s2_e2b.json, s2_qwen35_4b.json, "
            f"s2_qwen3_8b.json, s2_12b.json (N={ctx.total_items}, T=0.0, warmup=1, n=3{seed_suffix})."
        ),
        13: (
            "Terisi otomatis dari s1_off_t0.json dan s1_mask_t0.json "
            f"(N={ctx.total_items}{seed_suffix}) di Tabel7_Kualitatif & Audit_Kerusakan_QA."
        ),
    }

    for r_idx, note_txt in source_notes.items():
        st_cell = ws_chk.cell(row=r_idx, column=5)
        st_cell.value = "SUDAH ADA"
        st_cell.fill = th.green_soft_fill
        st_cell.font = th.status_pass_font
        st_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        ws_chk.cell(row=r_idx, column=6).value = note_txt
        row_pairs = [
            (ws_chk.cell(row=r_idx, column=c_i).value, chk_widths[c_i - 1])
            for c_i in range(1, 8)
        ]
        ws_chk.row_dimensions[r_idx].height = _estimate_row_height(
            row_pairs, min_h=30.0, max_h=110.0
        )


def populate_n500_s1_s2(
    xlsx_path: Path = DEFAULT_XLSX,
    eval_dir: Path = EVAL_DIR,
) -> Path:
    """Populate N=500 S1 & S2 sheets into ``xlsx_path`` without touching S3/S4/live/charts."""
    import openpyxl

    if not xlsx_path.exists():
        raise FileNotFoundError(f"Target workbook not found: {xlsx_path}")
    if xlsx_path.resolve() == ARCHIVE_XLSX.resolve():
        raise ValueError(f"Refusing to modify archive workbook: {ARCHIVE_XLSX}")

    reports = _load_verified_n500_reports(eval_dir)
    off_report = reports["s1_off_t0.json"]
    on_report = reports["s1_mask_t0.json"]

    off_summary = _cqd.summarize_report_defects(
        "QA-Off",
        off_report,
        source_path="Artikel/eval_results/s1_off_t0.json",
    )
    on_summary = _cqd.summarize_report_defects(
        "QA-On",
        on_report,
        source_path="Artikel/eval_results/s1_mask_t0.json",
    )
    summaries = [off_summary, on_summary]
    affected = _cqd.build_affected_comparison(summaries)

    s2_specs = [
        ("S2-B", "gemma4:e2b-it-qat (2B, QAT)", "Artikel/eval_results/s2_e2b.json"),
        ("S2-C", "qwen3.5:4b (4B)", "Artikel/eval_results/s2_qwen35_4b.json"),
        ("S2-D", "qwen3:8b (8B)", "Artikel/eval_results/s2_qwen3_8b.json"),
        ("S2-E", "gemma4:12b-it-qat (12B, QAT)ᵇ", "Artikel/eval_results/s2_12b.json"),
    ]
    s2_reports: dict[str, dict[str, Any]] = {
        "S2-B": reports["s2_e2b.json"],
        "S2-C": reports["s2_qwen35_4b.json"],
        "S2-D": reports["s2_qwen3_8b.json"],
        "S2-E": reports["s2_12b.json"],
    }

    wb = openpyxl.load_workbook(xlsx_path)
    th = build_excel_theme()

    ctx = WorkbookContext(
        wb=wb,
        theme=th,
        summaries=summaries,
        affected=affected,
        off_summary=off_summary,
        on_summary=on_summary,
        off_report=off_report,
        on_report=on_report,
        base_report=None,
        tok_items=int(on_report.get("technical_token_items", 340)),
        total_items=int(on_report.get("total_items", 500)),
        off_label="QA-Off",
        on_label="QA-On",
        effective_pytest_counts={},
        effective_vitest_counts={},
        glossary_replay_off=None,
        glossary_replay_on=None,
        glossary_live_off=None,
        glossary_live_on=None,
        n_glossary_rules=0,
        n_live_glossary_rules=0,
        live_api_rpt=None,
        live_sub_rpt=None,
        live_web_rpt=None,
        live_db_audit=None,
        s2_specs=s2_specs,
        s2_reports=s2_reports,
        s3_bs1_rpt=None,
        s3_bs5_rpt=None,
        s3_bs20_rpt=None,
        s4_cold_rpt=on_report,
        s4_cold_src="Artikel/eval_results/s1_mask_t0.json",
        s4_warm_rpt=None,
        s4_warm_src="Artikel/eval_results/s4_warm_bs10.json",
        defect_categories=_cqd.DEFECT_CATEGORIES,
        table5_default_ids=_cqd.TABLE5_DEFAULT_IDS,
        rpt_val=_rpt_val,
        format_fallback_failsafe_cell=_cqd._format_fallback_failsafe_cell,
        build_table5_note=_cqd._build_table5_note,
        status_badge=_cqd._status_badge,
    )

    build_tabel3_sheet(ctx)
    build_tabel7_qualitative_sheet(ctx)
    build_audit_sheet(ctx)

    _populate_tabel6_blok_a_only(
        wb["Tabel6_Model_Batch_Cache"],
        th,
        on_report,
        s2_reports,
    )
    _update_checklist_s1_s2_rows(wb["Checklist_Data_Bab3"], th, ctx)

    ordered_sheets = [wb[name] for name in DESIRED_SHEET_ORDER if name in wb.sheetnames]
    extra_sheets = [wb[name] for name in wb.sheetnames if name not in DESIRED_SHEET_ORDER]
    wb._sheets = ordered_sheets + extra_sheets

    wb.save(xlsx_path)
    return xlsx_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Populate N=500 S1 & S2 results into Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx."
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
        help="Directory containing N=500 eval JSON files.",
    )
    args = parser.parse_args(argv)
    out = populate_n500_s1_s2(args.xlsx, args.eval_dir)
    print(f"Populated N=500 S1 & S2 into: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
