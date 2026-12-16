"""Deterministic defect audit & comparison for Mars Web Translator AI eval reports.

Reads two or more JSON evaluation reports produced by ``scripts/run_eval.py --live``
and classifies every segment into objective defect categories (XML entity/tag leaks,
corrupted technical tokens, operator whitespace drift, prompt leaks, CJK leakage,
empty output, silent untranslated output, and fail-safe reversions).

Exports CLI tables, Markdown comparison reports, CSV summaries, and optionally
populates ``Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx`` with verified numbers.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SERVER_DIR = REPO_ROOT / "server"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from eval_core.defects import (  # noqa: E402
    CHINESE_CHAR_RE,
    DEFECT_CATEGORIES,
    TABLE5_DEFAULT_IDS,
    _build_table5_note,
    _format_fallback_failsafe_cell,
    _normalize_code_spacing,
    _normalize_text,
    _status_badge,
    build_affected_comparison,
    classify_item_defects,
    collect_glossary_replay_reports,
    collect_pytest_counts,
    collect_vitest_counts,
    format_cli_summary,
    render_markdown_report,
    summarize_report_defects,
    write_csv_report,
)
from excel_report import update_excel_workbook as _excel_update_workbook  # noqa: E402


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
    """Populate existing Bab 3 sheets and create/refresh all 10 evaluation sheets."""
    _excel_update_workbook(
        xlsx_path=xlsx_path,
        summaries=summaries,
        affected=affected,
        off_summary=off_summary,
        on_summary=on_summary,
        off_report=off_report,
        on_report=on_report,
        pytest_counts=pytest_counts,
        base_report=base_report,
        glossary_replay_off=glossary_replay_off,
        glossary_replay_on=glossary_replay_on,
        glossary_live_off=glossary_live_off,
        glossary_live_on=glossary_live_on,
    )


def _parse_input_arg(raw: str) -> tuple[str, Path]:
    if "=" not in raw:
        path = Path(raw)
        return path.stem, path
    label, path_str = raw.split("=", 1)
    return label.strip(), Path(path_str.strip())


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit and compare defects across live Mars Translator evaluation JSON reports."
    )
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        help='Report specification as "Label=path/to/report.json" (repeatable).',
    )
    parser.add_argument("--markdown", default=None, help="Output Markdown path.")
    parser.add_argument("--csv", default=None, help="Output CSV path.")
    parser.add_argument("--xlsx", default=None, help="Excel workbook path to update.")
    parser.add_argument(
        "--off-key",
        default=None,
        help="Label of baseline QA-OFF report for Table 3/5 (default: first --input).",
    )
    parser.add_argument(
        "--on-key",
        default=None,
        help="Label of target QA-ON report for Table 3/4/5 (default: last --input).",
    )
    parser.add_argument(
        "--pytest-counts",
        default=None,
        help='Optional JSON map of pytest file -> passed count, e.g. \'{"test_qa_pipeline.py": 38}\'.',
    )
    parser.add_argument("--glossary-replay-off", default=None, help="Optional JSON path for controlled G-Off report.")
    parser.add_argument("--glossary-replay-on", default=None, help="Optional JSON path for controlled G-On report.")
    parser.add_argument("--glossary-live-off", default=None, help="Optional JSON path for live G-Off report.")
    parser.add_argument("--glossary-live-on", default=None, help="Optional JSON path for live G-On report.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    parsed_inputs = [_parse_input_arg(raw) for raw in args.input]
    reports_by_label: dict[str, dict[str, Any]] = {}
    summaries: list[dict[str, Any]] = []

    for label, path in parsed_inputs:
        resolved = path if path.exists() else (REPO_ROOT / path)
        if not resolved.exists():
            raise FileNotFoundError(f"Evaluation report not found: {resolved}")
        report = json.loads(resolved.read_text(encoding="utf-8"))
        reports_by_label[label] = report
        summaries.append(summarize_report_defects(label, report, source_path=str(path)))

    affected = build_affected_comparison(summaries)
    print(format_cli_summary(summaries, affected))

    if args.markdown:
        md_path = Path(args.markdown)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(
            render_markdown_report(summaries, affected),
            encoding="utf-8",
        )
        print(f"Markdown report written to {md_path}")

    if args.csv:
        csv_path = Path(args.csv)
        write_csv_report(csv_path, summaries)
        print(f"CSV report written to {csv_path}")

    if args.xlsx:
        off_label = args.off_key or summaries[0]["label"]
        on_label = args.on_key or summaries[-1]["label"]
        summary_map = {s["label"]: s for s in summaries}
        if off_label not in summary_map or on_label not in summary_map:
            raise ValueError(f"Unknown --off-key={off_label!r} or --on-key={on_label!r}")
        if args.pytest_counts == "auto" or args.pytest_counts is None:
            pytest_counts = collect_pytest_counts()
        else:
            pytest_counts = json.loads(args.pytest_counts)

        def _load_opt(p_str: str | None) -> dict[str, Any] | None:
            if not p_str:
                return None
            p = Path(p_str)
            resolved = p if p.exists() else (REPO_ROOT / p)
            return json.loads(resolved.read_text(encoding="utf-8")) if resolved.exists() else None

        base_rpt = reports_by_label.get("QA-Base")
        xlsx_path = Path(args.xlsx)
        update_excel_workbook(
            xlsx_path=xlsx_path,
            summaries=summaries,
            affected=affected,
            off_summary=summary_map[off_label],
            on_summary=summary_map[on_label],
            off_report=reports_by_label[off_label],
            on_report=reports_by_label[on_label],
            pytest_counts=pytest_counts,
            base_report=base_rpt,
            glossary_replay_off=_load_opt(args.glossary_replay_off),
            glossary_replay_on=_load_opt(args.glossary_replay_on),
            glossary_live_off=_load_opt(args.glossary_live_off),
            glossary_live_on=_load_opt(args.glossary_live_on),
        )
        print(f"Excel workbook updated at {xlsx_path}")

    return 0


__all__ = [
    "CHINESE_CHAR_RE",
    "DEFECT_CATEGORIES",
    "REPO_ROOT",
    "SCRIPTS_DIR",
    "SERVER_DIR",
    "TABLE5_DEFAULT_IDS",
    "_build_table5_note",
    "_format_fallback_failsafe_cell",
    "_normalize_code_spacing",
    "_normalize_text",
    "_parse_input_arg",
    "_status_badge",
    "build_affected_comparison",
    "build_arg_parser",
    "classify_item_defects",
    "collect_glossary_replay_reports",
    "collect_pytest_counts",
    "collect_vitest_counts",
    "format_cli_summary",
    "main",
    "render_markdown_report",
    "summarize_report_defects",
    "update_excel_workbook",
    "write_csv_report",
]


if __name__ == "__main__":
    raise SystemExit(main())
