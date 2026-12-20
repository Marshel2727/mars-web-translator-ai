"""Sheet builder for Tabel3_Mutu_dan_Model."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _style_sheet_banner,
    _style_table_header_row,
)


def build_tabel3_sheet(ctx: Any) -> None:
    """Create/refresh Tabel3_Mutu_dan_Model."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Tabel3_Mutu_dan_Model" in wb.sheetnames:
        del wb["Tabel3_Mutu_dan_Model"]
    ws3 = wb.create_sheet(title="Tabel3_Mutu_dan_Model")
    t3_widths = [8, 46, 22, 8, 13, 14, 18, 20, 22, 12, 18, 10, 34, 18, 18, 18]
    for c_idx, w in enumerate(t3_widths, start=1):
        ws3.column_dimensions[get_column_letter(c_idx)].width = w
    seed = ctx.on_report.get("shuffle_seed")
    seed_note = f", shuffle_seed={seed}" if seed is not None else ""
    _style_sheet_banner(
        ws3,
        16,
        "Tabel 3 — Evaluasi Mutu Terjemahan, Pelestarian Token Teknis, dan Pemakaian VRAM (Skenario 1 & 2)",
        (
            f"Korpus: dataset/eval/eval.jsonl (N={ctx.total_items} pasang dokumentasi resmi; {ctx.tok_items} item bertoken teknis). "
            f"Baris S1-A dan S1-B terisi dari protokol terkunci (T=0.0, top_p=1.0, warmup=1, n=3{seed_note}); baris Delta terhitung otomatis."
        ),
        sum(t3_widths),
        th,
    )

    t3_headers = [
        "Kode",
        "Model / Konfigurasi",
        "Mode QA",
        "N Uji",
        "chrF (0–100)",
        "Token F1 (0–100)",
        f"TTPR Semua {ctx.total_items} (0–1)",
        f"TTPR {ctx.tok_items} Bertoken (0–1)",
        "Fallback / Fail-Safe (%)",
        "Prompt Leak",
        "VRAM size_vram (MB)",
        "GPU (%)",
        "File JSON Sumber",
        "Peak VRAM nv-smi (MB)",
        "Delta Model VRAM (MB)",
        "Util Peak (% Total VRAM)",
    ]
    _style_table_header_row(
        ws3, 4, t3_headers, th.header_font, th.navy_fill, th.thin_border,
        center_cols={1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16},
    )

    def _t3_row_vals(
        code: str, desc: str, mode_lbl: str, rpt: dict[str, Any] | None, src_file: str
    ) -> list[Any]:
        if rpt is None:
            return [code, desc, mode_lbl, ctx.total_items, None, None, None, None, None, None, None, None, src_file, None, None, None]
        vram = rpt.get("gpu_vram_mb")
        nv_peak = rpt.get("nvidia_vram_peak_mb")
        nv_delta = rpt.get("nvidia_vram_delta_peak_mb")
        nv_pct = rpt.get("gpu_vram_util_peak_pct")
        return [
            code,
            desc,
            mode_lbl,
            int(rpt.get("total_items", ctx.total_items)),
            round(ctx.rpt_val(rpt, "mean_chrf", 0.0), 2),
            round(ctx.rpt_val(rpt, "mean_token_f1", 0.0), 2),
            round(ctx.rpt_val(rpt, "mean_technical_preservation", 1.0), 4),
            round(ctx.rpt_val(rpt, "mean_technical_preservation_with_tokens", 1.0), 4),
            ctx.format_fallback_failsafe_cell(rpt),
            int(rpt.get("prompt_leak_count", 0)),
            round(float(vram), 1) if vram is not None else None,
            int(rpt.get("gpu_percent", 0)),
            src_file,
            round(float(nv_peak), 1) if nv_peak is not None else None,
            round(float(nv_delta), 1) if nv_delta is not None else None,
            round(float(nv_pct), 1) if nv_pct is not None else None,
        ]

    off_fb = ctx.rpt_val(ctx.off_report, "fallback_rate", 0.0)
    off_fs = ctx.rpt_val(
        ctx.off_report,
        "final_failsafe_rate",
        float(ctx.off_report.get("qa_rejection_rate", 0.0)),
    )
    on_fb = ctx.rpt_val(ctx.on_report, "fallback_rate", 0.0)
    on_fs = ctx.rpt_val(
        ctx.on_report,
        "final_failsafe_rate",
        float(ctx.on_report.get("qa_rejection_rate", 0.0)),
    )
    delta_fb_fs = f"{on_fb - off_fb:+.2f} / {on_fs - off_fs:+.2f} pp"

    t3_rows: list[tuple[list[Any], bool]] = [
        (
            _t3_row_vals(
                "S1-A",
                f"mars-translator-gemma4:latest ({ctx.off_label} — tanpa sanitasi/QA/glosarium)",
                f"{ctx.off_label} (--qa-mode off)",
                ctx.off_report,
                "Artikel/eval_results/s1_off_t0.json",
            ),
            False,
        ),
        (
            _t3_row_vals(
                "S1-B",
                f"mars-translator-gemma4:latest (MarsTranslator Penuh — {ctx.on_label})",
                f"{ctx.on_label} (--qa-mode mask)",
                ctx.on_report,
                "Artikel/eval_results/s1_mask_t0.json",
            ),
            False,
        ),
        (
            [
                "Delta",
                "Selisih Kontribusi QA + Sanitasi + Masking (S1-B − S1-A)",
                f"{ctx.on_label} vs {ctx.off_label}",
                0,
                '=IF(AND(ISNUMBER(E6),ISNUMBER(E5)),E6-E5,"")',
                '=IF(AND(ISNUMBER(F6),ISNUMBER(F5)),F6-F5,"")',
                '=IF(AND(ISNUMBER(G6),ISNUMBER(G5)),G6-G5,"")',
                '=IF(AND(ISNUMBER(H6),ISNUMBER(H5)),H6-H5,"")',
                delta_fb_fs,
                '=IF(AND(ISNUMBER(J6),ISNUMBER(J5)),J6-J5,"")',
                '=IF(AND(ISNUMBER(K6),ISNUMBER(K5)),K6-K5,"")',
                '=IF(AND(ISNUMBER(L6),ISNUMBER(L5)),L6-L5,"")',
                "(Dihitung otomatis)",
                '=IF(AND(ISNUMBER(N6),ISNUMBER(N5)),N6-N5,"")',
                '=IF(AND(ISNUMBER(O6),ISNUMBER(O5)),O6-O5,"")',
                '=IF(AND(ISNUMBER(P6),ISNUMBER(P5)),P6-P5,"")',
            ],
            False,
        ),
        (
            _t3_row_vals(
                "S2-A",
                "mars-translator-gemma4:latest (gemma4:e4b-it-qat, 4B QAT)ᵃ",
                f"{ctx.on_label} (ON)",
                ctx.on_report,
                "Artikel/eval_results/s1_mask_t0.json",
            ),
            False,
        ),
        *[
            (_t3_row_vals(code, desc, f"{ctx.on_label} (ON)", ctx.s2_reports[code], src_p), ctx.s2_reports[code] is None)
            for code, desc, src_p in ctx.s2_specs
        ],
    ]

    t3_fmts = {5: "0.00", 6: "0.00", 7: "0.0000", 8: "0.0000", 10: "0", 11: "#,##0.0", 12: "0", 14: "#,##0.0", 15: "#,##0.0", 16: "0.0"}
    for idx_r, (vals, is_todo) in enumerate(t3_rows, start=5):
        is_delta = vals[0] == "Delta"
        row_fill = th.blue_soft_fill if is_delta else (th.alt_fill if idx_r % 2 == 1 else th.white_fill)
        for c_idx, val in enumerate(vals, start=1):
            cell = ws3.cell(row=idx_r, column=c_idx, value=val)
            cell.font = th.bold_font if (is_delta or c_idx == 1) else th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and (5 <= c_idx <= 12 or 14 <= c_idx <= 16)) else row_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                horizontal="left" if c_idx in (2, 13) else "center",
                vertical="center",
                wrap_text=True,
            )
            if c_idx in t3_fmts:
                fmt = t3_fmts[c_idx]
                if is_delta and fmt in ("0.00", "0.0000", "0.0", "#,##0.0"):
                    cell.number_format = f"+{fmt};-{fmt};{fmt}"
                elif is_delta and fmt == "0":
                    cell.number_format = "+0;-0;0"
                else:
                    cell.number_format = fmt
        ws3.row_dimensions[idx_r].height = _estimate_row_height(
            list(zip(vals, t3_widths)), min_h=28.0, max_h=90.0
        )

    note_r = 5 + len(t3_rows) + 1
    note_txt = (
        f"Catatan: Seluruh pengujian S1 & S2 dijalankan dengan greedy decoding (T=0.0, top_p=1.0, 1 warm-up batch, n=3 ulangan{seed_note}; urutan batch diacak per ulangan dengan seed 42, 43, 44). "
        "Kolom N–P mencatat VRAM perangkat keras aktual via nvidia-smi (puncak, delta dari idle, % dari 8.188 MiB). "
        "ᵃ S2-A adalah model berkonfigurasi Modelfile (mars-translator-gemma4:latest); S2-A0 adalah backbone gemma4:e4b-it-qat stock tanpa Modelfile (untuk mengisolasi efek Modelfile vs backbone); "
        "sedangkan S2-B..S2-E adalah model dasar Ollama standar (prompts.py, think=False, num_ctx=4096). "
        "ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload (70% GPU / 30% CPU RAM) pada RTX 4060 8 GB."
    )
    ws3[f"A{note_r}"] = note_txt
    ws3[f"A{note_r}"].font = th.subtitle_font
    ws3[f"A{note_r}"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws3.merge_cells(f"A{note_r}:P{note_r}")
    ws3.row_dimensions[note_r].height = _estimate_row_height(
        [(note_txt, sum(t3_widths))], min_h=28.0, max_h=84.0
    )
    _apply_sheet_chrome(ws3, "A5", "2563EB")
