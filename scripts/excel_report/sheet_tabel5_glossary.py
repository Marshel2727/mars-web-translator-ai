"""Sheet builder for Tabel5_Ablasi_Glosarium."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _style_sheet_banner,
    _style_table_header_row,
)


def build_tabel5_glossary_sheet(ctx: Any) -> None:
    """Create/refresh Tabel5_Ablasi_Glosarium."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Tabel5_Ablasi_Glosarium" in wb.sheetnames:
        del wb["Tabel5_Ablasi_Glosarium"]
    ws_glos = wb.create_sheet(title="Tabel5_Ablasi_Glosarium")
    g_widths = [36, 20, 22, 13, 14, 12, 20, 38]
    for c_idx, w in enumerate(g_widths, start=1):
        ws_glos.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_glos,
        8,
        f"Tabel 5 — Evaluasi Ablasi Lapisan Glosarium (G-Off vs G-On pada glossary_stress.jsonl, N = {ctx.n_glossary_rules})",
        (
            f"Blok A: Uji deterministik terkendali (controlled replay {ctx.n_glossary_rules} pola salah terjemah). "
            "Blok B: Uji live end-to-end (mars-translator-gemma4:latest, T=0.0, top_p=1.0, warmup=1)."
        ),
        sum(g_widths),
        th,
    )

    g_headers = [
        "Konfigurasi Uji",
        f"Aktivasi Aturan (/{ctx.n_glossary_rules})",
        "Akurasi Istilah Target (%)",
        "chrF (0–100)",
        "Token F1 (0–100)",
        "TTPR (0–1)",
        "Cacat / Regresi Token",
        "Sumber / Mode",
    ]
    g_headers_live = list(g_headers)
    g_headers_live[1] = f"Aktivasi Aturan (/{ctx.n_live_glossary_rules})"

    def _glossary_row(label: str, rpt: dict[str, Any] | None, src_note: str) -> list[Any]:
        if rpt is None:
            return [label, "—", "—", "—", "—", "—", "—", src_note]
        total_t = int(rpt.get("target_term_total", rpt.get("total_items", ctx.n_glossary_rules)))
        hits = int(rpt.get("glossary_changed_count", 0))
        acc_pct = round(float(rpt.get("target_term_accuracy_pct", 0.0)), 2)
        return [
            label,
            f"{hits}/{total_t}",
            acc_pct,
            round(float(rpt.get("mean_chrf", 0.0)), 2),
            round(float(rpt.get("mean_token_f1", 0.0)), 2),
            round(float(rpt.get("mean_technical_preservation", 1.0)), 4),
            int(rpt.get("token_regression_count", 0)),
            src_note,
        ]

    r_g = 4
    ws_glos.cell(
        row=r_g,
        column=1,
        value=f"BLOK A — Uji Deterministik Terkendali (Controlled Replay, {ctx.n_glossary_rules} Pola Kesalahan)",
    ).font = th.section_font
    ws_glos.row_dimensions[r_g].height = 22
    r_g += 1
    _style_table_header_row(ws_glos, r_g, g_headers, th.header_font, th.navy_fill, th.thin_border, center_cols={2, 3, 4, 5, 6, 7})
    r_g += 1

    r_a_off = r_g
    r_a_on = r_g + 1
    r_a_delta = r_g + 2
    a_off_hits = int(ctx.glossary_replay_off.get("glossary_changed_count", 0)) if ctx.glossary_replay_off else None
    a_on_hits = int(ctx.glossary_replay_on.get("glossary_changed_count", 0)) if ctx.glossary_replay_on else None
    a_delta_hits = f"+{a_on_hits - a_off_hits}" if (a_off_hits is not None and a_on_hits is not None) else "—"
    blok_a_rows = [
        _glossary_row(f"G-Off ({ctx.on_label} tanpa Glosarium)", ctx.glossary_replay_off, "offline --no-glossary"),
        _glossary_row(f"G-On ({ctx.on_label} + {ctx.n_glossary_rules} Aturan Glosarium)", ctx.glossary_replay_on, "offline (default)"),
        [
            "Delta (G-On − G-Off)",
            a_delta_hits,
            f'=IF(AND(ISNUMBER(C{r_a_on}),ISNUMBER(C{r_a_off})),C{r_a_on}-C{r_a_off},"—")',
            f'=IF(AND(ISNUMBER(D{r_a_on}),ISNUMBER(D{r_a_off})),D{r_a_on}-D{r_a_off},"—")',
            f'=IF(AND(ISNUMBER(E{r_a_on}),ISNUMBER(E{r_a_off})),E{r_a_on}-E{r_a_off},"—")',
            f'=IF(AND(ISNUMBER(F{r_a_on}),ISNUMBER(F{r_a_off})),F{r_a_on}-F{r_a_off},"—")',
            f'=IF(AND(ISNUMBER(G{r_a_on}),ISNUMBER(G{r_a_off})),G{r_a_on}-G{r_a_off},"—")',
            "(Dihitung otomatis)",
        ],
    ]
    g_fmts = {3: "0.00", 4: "0.00", 5: "0.00", 6: "0.0000", 7: "0"}
    for offset, row_vals in enumerate(blok_a_rows):
        curr_r = r_a_off + offset
        is_delta = offset == 2
        row_fill = th.blue_soft_fill if is_delta else (th.alt_fill if offset % 2 == 0 else th.white_fill)
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_glos.cell(row=curr_r, column=c_idx, value=val)
            cell.font = th.bold_font if is_delta else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="left" if c_idx in (1, 8) else "center",
                vertical="center",
                wrap_text=True,
            )
            if c_idx in g_fmts:
                fmt = g_fmts[c_idx]
                if is_delta and fmt in ("0.00", "0.0000"):
                    cell.number_format = f"+{fmt};-{fmt};{fmt}"
                elif is_delta and fmt == "0":
                    cell.number_format = "+0;-0;0"
                else:
                    cell.number_format = fmt
        ws_glos.row_dimensions[curr_r].height = _estimate_row_height(
            list(zip(row_vals, g_widths)), min_h=24.0, max_h=60.0
        )

    r_g = r_a_delta + 2
    ws_glos.cell(row=r_g, column=1, value="BLOK B — Uji Live End-to-End (mars-translator-gemma4:latest, T = 0.0)").font = th.section_font
    ws_glos.row_dimensions[r_g].height = 22
    r_g += 1
    _style_table_header_row(ws_glos, r_g, g_headers_live, th.header_font, th.navy_fill, th.thin_border, center_cols={2, 3, 4, 5, 6, 7})
    r_g += 1

    r_b_off = r_g
    r_b_on = r_g + 1
    b_off_hits = int(ctx.glossary_live_off.get("glossary_changed_count", 0)) if ctx.glossary_live_off else None
    b_on_hits = int(ctx.glossary_live_on.get("glossary_changed_count", 0)) if ctx.glossary_live_on else None
    b_delta_hits = f"{b_on_hits - b_off_hits:+d}" if (b_off_hits is not None and b_on_hits is not None) else "—"
    has_live_both = ctx.glossary_live_off is not None and ctx.glossary_live_on is not None
    blok_b_rows = [
        _glossary_row("G-Off (Live tanpa Glosarium)", ctx.glossary_live_off, "Artikel/eval_results/glossary_live_off.json"),
        _glossary_row(f"G-On (Live + {ctx.n_live_glossary_rules} Aturan Glosarium)", ctx.glossary_live_on, "Artikel/eval_results/glossary_live_on.json"),
        [
            "Delta (G-On − G-Off)",
            b_delta_hits,
            f'=IF(AND(ISNUMBER(C{r_b_on}),ISNUMBER(C{r_b_off})),C{r_b_on}-C{r_b_off},"—")' if has_live_both else "—",
            f'=IF(AND(ISNUMBER(D{r_b_on}),ISNUMBER(D{r_b_off})),D{r_b_on}-D{r_b_off},"—")' if has_live_both else "—",
            f'=IF(AND(ISNUMBER(E{r_b_on}),ISNUMBER(E{r_b_off})),E{r_b_on}-E{r_b_off},"—")' if has_live_both else "—",
            f'=IF(AND(ISNUMBER(F{r_b_on}),ISNUMBER(F{r_b_off})),F{r_b_on}-F{r_b_off},"—")' if has_live_both else "—",
            f'=IF(AND(ISNUMBER(G{r_b_on}),ISNUMBER(G{r_b_off})),G{r_b_on}-G{r_b_off},"—")' if has_live_both else "—",
            "(Dihitung otomatis)" if has_live_both else "Ollama tidak aktif saat update",
        ],
    ]
    for offset, row_vals in enumerate(blok_b_rows):
        curr_r = r_b_off + offset
        is_delta = offset == 2
        row_fill = th.blue_soft_fill if is_delta else (th.alt_fill if offset % 2 == 0 else th.white_fill)
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws_glos.cell(row=curr_r, column=c_idx, value=val)
            cell.font = th.bold_font if is_delta else th.body_font
            cell.fill = row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="left" if c_idx in (1, 8) else "center",
                vertical="center",
                wrap_text=True,
            )
            if c_idx in g_fmts and (isinstance(val, (int, float)) or (isinstance(val, str) and val.startswith("="))):
                fmt = g_fmts[c_idx]
                if is_delta and fmt in ("0.00", "0.0000"):
                    cell.number_format = f"+{fmt};-{fmt};{fmt}"
                elif is_delta and fmt == "0":
                    cell.number_format = "+0;-0;0"
                else:
                    cell.number_format = fmt
        ws_glos.row_dimensions[curr_r].height = _estimate_row_height(
            list(zip(row_vals, g_widths)), min_h=24.0, max_h=60.0
        )

    _apply_sheet_chrome(ws_glos, "A6", "2563EB")
