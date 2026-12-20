"""Sheet builder for Tabel7_Kualitatif."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _copy_cell_style,
    _estimate_row_height,
    _style_sheet_banner,
)


def build_tabel7_qualitative_sheet(ctx: Any) -> None:
    """Populate/refresh Tabel7_Kualitatif."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Tabel5_Kualitatif" in wb.sheetnames:
        ws5 = wb["Tabel5_Kualitatif"]
        ws5.title = "Tabel7_Kualitatif"
    elif "Tabel7_Kualitatif" not in wb.sheetnames:
        wb.create_sheet(title="Tabel7_Kualitatif")
    ws7 = wb["Tabel7_Kualitatif"]
    t7_widths = [10, 26, 40, 40, 38, 38, 22, 36]
    for c_idx, w in enumerate(t7_widths, start=1):
        ws7.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws7,
        8,
        "Tabel 7 — Perbandingan Kualitatif Kerapihan Hasil & Pelestarian Token Teknis (Sampel eval.jsonl)",
        (
            f"Sampel nyata dokumentasi resmi dari dataset/eval/eval.jsonl, s1_off_t0.json ({ctx.off_label}), "
            f"dan s1_mask_t0.json ({ctx.on_label})."
        ),
        sum(t7_widths),
        th,
    )
    ws7["E4"] = f"Keluaran S1-A ({ctx.off_label})"
    ws7["F4"] = f"Keluaran S1-B (MarsTranslator {ctx.on_label})"

    sample_ids = list(ctx.table5_default_ids)
    for extra_id in ("eval-54", "eval-395"):
        if (
            extra_id not in sample_ids
            and extra_id in ctx.off_summary.get("items_by_id", {})
            and extra_id in ctx.on_summary.get("items_by_id", {})
        ):
            sample_ids.append(extra_id)
    for item in ctx.affected:
        if item["id"] not in sample_ids and len(sample_ids) < 9:
            sample_ids.append(item["id"])

    template_styles = [ws7.cell(row=5, column=c) for c in range(1, 9)]
    if ws7.max_row >= 5:
        ws7.delete_rows(5, ws7.max_row - 4)

    row_cursor = 5
    for item_id in sample_ids:
        off_e = ctx.off_summary["items_by_id"].get(item_id)
        on_e = ctx.on_summary["items_by_id"].get(item_id)
        if off_e is None or on_e is None:
            continue
        tokens_str = ", ".join(on_e["source_tech_tokens"]) or "-"
        status_str, note_str = ctx.build_table5_note(
            item_id, off_e, on_e, off_label=ctx.off_label, on_label=ctx.on_label
        )
        row_values = [
            item_id,
            tokens_str,
            on_e["source"],
            on_e["reference"],
            off_e["hypothesis"],
            on_e["hypothesis"],
            status_str,
            note_str,
        ]
        row_fill = th.alt_fill if (row_cursor % 2 == 1) else th.white_fill
        for col_idx, val in enumerate(row_values, start=1):
            dst = ws7.cell(row=row_cursor, column=col_idx)
            _copy_cell_style(template_styles[col_idx - 1], dst)
            dst.value = val
            dst.fill = row_fill
            dst.alignment = Alignment(
                wrap_text=True,
                vertical="top",
                horizontal="center" if col_idx in (1, 7) else "left",
            )
        ws7.row_dimensions[row_cursor].height = _estimate_row_height(
            list(zip(row_values, t7_widths)), min_h=54.0, max_h=165.0
        )
        row_cursor += 1
    _apply_sheet_chrome(ws7, "A5", "2563EB")
