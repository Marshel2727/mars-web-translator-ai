"""Modular Excel workbook builder package for Bab 3 evaluation results."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Callable

from excel_report.sheet_sinta2_stats import build_sinta2_stats_sheet
from excel_report.sheets_charts import build_charts_dashboard_sheet
from excel_report.sheets_eval import (
    build_audit_sheet,
    build_checklist_sheet,
    build_tabel3_sheet,
    build_tabel5_glossary_sheet,
    build_tabel6_perf_sheet,
    build_tabel7_qualitative_sheet,
    build_unit_summary_sheet,
)
from excel_report.sheets_live import build_live_db_analysis_sheet, build_live_e2e_sheet
from excel_report.styles import ExcelTheme, build_excel_theme

DESIRED_SHEET_ORDER: tuple[str, ...] = (
    "Checklist_Data_Bab3",
    "Tabel3_Mutu_dan_Model",
    "Tabel5_Ablasi_Glosarium",
    "Tabel6_Model_Batch_Cache",
    "Tabel7_Kualitatif",
    "Uji_Langsung_E2E_Web",
    "Analisis_Database_Live",
    "Grafik_Evaluasi_Bab3",
    "Statistik_SINTA2",
    "Ringkasan_Uji_Unit_3_1",
    "Audit_Kerusakan_QA",
)


@dataclass
class WorkbookContext:
    """Shared context passed to every sheet builder in ``scripts/excel_report``."""

    wb: Any
    theme: ExcelTheme
    summaries: list[dict[str, Any]]
    affected: list[dict[str, Any]]
    off_summary: dict[str, Any]
    on_summary: dict[str, Any]
    off_report: dict[str, Any]
    on_report: dict[str, Any]
    base_report: dict[str, Any] | None
    tok_items: int
    total_items: int
    off_label: str
    on_label: str
    effective_pytest_counts: dict[str, int]
    effective_vitest_counts: dict[str, int]
    glossary_replay_off: dict[str, Any] | None
    glossary_replay_on: dict[str, Any] | None
    glossary_live_off: dict[str, Any] | None
    glossary_live_on: dict[str, Any] | None
    n_glossary_rules: int
    n_live_glossary_rules: int
    live_api_rpt: dict[str, Any] | None
    live_sub_rpt: dict[str, Any] | None
    live_web_rpt: dict[str, Any] | None
    live_db_audit: dict[str, Any] | None
    s2_specs: list[tuple[str, str, str]]
    s2_reports: dict[str, dict[str, Any] | None]
    s3_bs1_rpt: dict[str, Any] | None
    s3_bs5_rpt: dict[str, Any] | None
    s3_bs20_rpt: dict[str, Any] | None
    s4_cold_rpt: dict[str, Any]
    s4_cold_src: str
    s4_warm_rpt: dict[str, Any] | None
    s4_warm_src: str
    defect_categories: tuple[tuple[str, str], ...]
    table5_default_ids: tuple[str, ...]
    rpt_val: Callable[[dict[str, Any], str, float], float]
    format_fallback_failsafe_cell: Callable[[dict[str, Any] | None], str]
    build_table5_note: Callable[..., tuple[str, str]]
    status_badge: Callable[[dict[str, Any] | None], str]
    sinta2_stats: dict[str, Any] | None = None


def _rpt_val(rpt: dict[str, Any], key: str, default: float = 0.0) -> float:
    rep = rpt.get("repeated_stats")
    if isinstance(rep, dict):
        entry = rep.get(key)
        if isinstance(entry, dict) and entry.get("mean") is not None:
            return float(entry["mean"])
    val = rpt.get(key)
    return float(val) if val is not None else float(default)


def update_excel_workbook(
    xlsx_path: Path,
    summaries: list[dict[str, Any]],
    affected: list[dict[str, Any]],
    off_summary: dict[str, Any],
    on_summary: dict[str, Any],
    off_report: dict[str, Any],
    on_report: dict[str, Any],
    pytest_counts: dict[str, int] | None = None,
    base_report: dict[str, Any] | None = None,
    glossary_replay_off: dict[str, Any] | None = None,
    glossary_replay_on: dict[str, Any] | None = None,
    glossary_live_off: dict[str, Any] | None = None,
    glossary_live_on: dict[str, Any] | None = None,
) -> None:
    """Populate existing Bab 3 sheets and create/refresh all 11 evaluation sheets."""
    import openpyxl

    import compare_qa_defects as _cqd

    wb = openpyxl.load_workbook(xlsx_path)
    theme = build_excel_theme()
    repo_root = _cqd.REPO_ROOT

    tok_items = int(on_report.get("technical_token_items", 115))
    total_items = int(on_report.get("total_items", 200))
    off_label = off_summary["label"]
    on_label = on_summary["label"]
    effective_pytest_counts = (
        pytest_counts if pytest_counts is not None else _cqd.collect_pytest_counts()
    )
    effective_vitest_counts = _cqd.collect_vitest_counts()

    if glossary_replay_off is None and glossary_replay_on is None:
        glossary_replay_off, glossary_replay_on = _cqd.collect_glossary_replay_reports()

    if glossary_live_off is None:
        p_live_off = repo_root / "Artikel" / "eval_results" / "glossary_live_off.json"
        if p_live_off.exists():
            glossary_live_off = json.loads(p_live_off.read_text(encoding="utf-8"))
    if glossary_live_on is None:
        p_live_on = repo_root / "Artikel" / "eval_results" / "glossary_live_on.json"
        if p_live_on.exists():
            glossary_live_on = json.loads(p_live_on.read_text(encoding="utf-8"))

    def _resolve_glossary_rule_count() -> int:
        for rpt in (glossary_replay_on, glossary_replay_off):
            if isinstance(rpt, dict):
                val = rpt.get("target_term_total") or rpt.get("total_items")
                if isinstance(val, int) and val > 0:
                    return val
        glossary_path = repo_root / "server" / "app" / "data" / "glossary.json"
        if glossary_path.exists():
            try:
                data = json.loads(glossary_path.read_text(encoding="utf-8"))
                corrections = data.get("corrections") or []
                if corrections:
                    return len(corrections)
            except Exception:
                pass
        for rpt in (glossary_live_on, glossary_live_off):
            if isinstance(rpt, dict):
                val = rpt.get("target_term_total") or rpt.get("total_items")
                if isinstance(val, int) and val > 0:
                    return val
        return 0

    n_glossary_rules = _resolve_glossary_rule_count()
    n_live_glossary_rules = (
        int(
            glossary_live_on.get(
                "target_term_total",
                glossary_live_on.get("total_items", n_glossary_rules),
            )
        )
        if isinstance(glossary_live_on, dict)
        else n_glossary_rules
    )

    def _load_json_opt(rel_path: str) -> dict[str, Any] | None:
        candidate = repo_root / rel_path
        if not candidate.exists():
            return None
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _load_matching_report(rel_path: str, expected_total: int) -> dict[str, Any] | None:
        candidate = repo_root / rel_path
        if not candidate.exists():
            return None
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            return None
        if int(data.get("total_items", 0)) != expected_total:
            return None
        return data

    live_api_rpt = _load_json_opt("Artikel/eval_results/live_api_e2e.json")
    live_sub_rpt = _load_json_opt("Artikel/eval_results/live_subtitle_e2e.json")
    live_web_rpt = _load_json_opt("Artikel/eval_results/live_browser_e2e.json")
    live_db_audit = _load_json_opt("Artikel/eval_results/live_browser_db_audit.json")
    sinta2_stats = _load_json_opt("Artikel/eval_results/sinta2_statistical_analysis.json")

    s2_specs = [
        ("S2-A0", "gemma4:e4b-it-qat (4B QAT, stock tanpa Modelfile)", "Artikel/eval_results/s2_e4b_stock.json"),
        ("S2-B", "gemma4:e2b-it-qat (2B, QAT)", "Artikel/eval_results/s2_e2b.json"),
        ("S2-C", "qwen3.5:4b (4B)", "Artikel/eval_results/s2_qwen35_4b.json"),
        ("S2-D", "qwen3:8b (8B)", "Artikel/eval_results/s2_qwen3_8b.json"),
        ("S2-E", "gemma4:12b-it-qat (12B, QAT)ᵇ", "Artikel/eval_results/s2_12b.json"),
    ]
    s2_reports = {
        code: _load_matching_report(src_p, total_items) for code, _, src_p in s2_specs
    }
    s3_bs1_rpt = _load_matching_report("Artikel/eval_results/s3_bs1.json", total_items)
    s3_bs5_rpt = _load_matching_report("Artikel/eval_results/s3_bs5.json", total_items)
    s3_bs20_rpt = _load_matching_report("Artikel/eval_results/s3_bs20.json", total_items)
    s4_cold_src = "Artikel/eval_results/s4_cold_matched.json"
    s4_cold_rpt = _load_matching_report(s4_cold_src, total_items)
    if s4_cold_rpt is None:
        s4_cold_src = "Artikel/eval_results/s4_cold.json"
        s4_cold_rpt = _load_matching_report(s4_cold_src, total_items)
    if s4_cold_rpt is None:
        s4_cold_src = "Artikel/eval_results/s1_mask_t0.json"
        s4_cold_rpt = on_report
    s4_warm_src = "Artikel/eval_results/s4_warm_bs10.json"
    s4_warm_rpt = _load_matching_report(s4_warm_src, total_items)
    if s4_warm_rpt is None:
        s4_warm_rpt = _load_matching_report("Artikel/eval_results/s4_warm.json", total_items)
        if s4_warm_rpt is not None:
            s4_warm_src = "Artikel/eval_results/s4_warm.json"

    ctx = WorkbookContext(
        wb=wb,
        theme=theme,
        summaries=summaries,
        affected=affected,
        off_summary=off_summary,
        on_summary=on_summary,
        off_report=off_report,
        on_report=on_report,
        base_report=base_report,
        tok_items=tok_items,
        total_items=total_items,
        off_label=off_label,
        on_label=on_label,
        effective_pytest_counts=effective_pytest_counts,
        effective_vitest_counts=effective_vitest_counts,
        glossary_replay_off=glossary_replay_off,
        glossary_replay_on=glossary_replay_on,
        glossary_live_off=glossary_live_off,
        glossary_live_on=glossary_live_on,
        n_glossary_rules=n_glossary_rules,
        n_live_glossary_rules=n_live_glossary_rules,
        live_api_rpt=live_api_rpt,
        live_sub_rpt=live_sub_rpt,
        live_web_rpt=live_web_rpt,
        live_db_audit=live_db_audit,
        s2_specs=s2_specs,
        s2_reports=s2_reports,
        s3_bs1_rpt=s3_bs1_rpt,
        s3_bs5_rpt=s3_bs5_rpt,
        s3_bs20_rpt=s3_bs20_rpt,
        s4_cold_rpt=s4_cold_rpt,
        s4_cold_src=s4_cold_src,
        s4_warm_rpt=s4_warm_rpt,
        s4_warm_src=s4_warm_src,
        defect_categories=_cqd.DEFECT_CATEGORIES,
        table5_default_ids=_cqd.TABLE5_DEFAULT_IDS,
        rpt_val=_rpt_val,
        format_fallback_failsafe_cell=_cqd._format_fallback_failsafe_cell,
        build_table5_note=_cqd._build_table5_note,
        status_badge=_cqd._status_badge,
        sinta2_stats=sinta2_stats,
    )

    build_checklist_sheet(ctx)
    build_tabel3_sheet(ctx)
    build_tabel5_glossary_sheet(ctx)
    build_tabel6_perf_sheet(ctx)
    build_tabel7_qualitative_sheet(ctx)
    build_live_e2e_sheet(ctx)
    build_unit_summary_sheet(ctx)
    build_audit_sheet(ctx)
    build_charts_dashboard_sheet(ctx)
    build_live_db_analysis_sheet(ctx)
    build_sinta2_stats_sheet(ctx)

    ordered_sheets = [wb[name] for name in DESIRED_SHEET_ORDER if name in wb.sheetnames]
    extra_sheets = [wb[name] for name in wb.sheetnames if name not in DESIRED_SHEET_ORDER]
    wb._sheets = ordered_sheets + extra_sheets

    wb.save(xlsx_path)


__all__ = ["DESIRED_SHEET_ORDER", "WorkbookContext", "update_excel_workbook"]
