"""Sheet builder for Tabel6_Model_Batch_Cache."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _style_sheet_banner,
    _style_table_header_row,
)


def build_tabel6_perf_sheet(ctx: Any) -> None:
    """Create/refresh Tabel6_Model_Batch_Cache."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    for old_name in (
        "Tabel4_Batch_dan_Cache",
        "Tabel6_Kinerja_Model_Batch_Cache",
        "Tabel6_Kinerja_Model_Batch_Cach",
        "Tabel6_Model_Batch_Cache",
    ):
        if old_name in wb.sheetnames:
            del wb[old_name]
    ws6 = wb.create_sheet(title="Tabel6_Model_Batch_Cache")
    t6_widths = [38, 15, 18, 18, 18, 18, 16, 16, 13, 18, 26, 34]
    for c_idx, w in enumerate(t6_widths, start=1):
        ws6.column_dimensions[get_column_letter(c_idx)].width = w
    seed = ctx.on_report.get("shuffle_seed")
    seed_note = f", shuffle_seed={seed}" if seed is not None else ""
    _style_sheet_banner(
        ws6,
        12,
        "Tabel 6 — Pengujian Kinerja Model (S2), Ukuran Batch (S3), dan Efisiensi Cache (S4)",
        (
            f"Protokol terkunci: temperature=0.0, top_p=1.0, 1 warm-up batch dibuang, n=3 ulangan (rata-rata){seed_note}. "
            "Baris BS-10 menampilkan rata-rata n=3 terverifikasi dari s1_mask_t0.json."
        ),
        sum(t6_widths),
        th,
    )

    t6_headers = [
        "Skenario / Konfigurasi Uji",
        "Total Waktu (s)",
        "Latensi Batch p50 (ms)",
        "Latensi Batch p95 (ms)",
        "Latensi/Item p50 (ms)",
        "Latensi/Item p95 (ms)",
        "Throughput (seg/s)",
        "Kecepatan (tok/s)",
        "Fallback (%)",
        "Percepatan (Speedup)",
        "Format Pelaporan",
        "File JSON Sumber",
    ]

    r6 = 4
    ws6.cell(row=r6, column=1, value=f"BLOK A — Skenario 2: Perbandingan Model Lokal (RTX 4060 8 GB, BS = 10, N = {ctx.total_items})").font = th.section_font
    ws6.row_dimensions[r6].height = 22
    r6 += 1
    _style_table_header_row(ws6, r6, t6_headers, th.header_font, th.navy_fill, th.thin_border, center_cols=set(range(2, 12)))
    r6 += 1
    s2a_row_idx = r6
    s2a_row = (
        "S2-A: mars-translator-gemma4:latest (gemma4:e4b-it-qat, 4B QAT)ᵃ",
        round(ctx.rpt_val(ctx.on_report, "total_elapsed_s", 0.0), 2),
        round(ctx.rpt_val(ctx.on_report, "latency_p50_ms", 0.0), 1),
        round(ctx.rpt_val(ctx.on_report, "latency_p95_ms", 0.0), 1),
        round(ctx.rpt_val(ctx.on_report, "per_item_latency_p50_ms", 0.0), 1),
        round(ctx.rpt_val(ctx.on_report, "per_item_latency_p95_ms", 0.0), 1),
        round(ctx.rpt_val(ctx.on_report, "segments_per_sec", 0.0), 2),
        round(ctx.rpt_val(ctx.on_report, "tokens_per_sec", 0.0), 1),
        round(ctx.rpt_val(ctx.on_report, "fallback_rate", 0.0), 2),
        1.00,
        f"rata-rata n={ctx.on_report.get('repeats', 1)} (T=0.0, warmup=1)",
        "Artikel/eval_results/s1_mask_t0.json",
    )
    t6_num_fmts = {2: "0.00", 3: "#,##0.0", 4: "#,##0.0", 5: "#,##0.0", 6: "#,##0.0", 7: "0.00", 8: "0.0", 9: "0.00", 10: '0.00"x"'}
    for c_idx, val in enumerate(s2a_row, start=1):
        cell = ws6.cell(row=r6, column=c_idx, value=val)
        cell.font = th.body_font
        cell.fill = th.alt_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(horizontal="left" if c_idx in (1, 12) else "center", vertical="center", wrap_text=True)
        if c_idx in t6_num_fmts:
            cell.number_format = t6_num_fmts[c_idx]
    ws6.row_dimensions[r6].height = _estimate_row_height(
        list(zip(s2a_row, t6_widths)), min_h=26.0, max_h=80.0
    )
    r6 += 1

    def _round_ms(v: float) -> float:
        return round(v, 2) if abs(v) < 10.0 else round(v, 1)

    def _apply_t6_num_format(cell: Any, c_idx: int, val: Any) -> None:
        if val == "N/A" or val is None:
            return
        if c_idx == 2 and isinstance(val, (int, float)) and abs(float(val)) < 1.0:
            cell.number_format = "0.000"
        elif c_idx in (3, 4, 5, 6) and isinstance(val, (int, float)) and abs(float(val)) < 10.0:
            cell.number_format = "0.00"
        elif c_idx in t6_num_fmts:
            cell.number_format = t6_num_fmts[c_idx]

    def _t6_perf_metrics(rpt: dict[str, Any] | None) -> list[Any]:
        if rpt is None:
            return [None, None, None, None, None, None, None, None]
        tok_s = ctx.rpt_val(rpt, "tokens_per_sec", 0.0)
        tok_cell: Any = "N/A" if (rpt.get("use_cache") and tok_s == 0.0) else round(tok_s, 1)
        elapsed_val = ctx.rpt_val(rpt, "total_elapsed_s", 0.0)
        elapsed_rounded = round(elapsed_val, 3) if elapsed_val < 1.0 else round(elapsed_val, 2)
        return [
            elapsed_rounded,
            _round_ms(ctx.rpt_val(rpt, "latency_p50_ms", 0.0)),
            _round_ms(ctx.rpt_val(rpt, "latency_p95_ms", 0.0)),
            _round_ms(ctx.rpt_val(rpt, "per_item_latency_p50_ms", 0.0)),
            _round_ms(ctx.rpt_val(rpt, "per_item_latency_p95_ms", 0.0)),
            round(ctx.rpt_val(rpt, "segments_per_sec", 0.0), 2),
            tok_cell,
            round(ctx.rpt_val(rpt, "fallback_rate", 0.0), 2),
        ]

    for idx_s2, (code, desc, src_p) in enumerate(ctx.s2_specs, start=1):
        rpt = ctx.s2_reports[code]
        is_todo = rpt is None
        metrics = _t6_perf_metrics(rpt)
        sp_formula = f'=IF(AND(ISNUMBER(B{r6}),ISNUMBER($B${s2a_row_idx}),B{r6}>0),$B${s2a_row_idx}/B{r6},"")'
        fmt_lbl = (
            f"rata-rata n={rpt.get('repeats', 1)} (T=0.0, warmup={rpt.get('warmup_batches', 0)})"
            if rpt is not None
            else "rata-rata ± SD (n=3)"
        )
        vals = [f"{code}: {desc}", *metrics, sp_formula, fmt_lbl, src_p]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws6.cell(row=r6, column=c_idx, value=val)
            cell.font = th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and 2 <= c_idx <= 10) else (th.alt_fill if idx_s2 % 2 == 0 else th.white_fill)
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx in (1, 12) else "center", vertical="center", wrap_text=True)
            _apply_t6_num_format(cell, c_idx, val)
        ws6.row_dimensions[r6].height = _estimate_row_height(
            list(zip(vals, t6_widths)), min_h=26.0, max_h=80.0
        )
        r6 += 1

    r6 += 1
    ws6.cell(row=r6, column=1, value=f"BLOK B — Skenario 3: Variasi Ukuran Batch (mars-translator-gemma4:latest, Cold Cache, N = {ctx.total_items})").font = th.section_font
    ws6.row_dimensions[r6].height = 22
    r6 += 1
    _style_table_header_row(ws6, r6, t6_headers, th.header_font, th.navy_fill, th.thin_border, center_cols=set(range(2, 12)))
    r6 += 1
    bs1_row = r6
    bs1_batches = ctx.total_items
    bs5_batches = (ctx.total_items + 4) // 5
    bs10_batches = (ctx.total_items + 9) // 10
    bs20_batches = (ctx.total_items + 19) // 20
    s3_rows = [
        (f"BS-1 (Baseline per item, {bs1_batches} batch)", *_t6_perf_metrics(ctx.s3_bs1_rpt), f"rata-rata n={ctx.s3_bs1_rpt.get('repeats', 1)} (T=0.0, warmup={ctx.s3_bs1_rpt.get('warmup_batches', 0)})" if ctx.s3_bs1_rpt else "rata-rata ± SD (n=3)", "Artikel/eval_results/s3_bs1.json", ctx.s3_bs1_rpt is None),
        (f"BS-5 ({bs5_batches} batch)", *_t6_perf_metrics(ctx.s3_bs5_rpt), f"rata-rata n={ctx.s3_bs5_rpt.get('repeats', 1)} (T=0.0, warmup={ctx.s3_bs5_rpt.get('warmup_batches', 0)})" if ctx.s3_bs5_rpt else "rata-rata ± SD (n=3)", "Artikel/eval_results/s3_bs5.json", ctx.s3_bs5_rpt is None),
        (
            f"BS-10 (Default evaluasi, {bs10_batches} batch)ᵃ",
            *_t6_perf_metrics(ctx.on_report),
            f"rata-rata n={ctx.on_report.get('repeats', 1)} (T=0.0, warmup={ctx.on_report.get('warmup_batches', 0)})",
            "Artikel/eval_results/s1_mask_t0.json",
            False,
        ),
        (f"BS-20 (Maksimum batch, {bs20_batches} batch)", *_t6_perf_metrics(ctx.s3_bs20_rpt), f"rata-rata n={ctx.s3_bs20_rpt.get('repeats', 1)} (T=0.0, warmup={ctx.s3_bs20_rpt.get('warmup_batches', 0)})" if ctx.s3_bs20_rpt else "rata-rata ± SD (n=3)", "Artikel/eval_results/s3_bs20.json", ctx.s3_bs20_rpt is None),
    ]
    for idx_s3, (cfg, t_s, bp50, bp95, ip50, ip95, segs, toks, fb_r, fmt_lbl, src_p, is_todo) in enumerate(s3_rows):
        sp_formula = f'=IF(AND(ISNUMBER(B{r6}),ISNUMBER($B${bs1_row}),B{r6}>0),$B${bs1_row}/B{r6},"")'
        vals = [cfg, t_s, bp50, bp95, ip50, ip95, segs, toks, fb_r, sp_formula, fmt_lbl, src_p]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws6.cell(row=r6, column=c_idx, value=val)
            cell.font = th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and 2 <= c_idx <= 9) else (th.alt_fill if idx_s3 % 2 == 0 else th.white_fill)
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx in (1, 12) else "center", vertical="center", wrap_text=True)
            _apply_t6_num_format(cell, c_idx, val)
        ws6.row_dimensions[r6].height = _estimate_row_height(
            list(zip(vals, t6_widths)), min_h=26.0, max_h=80.0
        )
        r6 += 1

    r6 += 1
    ws6.cell(row=r6, column=1, value=f"BLOK C — Skenario 4: Cold Cache vs Warm Cache SQLite WAL V2 (BS = 10, N = {ctx.total_items})").font = th.section_font
    ws6.row_dimensions[r6].height = 22
    r6 += 1
    _style_table_header_row(ws6, r6, t6_headers, th.header_font, th.navy_fill, th.thin_border, center_cols=set(range(2, 12)))
    r6 += 1
    cold_calls = ctx.s4_cold_rpt.get("ollama_generate_calls")
    if cold_calls is None:
        cold_calls = int(ctx.s4_cold_rpt.get("batch_count", bs10_batches)) + int(ctx.s4_cold_rpt.get("fallback_calls", 0))
    cold_row = r6
    s4_rows = [
        (
            f"Cold Cache (DB kosong, {int(cold_calls)} panggilan Ollama)ᵃ",
            *_t6_perf_metrics(ctx.s4_cold_rpt),
            f'=IF(AND(ISNUMBER(B{cold_row}),B{cold_row}>0),1,"")',
            f"rata-rata n={ctx.s4_cold_rpt.get('repeats', 1)} (T=0.0, warmup={ctx.s4_cold_rpt.get('warmup_batches', 0)})",
            ctx.s4_cold_src,
            False,
        ),
        (
            "Warm Cache (--use-cache, hit 100%, 0 panggilan Ollama)",
            *_t6_perf_metrics(ctx.s4_warm_rpt),
            f'=IF(AND(ISNUMBER(B{cold_row}),ISNUMBER(B{cold_row+1}),B{cold_row+1}>0),B{cold_row}/B{cold_row+1},"")',
            f"rata-rata n={ctx.s4_warm_rpt.get('repeats', 1)} (T=0.0, warmup={ctx.s4_warm_rpt.get('warmup_batches', 0)})" if ctx.s4_warm_rpt else "rata-rata ± SD (n=3)",
            ctx.s4_warm_src,
            ctx.s4_warm_rpt is None,
        ),
    ]
    for idx_s4, (cfg, t_s, bp50, bp95, ip50, ip95, segs, toks, fb_r, sp_f, fmt_lbl, src_p, is_todo) in enumerate(s4_rows):
        vals = [cfg, t_s, bp50, bp95, ip50, ip95, segs, toks, fb_r, sp_f, fmt_lbl, src_p]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws6.cell(row=r6, column=c_idx, value=val)
            cell.font = th.body_font
            cell.fill = th.yellow_todo_fill if (is_todo and 2 <= c_idx <= 9) else (th.alt_fill if idx_s4 % 2 == 0 else th.white_fill)
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="left" if c_idx in (1, 12) else "center", vertical="center", wrap_text=True)
            _apply_t6_num_format(cell, c_idx, val)
        ws6.row_dimensions[r6].height = _estimate_row_height(
            list(zip(vals, t6_widths)), min_h=26.0, max_h=80.0
        )
        r6 += 1

    note_r6 = r6 + 1
    t6_note = (
        f"Catatan: ᵃ S2-A dan BS-10 merujuk konfigurasi default mars-translator-gemma4:latest (Modelfile, BS=10, N={ctx.total_items}, n=3{seed_note}). "
        "S2-A0 (s2_e4b_stock.json) adalah backbone gemma4:e4b-it-qat stock tanpa Modelfile untuk memisahkan efek Modelfile dari ukuran model. "
        "ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload (70% GPU / 30% CPU RAM) pada RTX 4060 8 GB. "
        "S4-Cold-Matched (s4_cold_matched.json: 432.96 s, 52 panggilan Ollama, batch size 10) vs S4-Warm (s4_warm_bs10.json: rata-rata n=3 = 0.018 s / 18.0 ms, 0.36 ms/batch, 0 panggilan Ollama, Δ=0.0000 antar ulangan hangat). "
        "Pada pass hangat pertama, eval-395 ('Squash and merge pull request', qa_status='unchanged' saat cold sehingga tidak di-cache) memicu 1 retry (10 token, 0.919 s) lalu ter-cache sehingga seluruh 3 ulangan s4_warm_bs10.json mencapai 500/500 hit. "
        "Nilai N/A pada kolom Kecepatan (tok/s) untuk Warm Cache menandakan 0 panggilan inferensi Ollama."
    )
    ws6.cell(row=note_r6, column=1, value=t6_note).font = th.subtitle_font
    ws6.cell(row=note_r6, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws6.merge_cells(start_row=note_r6, start_column=1, end_row=note_r6, end_column=12)
    ws6.row_dimensions[note_r6].height = _estimate_row_height(
        [(t6_note, sum(t6_widths))], min_h=28.0, max_h=96.0
    )
    _apply_sheet_chrome(ws6, "A6", "2563EB")
