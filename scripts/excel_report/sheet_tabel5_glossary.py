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

    s2_stats = getattr(ctx, "sinta2_stats", None)
    if isinstance(s2_stats, dict):
        # BLOK C — Negative Guards (N = 200, 11 kategori)
        ng = s2_stats.get("glossary_negative_guards") or {}
        if ng:
            r_g = r_b_off + 4
            n_ng = int(ng.get("total_items", 0))
            per_cat = ng.get("per_category") or {}
            pt = ng.get("processing_time_ms") or {}
            ws_glos.cell(
                row=r_g,
                column=1,
                value=f"BLOK C — Evaluasi Negative Guards (N = {n_ng}, {len(per_cat)} Kategori)",
            ).font = th.section_font
            ws_glos.row_dimensions[r_g].height = 22
            r_g += 1
            ng_headers = [
                "Kategori / Ringkasan",
                "Jumlah Item",
                "True Negative",
                "False Positive",
                "FPR (%)",
                "Specificity (%)",
                "Waktu Proses",
                "Sumber / Keterangan",
            ]
            _style_table_header_row(
                ws_glos, r_g, ng_headers, th.header_font, th.navy_fill, th.thin_border,
                center_cols={2, 3, 4, 5, 6, 7},
            )
            r_g += 1

            fp_cnt = int(ng.get("false_positive_count", 0))
            tn_cnt = int(ng.get("true_negative_count", 0))
            fpr_pct = float(ng.get("false_positive_rate_pct", 0.0))
            spec_pct = float(ng.get("specificity_pct", 100.0))
            summary_ng_row = [
                f"TOTAL Negative Guards ({len(per_cat)} kategori)",
                n_ng,
                tn_cnt,
                fp_cnt,
                round(fpr_pct, 2),
                round(spec_pct, 2),
                f"mean {float(pt.get('mean_ms', 0.0)):.4f} ms",
                (
                    f"p50={float(pt.get('p50_ms', 0.0)):.4f} ms | "
                    f"p95={float(pt.get('p95_ms', 0.0)):.4f} ms | "
                    f"total={float(pt.get('total_ms', 0.0)):.2f} ms ({ng.get('dataset', 'glossary_negative_guards.jsonl')})"
                ),
            ]
            ng_fmts = {2: "0", 3: "0", 4: "0", 5: "0.00", 6: "0.00"}
            for c_idx, val in enumerate(summary_ng_row, start=1):
                cell = ws_glos.cell(row=r_g, column=c_idx, value=val)
                cell.font = th.bold_font
                cell.fill = th.green_soft_fill if fp_cnt == 0 and c_idx in (4, 5, 6) else th.blue_soft_fill
                cell.border = th.thin_border
                cell.alignment = Alignment(
                    horizontal="left" if c_idx in (1, 8) else "center",
                    vertical="center",
                    wrap_text=True,
                )
                if c_idx in ng_fmts and isinstance(val, (int, float)):
                    cell.number_format = ng_fmts[c_idx]
            ws_glos.row_dimensions[r_g].height = _estimate_row_height(
                list(zip(summary_ng_row, g_widths)), min_h=26.0, max_h=60.0
            )
            r_g += 1

            for idx_cat, (cat_name, cat_info) in enumerate(sorted(per_cat.items())):
                if not isinstance(cat_info, dict):
                    continue
                c_tot = int(cat_info.get("total", 0))
                c_tn = int(cat_info.get("true_negatives", 0))
                c_fp = int(cat_info.get("false_positives", 0))
                c_fpr = round(float(cat_info.get("fpr_pct", 0.0)), 2)
                c_spec = round(float(cat_info.get("specificity_pct", 100.0)), 2)
                row_vals = [cat_name, c_tot, c_tn, c_fp, c_fpr, c_spec, "—", "0 FP (guard aktif)" if c_fp == 0 else f"{c_fp} FP"]
                row_fill = th.alt_fill if idx_cat % 2 == 0 else th.white_fill
                for c_idx, val in enumerate(row_vals, start=1):
                    cell = ws_glos.cell(row=r_g, column=c_idx, value=val)
                    cell.font = th.body_font
                    cell.fill = row_fill
                    cell.border = th.thin_border
                    cell.alignment = Alignment(
                        horizontal="left" if c_idx in (1, 8) else "center",
                        vertical="center",
                        wrap_text=True,
                    )
                    if c_idx in ng_fmts and isinstance(val, (int, float)):
                        cell.number_format = ng_fmts[c_idx]
                ws_glos.row_dimensions[r_g].height = 22
                r_g += 1

        # BLOK D — Audit 14 Item Tersisa Uji Live (G-On 201/215)
        gla = s2_stats.get("glossary_live_missed_analysis") or {}
        if gla:
            r_g += 1
            exact_on = int(gla.get("exact_match_on", 0))
            total_gl = int(gla.get("total_items", ctx.n_live_glossary_rules))
            ci_on = int(gla.get("case_insensitive_match_on", 0))
            ci_pct = float(gla.get("case_insensitive_match_on_pct", 0.0))
            missed_cnt = int(gla.get("missed_count", 0))
            ws_glos.cell(
                row=r_g,
                column=1,
                value=f"BLOK D — Audit {missed_cnt} Item Tersisa Uji Live (G-On {exact_on}/{total_gl}; Case-Insensitive {ci_on}/{total_gl} = {ci_pct:.2f}%)",
            ).font = th.section_font
            ws_glos.row_dimensions[r_g].height = 22
            r_g += 1
            d_headers = [
                "Kategori / Metrik Audit",
                "Jumlah",
                "Cakupan Kumulatif",
                "Ref Mean (char)",
                "Hyp Mean (char)",
                "Selisih (char)",
                "Dampak Mutu",
                "Penjelasan",
            ]
            _style_table_header_row(
                ws_glos, r_g, d_headers, th.header_font, th.navy_fill, th.thin_border,
                center_cols={2, 3, 4, 5, 6, 7},
            )
            r_g += 1

            mcc = gla.get("missed_category_counts") or {}
            c_case = int(mcc.get("case_only_mismatch", 0))
            c_inv = int(mcc.get("word_order_inversion", 0))
            c_kbbi = int(mcc.get("kbbi_orthographic_variant", 0))
            c_para = int(mcc.get("valid_indonesian_paraphrase_or_affixation", 0))
            c_gap = gla.get("chrf_gap_explanation") or {}
            ref_len = float(c_gap.get("glossary_stress_mean_ref_chars", 0.0))
            hyp_len = float(c_gap.get("glossary_stress_mean_hyp_chars", 0.0))
            diff_len = round(ref_len - hyp_len, 2)

            d_rows = [
                ("Case-only mismatch (beda kapitalisasi)", c_case, f"{exact_on + c_case}/{total_gl} ({(exact_on + c_case)/total_gl*100:.2f}%)" if total_gl else "—", "—", "—", "—", "Kosmetik", "Istilah benar secara makna/token; hanya beda huruf kapital (mis. lowercase vs Title Case)."),
                ("Inversi urutan kata", c_inv, f"{c_inv} item", "—", "—", "—", "Setara makna", "Struktur frasa Bahasa Indonesia membalik urutan kata target."),
                ("Varian ortografis KBBI", c_kbbi, f"{c_kbbi} item", "—", "—", "—", "Setara KBBI", "Bentuk ejaan alternatif yang diakui KBBI."),
                ("Parafrasa / afiksasi Indonesia valid", c_para, f"{c_para} item", "—", "—", "—", "Valid", "Terjemahan berimbuhan atau parafrasa idiomatis Bahasa Indonesia yang benar."),
                ("Selisih panjang referensi template vs hipotesis", f"{missed_cnt} missed total", f"Exact {exact_on}/{total_gl} | CI {ci_on}/{total_gl}", round(ref_len, 2), round(hyp_len, 2), diff_len, "Menjelaskan chrF", "Referensi glossary_stress.jsonl adalah template sintetik, bukan terjemahan manusia langsung; memicu selisih panjang & menurunkan chrF."),
            ]
            for idx_d, r_vals in enumerate(d_rows):
                is_len_row = idx_d == 4
                row_fill = th.blue_soft_fill if is_len_row else (th.alt_fill if idx_d % 2 == 0 else th.white_fill)
                for c_idx, val in enumerate(r_vals, start=1):
                    cell = ws_glos.cell(row=r_g, column=c_idx, value=val)
                    cell.font = th.bold_font if (is_len_row or c_idx == 1) else th.body_font
                    cell.fill = row_fill
                    cell.border = th.thin_border
                    cell.alignment = Alignment(
                        horizontal="left" if c_idx in (1, 8) else "center",
                        vertical="center",
                        wrap_text=True,
                    )
                    if is_len_row and c_idx in (4, 5, 6) and isinstance(val, (int, float)):
                        cell.number_format = "0.00"
                ws_glos.row_dimensions[r_g].height = _estimate_row_height(
                    list(zip(r_vals, g_widths)), min_h=26.0, max_h=70.0
                )
                r_g += 1

    _apply_sheet_chrome(ws_glos, "A6", "2563EB")
