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
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
SERVER_DIR = REPO_ROOT / "server"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.utils.language_detector import detect_language  # noqa: E402
from run_eval import extract_technical_tokens, has_prompt_leak  # noqa: E402
from excel_report import update_excel_workbook as _excel_update_workbook  # noqa: E402
from excel_report.styles import _copy_cell_style, _style_table_header_row  # noqa: E402

CHINESE_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_CODE_OPERATOR_WS_RE = re.compile(
    r"\s*(===|!==|==|!=|<=|>=|=>|->|&&|\|\||[=<>,:;()\[\]{}])\s*"
)
_ITEM_TAG_RE = re.compile(
    r"</?item(?:\s+[^>]*)?>|&lt;/?item(?:\s+[^&]*)?&gt;|</item\b",
    re.IGNORECASE,
)

DEFECT_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("xml_entity_or_tag_leak", "Bocor Entitas XML / Tag <item>"),
    ("tech_token_corrupted", "Token Teknis Rusak / Hilang"),
    ("tech_token_whitespace_drift", "Pergeseran Spasi Operator Token"),
    ("prompt_leak", "Kebocoran Prompt Internal"),
    ("cjk_contamination", "Kontaminasi Aksara CJK"),
    ("empty_output", "Keluaran Kosong"),
    ("untranslated_silent", "Gagal Terjemah Diam-Diam"),
)

TABLE5_DEFAULT_IDS: tuple[str, ...] = (
    "eval-76",
    "eval-55",
    "eval-168",
    "eval-28",
    "eval-98",
    "eval-125",
)


def _normalize_code_spacing(code: str) -> str:
    collapsed = re.sub(r"\s+", " ", code.strip())
    return _CODE_OPERATOR_WS_RE.sub(r"\1", collapsed)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def classify_item_defects(item: dict[str, Any]) -> dict[str, Any]:
    """Classify one evaluation item into defect flags and clean/fail-safe states."""
    item_id = str(item.get("id", ""))
    source = str(item.get("source", ""))
    reference = str(item.get("reference", ""))
    hypothesis = str(item.get("hypothesis", ""))
    qa_status = str(item.get("qa_status", ""))

    # 1. XML entity or wrapper <item> tag leak not present in source
    xml_leak = False
    for entity in ("&lt;", "&gt;", "&amp;"):
        if entity in hypothesis and entity not in source:
            xml_leak = True
            break
    if not xml_leak:
        src_lower = source.lower()
        if "<item" not in src_lower and "</item" not in src_lower:
            if _ITEM_TAG_RE.search(hypothesis):
                xml_leak = True

    # 2 & 3. Technical token corruption vs operator/delimiter whitespace drift
    src_tokens = extract_technical_tokens(source)
    hyp_tokens = extract_technical_tokens(hypothesis)
    hyp_norms = {_normalize_code_spacing(tok) for tok in hyp_tokens}
    missing_exact = sorted(src_tokens - hyp_tokens)

    whitespace_drift_tokens: list[str] = []
    corrupted_tokens: list[str] = []
    for tok in missing_exact:
        if _normalize_code_spacing(tok) in hyp_norms:
            whitespace_drift_tokens.append(tok)
        else:
            corrupted_tokens.append(tok)

    tech_token_corrupted = bool(corrupted_tokens)
    tech_token_whitespace_drift = bool(whitespace_drift_tokens)

    # 4. Prompt leak
    prompt_leak = has_prompt_leak(hypothesis)

    # 5. Unexpected CJK characters
    cjk_contamination = bool(CHINESE_CHAR_RE.search(hypothesis)) and not bool(
        CHINESE_CHAR_RE.search(source)
    )

    # 6. Empty output
    empty_output = not hypothesis.strip()

    # 7. Explicit QA fail-safe vs silent untranslated output
    failsafe_reverted = qa_status == "rejected" and (
        _normalize_text(hypothesis) == _normalize_text(source)
    )

    untranslated_silent = False
    if not failsafe_reverted and qa_status != "unchanged" and not empty_output:
        if _normalize_text(hypothesis) == _normalize_text(source):
            untranslated_silent = True
        else:
            src_lang, _ = detect_language(source)
            hyp_lang, _ = detect_language(hypothesis)
            if src_lang == "en" and hyp_lang == "en":
                untranslated_silent = True

    defects = [
        name
        for name, active in (
            ("xml_entity_or_tag_leak", xml_leak),
            ("tech_token_corrupted", tech_token_corrupted),
            ("tech_token_whitespace_drift", tech_token_whitespace_drift),
            ("prompt_leak", prompt_leak),
            ("cjk_contamination", cjk_contamination),
            ("empty_output", empty_output),
            ("untranslated_silent", untranslated_silent),
        )
        if active
    ]

    is_defective = bool(defects)
    is_clean_translated_intact = not is_defective and not failsafe_reverted

    return {
        "id": item_id,
        "source": source,
        "reference": reference,
        "hypothesis": hypothesis,
        "qa_status": qa_status,
        "qa_feedback": item.get("qa_feedback"),
        "chrf": float(item.get("chrf", 0.0)),
        "token_f1": float(item.get("token_f1", 0.0)),
        "technical_preservation": float(item.get("technical_preservation", 1.0)),
        "source_tech_tokens": sorted(src_tokens),
        "corrupted_tokens": corrupted_tokens,
        "whitespace_drift_tokens": whitespace_drift_tokens,
        "defects": defects,
        "xml_entity_or_tag_leak": xml_leak,
        "tech_token_corrupted": tech_token_corrupted,
        "tech_token_whitespace_drift": tech_token_whitespace_drift,
        "prompt_leak": prompt_leak,
        "cjk_contamination": cjk_contamination,
        "empty_output": empty_output,
        "untranslated_silent": untranslated_silent,
        "failsafe_reverted": failsafe_reverted,
        "is_defective": is_defective,
        "is_clean_translated_intact": is_clean_translated_intact,
    }


def summarize_report_defects(
    label: str,
    report: dict[str, Any],
    source_path: str = "",
) -> dict[str, Any]:
    """Compute aggregate defect statistics across all items in an eval JSON report."""
    items = report.get("items") or []
    total_items = len(items)

    classified_items: list[dict[str, Any]] = []
    items_by_id: dict[str, dict[str, Any]] = {}
    category_counts: dict[str, int] = {key: 0 for key, _ in DEFECT_CATEGORIES}
    category_item_ids: dict[str, list[str]] = {key: [] for key, _ in DEFECT_CATEGORIES}
    failsafe_item_ids: list[str] = []

    clean_count = 0
    defective_count = 0
    failsafe_count = 0
    total_source_tech_tokens = 0
    corrupted_tech_tokens_count = 0
    whitespace_drift_tokens_count = 0

    for raw_item in items:
        c = classify_item_defects(raw_item)
        classified_items.append(c)
        items_by_id[c["id"]] = c

        total_source_tech_tokens += len(c["source_tech_tokens"])
        corrupted_tech_tokens_count += len(c["corrupted_tokens"])
        whitespace_drift_tokens_count += len(c["whitespace_drift_tokens"])

        for key, _ in DEFECT_CATEGORIES:
            if c[key]:
                category_counts[key] += 1
                category_item_ids[key].append(c["id"])

        if c["is_defective"]:
            defective_count += 1
        elif c["failsafe_reverted"]:
            failsafe_count += 1
            failsafe_item_ids.append(c["id"])
        else:
            clean_count += 1

    broken_tech_tokens_count = corrupted_tech_tokens_count + whitespace_drift_tokens_count
    denom = total_items if total_items > 0 else 1

    xml_protocol_defect_ids = [
        c["id"] for c in classified_items if c["xml_entity_or_tag_leak"]
    ]
    pure_llm_generative_defect_ids = [
        c["id"]
        for c in classified_items
        if c["is_defective"] and not c["xml_entity_or_tag_leak"]
    ]
    xml_overlap_tech_ids = [
        c["id"]
        for c in classified_items
        if c["xml_entity_or_tag_leak"]
        and (c["tech_token_corrupted"] or c["tech_token_whitespace_drift"])
    ]
    xml_protocol_only_defect_count = len(xml_protocol_defect_ids)
    pure_llm_generative_defect_count = len(pure_llm_generative_defect_ids)

    final_failsafe_count = int(
        report.get("final_failsafe_count", report.get("qa_rejected_count", 0))
    )
    final_failsafe_rate = float(
        report.get("final_failsafe_rate", report.get("qa_rejection_rate", 0.0))
    )

    return {
        "label": label,
        "source_path": source_path,
        "model": report.get("model", ""),
        "qa_glossary_enabled": bool(report.get("qa_glossary_enabled", True)),
        "total_items": total_items,
        "mean_chrf": float(report.get("mean_chrf", 0.0)),
        "mean_token_f1": float(report.get("mean_token_f1", 0.0)),
        "mean_technical_preservation": float(report.get("mean_technical_preservation", 1.0)),
        "mean_technical_preservation_with_tokens": float(
            report.get("mean_technical_preservation_with_tokens", 1.0)
        ),
        "technical_token_items": int(report.get("technical_token_items", 0)),
        "gpu_vram_mb": report.get("gpu_vram_mb"),
        "gpu_percent": report.get("gpu_percent", 0),
        "gpu_vram_total_mb": report.get("gpu_vram_total_mb"),
        "nvidia_vram_mean_mb": report.get("nvidia_vram_mean_mb"),
        "nvidia_vram_peak_mb": report.get("nvidia_vram_peak_mb"),
        "nvidia_vram_delta_peak_mb": report.get("nvidia_vram_delta_peak_mb"),
        "gpu_vram_util_peak_pct": report.get("gpu_vram_util_peak_pct"),
        "ollama_process_vram_mb": report.get("ollama_process_vram_mb"),
        "total_elapsed_s": float(report.get("total_elapsed_s", 0.0)),
        "segments_per_sec": float(report.get("segments_per_sec", 0.0)),
        "tokens_per_sec": float(report.get("tokens_per_sec", 0.0)),
        "fallback_calls": int(report.get("fallback_calls", 0)),
        "fallback_rate": float(report.get("fallback_rate", 0.0)),
        "initial_qa_rejected_count": int(report.get("initial_qa_rejected_count", 0)),
        "initial_qa_rejection_rate": float(report.get("initial_qa_rejection_rate", 0.0)),
        "qa_rejected_count": final_failsafe_count,
        "qa_rejection_rate": final_failsafe_rate,
        "final_failsafe_count": final_failsafe_count,
        "final_failsafe_rate": final_failsafe_rate,
        "clean_translated_intact_count": clean_count,
        "clean_translated_intact_pct": round((clean_count / denom) * 100.0, 2)
        if total_items
        else 0.0,
        "defective_items_count": defective_count,
        "defective_items_pct": round((defective_count / denom) * 100.0, 2)
        if total_items
        else 0.0,
        "xml_protocol_only_defect_count": xml_protocol_only_defect_count,
        "xml_protocol_only_defect_pct": round(
            (xml_protocol_only_defect_count / denom) * 100.0, 2
        )
        if total_items
        else 0.0,
        "xml_protocol_defect_ids": xml_protocol_defect_ids,
        "xml_overlap_tech_ids": xml_overlap_tech_ids,
        "pure_llm_generative_defect_count": pure_llm_generative_defect_count,
        "pure_llm_generative_defect_pct": round(
            (pure_llm_generative_defect_count / denom) * 100.0, 2
        )
        if total_items
        else 0.0,
        "pure_llm_generative_defect_ids": pure_llm_generative_defect_ids,
        "failsafe_reverted_count": failsafe_count,
        "failsafe_reverted_pct": round((failsafe_count / denom) * 100.0, 2)
        if total_items
        else 0.0,
        "failsafe_item_ids": failsafe_item_ids,
        "total_source_tech_tokens": total_source_tech_tokens,
        "broken_tech_tokens_count": broken_tech_tokens_count,
        "corrupted_tech_tokens_count": corrupted_tech_tokens_count,
        "whitespace_drift_tokens_count": whitespace_drift_tokens_count,
        "category_counts": category_counts,
        "category_item_ids": category_item_ids,
        "classified_items": classified_items,
        "items_by_id": items_by_id,
    }


def build_affected_comparison(summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return every item where at least one report had a defect or fail-safe reversion."""
    if not summaries:
        return []

    ordered_ids: list[str] = [item["id"] for item in summaries[0]["classified_items"]]
    seen = set(ordered_ids)
    for summary in summaries[1:]:
        for item in summary["classified_items"]:
            if item["id"] not in seen:
                ordered_ids.append(item["id"])
                seen.add(item["id"])

    affected: list[dict[str, Any]] = []
    for item_id in ordered_ids:
        entries = [s["items_by_id"].get(item_id) for s in summaries]
        if any(e is not None and (e["is_defective"] or e["failsafe_reverted"]) for e in entries):
            first_valid = next(e for e in entries if e is not None)
            affected.append(
                {
                    "id": item_id,
                    "source": first_valid["source"],
                    "reference": first_valid["reference"],
                    "source_tech_tokens": first_valid["source_tech_tokens"],
                    "by_label": {
                        s["label"]: s["items_by_id"].get(item_id) for s in summaries
                    },
                }
            )
    return affected


def _status_badge(entry: dict[str, Any] | None) -> str:
    if entry is None:
        return "N/A"
    if entry["defects"]:
        return "RUSAK: " + ", ".join(entry["defects"])
    if entry["failsafe_reverted"]:
        return "FAIL-SAFE (batal terjemah, teks asli aman)"
    return "BERSIH & UTUH"


def format_cli_summary(
    summaries: list[dict[str, Any]],
    affected: list[dict[str, Any]],
) -> str:
    """Format compact CLI report comparing defect metrics across reports."""
    lines = ["=== Audit Perbandingan Kerusakan QA (Data Riil) ==="]
    for s in summaries:
        lines.append(
            f"[{s['label']}] total={s['total_items']} | "
            f"bersih_utuh={s['clean_translated_intact_count']} ({s['clean_translated_intact_pct']:.2f}%) | "
            f"rusak={s['defective_items_count']} ({s['defective_items_pct']:.2f}%) | "
            f"failsafe={s['failsafe_reverted_count']} ({s['failsafe_reverted_pct']:.2f}%) | "
            f"token_rusak={s['broken_tech_tokens_count']}/{s['total_source_tech_tokens']} | "
            f"chrF={s['mean_chrf']:.2f} | TTPR_tok={s['mean_technical_preservation_with_tokens']:.4f}"
        )
        non_zero = [
            f"{k}={s['category_counts'][k]} {s['category_item_ids'][k]}"
            for k, _ in DEFECT_CATEGORIES
            if s["category_counts"][k] > 0
        ]
        if non_zero:
            lines.append("  Rincian cacat: " + "; ".join(non_zero))
            lines.append(
                f"  Asal cacat   : xml_protocol={s['xml_protocol_only_defect_count']} "
                f"{s['xml_protocol_defect_ids']} | "
                f"pure_llm={s['pure_llm_generative_defect_count']} "
                f"{s['pure_llm_generative_defect_ids']}"
            )
            if s["xml_overlap_tech_ids"]:
                lines.append(
                    f"  Catatan overlap: {s['xml_overlap_tech_ids']} memicu bocor entitas XML dan token teknis rusak sekaligus."
                )
        elif s["failsafe_item_ids"]:
            lines.append(f"  Fail-safe ID : {s['failsafe_item_ids']}")

    if affected:
        lines.append("")
        lines.append(f"Kasus bermasalah / fail-safe ({len(affected)} segmen):")
        for row in affected:
            status_parts = [
                f"{s['label']}={_status_badge(row['by_label'][s['label']])}"
                for s in summaries
            ]
            lines.append(f"  - [{row['id']}] " + " | ".join(status_parts))
    return "\n".join(lines)


def render_markdown_report(
    summaries: list[dict[str, Any]],
    affected: list[dict[str, Any]],
) -> str:
    """Render quantitative + qualitative Markdown comparison report."""
    headers = ["Metrik / Kategori Cacat"] + [s["label"] for s in summaries]
    title_labels = " vs ".join(f"`{s['label']}`" for s in summaries)
    lines = [
        f"# Audit Perbandingan Kerusakan Hasil Terjemahan ({title_labels})",
        "",
        "## 1. Ringkasan Kuantitatif Kerusakan",
        "",
        "| " + " | ".join(headers) + " |",
        "|---|" + "|".join(["---:" for _ in summaries]) + "|",
    ]

    metric_rows: list[tuple[str, list[str]]] = [
        ("Total Segmen Uji", [str(s["total_items"]) for s in summaries]),
        (
            "Segmen Bersih & Utuh (Terterjemah, 0 Cacat)",
            [
                f"{s['clean_translated_intact_count']} ({s['clean_translated_intact_pct']:.2f}%)"
                for s in summaries
            ],
        ),
        (
            "Segmen Rusak (>= 1 Cacat Nyata)",
            [
                f"{s['defective_items_count']} ({s['defective_items_pct']:.2f}%)"
                for s in summaries
            ],
        ),
        (
            "Asal Cacat: Protokol Isolasi XML",
            [
                (
                    f"{s['xml_protocol_only_defect_count']} ({s['xml_protocol_only_defect_pct']:.2f}% — "
                    + ", ".join(s["xml_protocol_defect_ids"])
                    + ")"
                )
                if s["xml_protocol_defect_ids"]
                else f"{s['xml_protocol_only_defect_count']} ({s['xml_protocol_only_defect_pct']:.2f}%)"
                for s in summaries
            ],
        ),
        (
            "Asal Cacat: Generatif Murni LLM",
            [
                (
                    f"{s['pure_llm_generative_defect_count']} ({s['pure_llm_generative_defect_pct']:.2f}% — "
                    + ", ".join(s["pure_llm_generative_defect_ids"])
                    + ")"
                )
                if s["pure_llm_generative_defect_ids"]
                else f"{s['pure_llm_generative_defect_count']} ({s['pure_llm_generative_defect_pct']:.2f}%)"
                for s in summaries
            ],
        ),
        (
            "Segmen Fail-Safe Akhir (Ditolak QA, Dikembalikan ke Asli)",
            [
                f"{s['failsafe_reverted_count']} ({s['failsafe_reverted_pct']:.2f}%)"
                for s in summaries
            ],
        ),
        (
            "Total Token Teknis di Korpus",
            [str(s["total_source_tech_tokens"]) for s in summaries],
        ),
        (
            "Token Teknis Rusak / Drift",
            [str(s["broken_tech_tokens_count"]) for s in summaries],
        ),
        ("Mean chrF (0-100)", [f"{s['mean_chrf']:.2f}" for s in summaries]),
        ("Mean Token F1 (0-100)", [f"{s['mean_token_f1']:.2f}" for s in summaries]),
        (
            f"TTPR Semua {summaries[0]['total_items']} (0-1)"
            if summaries and len({s["total_items"] for s in summaries}) == 1
            else "TTPR Semua (0-1)",
            [f"{s['mean_technical_preservation']:.4f}" for s in summaries],
        ),
        (
            "TTPR Item Bertoken (0-1)",
            [
                f"{s['mean_technical_preservation_with_tokens']:.4f}"
                for s in summaries
            ],
        ),
        (
            "Penolakan Awal / Batch Fallback Calls",
            [f"{s['fallback_calls']} ({s['fallback_rate']:.2f}%)" for s in summaries],
        ),
    ]
    for cat_key, cat_label in DEFECT_CATEGORIES:
        vals = []
        for s in summaries:
            cnt = s["category_counts"][cat_key]
            ids = ", ".join(s["category_item_ids"][cat_key])
            vals.append(f"{cnt} ({ids})" if ids else str(cnt))
        metric_rows.append((f"Cacat: {cat_label}", vals))

    for name, vals in metric_rows:
        lines.append("| " + name + " | " + " | ".join(vals) + " |")

    overlap_ids = sorted(
        {item_id for s in summaries for item_id in s.get("xml_overlap_tech_ids", [])}
    )
    if overlap_ids:
        lines.extend(
            [
                "",
                (
                    f"_Catatan tumpang tindih kategori: {', '.join(f'`{i}`' for i in overlap_ids)} "
                    "memicu kategori bocor entitas XML sekaligus token teknis rusak akibat "
                    "nonaktifnya selective unescaping, sehingga jumlah kejadian per kategori dapat "
                    "melampaui jumlah segmen rusak unik._"
                ),
            ]
        )

    lines.extend(["", "## 2. Bukti Kasus Nyata per Segmen", ""])
    if not affected:
        lines.append("_Tidak ada segmen cacat atau fail-safe pada seluruh laporan._")
    else:
        for row in affected:
            lines.append(f"### `{row['id']}`")
            lines.append(f"- **Teks Sumber (EN):** {row['source']}")
            lines.append(f"- **Referensi Emas (ID):** {row['reference']}")
            for s in summaries:
                entry = row["by_label"][s["label"]]
                if entry is None:
                    lines.append(f"- **{s['label']}:** _N/A_")
                else:
                    lines.append(
                        f"- **{s['label']}** (`{_status_badge(entry)}`, "
                        f"`chrF={entry['chrf']:.2f}`, `TTPR={entry['technical_preservation']:.2f}`): "
                        f"{entry['hypothesis']}"
                    )
            lines.append("")

    return "\n".join(lines) + "\n"


def write_csv_report(path: Path, summaries: list[dict[str, Any]]) -> None:
    """Write summary defect comparison table as UTF-8 CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "label",
        "model",
        "qa_glossary_enabled",
        "total_items",
        "clean_translated_intact_count",
        "clean_translated_intact_pct",
        "defective_items_count",
        "defective_items_pct",
        "xml_protocol_only_defect_count",
        "xml_protocol_defect_ids",
        "pure_llm_generative_defect_count",
        "pure_llm_generative_defect_ids",
        "failsafe_reverted_count",
        "failsafe_reverted_pct",
        "total_source_tech_tokens",
        "broken_tech_tokens_count",
        "corrupted_tech_tokens_count",
        "whitespace_drift_tokens_count",
        "mean_chrf",
        "mean_token_f1",
        "mean_technical_preservation",
        "mean_technical_preservation_with_tokens",
        "fallback_calls",
        "fallback_rate",
        *(key for key, _ in DEFECT_CATEGORIES),
        "source_path",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for s in summaries:
            row = {k: s.get(k) for k in fieldnames if k not in s["category_counts"]}
            row["xml_protocol_defect_ids"] = ";".join(
                s.get("xml_protocol_defect_ids", [])
            )
            row["pure_llm_generative_defect_ids"] = ";".join(
                s.get("pure_llm_generative_defect_ids", [])
            )
            for key, _ in DEFECT_CATEGORIES:
                row[key] = s["category_counts"][key]
            writer.writerow(row)



def collect_pytest_counts(tests_dir: Path | None = None) -> dict[str, int]:
    """Collect exact test case counts per pytest file under server/tests."""
    target_dir = tests_dir or (SERVER_DIR / "tests")
    if not target_dir.exists():
        return {}
    venv_pytest = SERVER_DIR / "venv" / "Scripts" / "pytest.exe"
    cmd = (
        [str(venv_pytest), str(target_dir), "--collect-only", "-q"]
        if venv_pytest.exists()
        else [sys.executable, "-m", "pytest", str(target_dir), "--collect-only", "-q"]
    )
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except Exception:
        return {}
    if proc.returncode != 0:
        return {}

    counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        stripped = line.strip()
        if ".py::" not in stripped:
            continue
        file_part = stripped.split("::", 1)[0].strip()
        fname = Path(file_part).name
        counts[fname] = counts.get(fname, 0) + 1
    return counts


_VITEST_CASE_RE = re.compile(r"\b(?:it|test)\s*\(")


def collect_vitest_counts(extension_tests_dir: Path | None = None) -> dict[str, int]:
    """Collect test case counts per *.test.ts file under extension/tests."""
    target_dir = extension_tests_dir or (REPO_ROOT / "extension" / "tests")
    if not target_dir.exists():
        return {}
    counts: dict[str, int] = {}
    for test_file in sorted(target_dir.glob("*.test.ts")):
        try:
            text = test_file.read_text(encoding="utf-8")
        except OSError:
            continue
        counts[test_file.name] = len(_VITEST_CASE_RE.findall(text))
    return counts


def _build_table5_note(
    item_id: str,
    off_entry: dict[str, Any],
    on_entry: dict[str, Any],
    off_label: str = "QA-Off",
    on_label: str = "QA-On",
) -> tuple[str, str]:
    off_tp = off_entry["technical_preservation"]
    on_tp = on_entry["technical_preservation"]
    status_str = f"{off_label} {off_tp:.2f} -> {on_label} {on_tp:.2f}"
    if on_tp == 1.0 and off_tp == 1.0 and on_entry["is_clean_translated_intact"]:
        status_str = f"Utuh 100% ({off_label} & {on_label})"

    notes: list[str] = []
    if off_entry["xml_entity_or_tag_leak"] and not on_entry["xml_entity_or_tag_leak"]:
        if off_entry["tech_token_corrupted"]:
            bad = ", ".join(off_entry["corrupted_tokens"])
            notes.append(
                f"S1-A ({off_label}) membocorkan entitas XML (&lt;/&gt;) yang merusak token ({bad}); "
                f"S1-B ({on_label}) memulihkan tag generik/placeholder <...> utuh via sanitasi XML."
            )
        else:
            notes.append(
                f"S1-A ({off_label}) membocorkan entitas XML (&lt;/&gt;); "
                f"S1-B ({on_label}) memulihkan tag <...> utuh via sanitasi XML."
            )
    elif off_entry["tech_token_corrupted"]:
        bad = ", ".join(off_entry["corrupted_tokens"])
        if on_entry["is_clean_translated_intact"]:
            notes.append(
                f"S1-A ({off_label}) merusak token ({bad}); "
                f"S1-B ({on_label}) menyelamatkannya via fallback masking {{{{CODE_n}}}} dan tetap terterjemah bersih."
            )
        elif on_entry["failsafe_reverted"]:
            notes.append(
                f"S1-A ({off_label}) merusak token ({bad}); QA menolak keluaran cacat dan mengembalikan teks asli (fail-safe)."
            )
    if off_entry["tech_token_whitespace_drift"]:
        bad = ", ".join(off_entry["whitespace_drift_tokens"])
        if on_entry["is_clean_translated_intact"]:
            notes.append(
                f"S1-A ({off_label}) mengubah spasi operator di {bad}; "
                f"S1-B ({on_label}) memulihkan penulisan sumber persis tanpa membuang terjemahan."
            )
        elif on_entry["failsafe_reverted"]:
            notes.append(
                f"S1-A ({off_label}) mengubah spasi operator di {bad}; QA mendeteksi drift dan menerapkan fail-safe."
            )
    if not notes:
        if on_entry["is_clean_translated_intact"]:
            toks = ", ".join(on_entry["source_tech_tokens"])
            notes.append(
                f"Seluruh token teknis ({toks}) terjaga utuh dengan terjemahan bahasa Indonesia natural."
            )
        else:
            notes.append(
                f"Status {off_label}: {_status_badge(off_entry)}; {on_label}: {_status_badge(on_entry)}."
            )
    return status_str, " ".join(notes)


def collect_glossary_replay_reports(
    dataset_path: Path | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Run controlled offline G-Off and G-On replay on glossary_stress.jsonl."""
    target_ds = dataset_path or (REPO_ROOT / "dataset" / "eval" / "glossary_stress.jsonl")
    if not target_ds.exists():
        return None, None
    venv_py = SERVER_DIR / "venv" / "Scripts" / "python.exe"
    py_exe = str(venv_py) if venv_py.exists() else sys.executable

    def _run_one(no_glossary: bool) -> dict[str, Any] | None:
        code = (
            "import json, sys; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "from run_eval import run_offline_eval; "
            f"r = run_offline_eval(dataset_path={str(target_ds)!r}, disable_glossary={no_glossary!r}); "
            "r.pop('items', None); r.pop('glossary_changed_items', None); r.pop('rejected_items', None); "
            "print(json.dumps(r, ensure_ascii=False))"
        )
        try:
            proc = subprocess.run(
                [py_exe, "-c", code],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:
            return None
        return None

    return _run_one(True), _run_one(False)


def _format_fallback_failsafe_cell(rpt: dict[str, Any] | None) -> str:
    if not rpt:
        return "—"
    rep = rpt.get("repeated_stats")

    def _stat_or(key: str, default: float) -> float:
        if isinstance(rep, dict):
            entry = rep.get(key)
            if isinstance(entry, dict) and entry.get("mean") is not None:
                return float(entry["mean"])
        return float(rpt.get(key, default))

    fb = _stat_or("fallback_rate", 0.0)
    fs = _stat_or("final_failsafe_rate", float(rpt.get("qa_rejection_rate", 0.0)))
    return f"{fb:.2f}% / {fs:.2f}%"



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


if __name__ == "__main__":
    raise SystemExit(main())
