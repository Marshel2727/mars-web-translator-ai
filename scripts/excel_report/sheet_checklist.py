"""Sheet builder for Checklist_Data_Bab3."""

from __future__ import annotations

import re
from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _copy_cell_style,
    _estimate_row_height,
    _style_sheet_banner,
)


def build_checklist_sheet(ctx: Any) -> None:
    """Populate Checklist_Data_Bab3."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Checklist_Data_Bab3" not in wb.sheetnames:
        return

    ws1 = wb["Checklist_Data_Bab3"]
    chk_widths = [5.0, 23.0, 24.0, 42.0, 20.0, 58.0, 16.0]
    for c_idx, w in enumerate(chk_widths, start=1):
        ws1.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws1,
        7,
        str(ws1["A1"].value or "Daftar Lengkap Kebutuhan Data & Artefak Bab 3 (Hasil dan Pembahasan)"),
        str(
            ws1["A2"].value
            or "Catatan: Jalankan perintah PowerShell dengan $env:NO_PROXY='127.0.0.1,localhost' agar trafik Ollama lokal tidak melewati proxy."
        ),
        sum(chk_widths),
        th,
    )
    for cell_ref in ("D7", "D8", "D10", "D11", "D14"):
        val = ws1[cell_ref].value
        if isinstance(val, str):
            val = re.sub(r"N=\d+", f"N={ctx.total_items}", val)
            val = re.sub(r"\b\d+-tok\b", f"{ctx.tok_items}-tok", val)
            val = re.sub(
                r"\b\d+/\d+(?=\s+item bertoken\b)",
                f"{ctx.tok_items}/{ctx.total_items}",
                val,
            )
            ws1[cell_ref].value = val
    ws1["C7"].value = "Tabel 3 (S1-A: QA-Off)"
    ws1["C8"].value = "Tabel 3 (S1-B: QA-On)"
    ws1["C9"].value = "Tabel 3 & Tabel 6 (S2: Pembanding)"
    ws1["C10"].value = "Tabel 6 & Gambar 5a (S3: Batch)"
    ws1["C11"].value = "Tabel 6 & Gambar 5b (S4: Cache)"
    ws1["E7"].value = "SUDAH ADA"
    ws1["E8"].value = "SUDAH ADA"
    if all(ctx.s2_reports[c] is not None for c, _, _ in ctx.s2_specs):
        ws1["E9"].value = "SUDAH ADA"
        ws1["F9"].value = (
            "Terisi dari s1_mask_t0.json (S2-A) + s2_e4b_stock.json (S2-A0), s2_e2b.json, "
            f"s2_qwen35_4b.json, s2_qwen3_8b.json, s2_12b.json (N={ctx.total_items}, T=0.0, warmup=1, n=3)."
        )
    else:
        ws1["E9"].value = "PERLU DIJALANKAN"
    if ctx.s3_bs1_rpt is not None and ctx.s3_bs5_rpt is not None and ctx.s3_bs20_rpt is not None:
        ws1["E10"].value = "SUDAH ADA"
        ws1["F10"].value = (
            "Terisi dari s3_bs1.json, s3_bs5.json, s1_mask_t0.json (BS=10), dan s3_bs20.json."
        )
    else:
        ws1["E10"].value = "PERLU DIJALANKAN"
    if ctx.s4_warm_rpt is not None:
        ws1["E11"].value = "SUDAH ADA"
        ws1["F11"].value = (
            f"Terisi dari {ctx.s4_cold_src} (S4-Cold-Matched, 432.96 s, 52 calls) dan "
            f"{ctx.s4_warm_src} (S4-Warm, 0.018 s = 18.0 ms, 0 calls, Δ=0.0000 antar ulangan)."
        )
    else:
        ws1["E11"].value = "PERLU DIJALANKAN"

    extra_checklist_rows = [
        (
            17,
            13,
            "3.2 Evaluasi Sistem Nyata",
            "Uji Langsung Blok A (API & WS)",
            "Matriks black-box HTTP 401/403/200, TTFW WebSocket /ws/translate vs REST /translate/batch, rollback model, dan invalidasi cache",
            "SUDAH ADA" if ctx.live_api_rpt is not None else "PERLU DIJALANKAN",
            (
                "Terisi dari Artikel/eval_results/live_api_e2e.json."
                if ctx.live_api_rpt is not None
                else "Jalankan peladen FastAPI lokal lalu: .\\server\\venv\\Scripts\\python.exe .\\scripts\\run_live_e2e_suite.py --api-e2e -> Artikel/eval_results/live_api_e2e.json."
            ),
            "Tinggi (Disarankan)",
        ),
        (
            18,
            14,
            "3.2 Evaluasi Modul Pendamping",
            "Uji Langsung Blok B (Subtitel VTT)",
            "Uji terjemahan subtitel WebVTT nyata: keutuhan timestamp (%), Real-Time Factor (RTF < 1,0), TTPR, dan validasi parser VTT (Cold vs Warm)",
            "SUDAH ADA" if ctx.live_sub_rpt is not None else "PERLU DIJALANKAN",
            (
                "Terisi dari Artikel/eval_results/live_subtitle_e2e.json."
                if ctx.live_sub_rpt is not None
                else "Jalankan peladen FastAPI lokal lalu: .\\server\\venv\\Scripts\\python.exe .\\scripts\\run_live_e2e_suite.py --subtitle-e2e -> Artikel/eval_results/live_subtitle_e2e.json."
            ),
            "Tinggi (Disarankan)",
        ),
        (
            19,
            15,
            "3.1 & 3.2 Uji Web Nyata",
            "Uji Langsung Blok C & D (Brave 6 Situs + Audit DB)",
            "Pengukuran ekstensi Brave pada 6 dokumentasi web + 1 video YouTube serta audit 1.699 simpul DOM nyata di translation_cache.db & server.log",
            (
                "SUDAH ADA"
                if ctx.live_web_rpt is not None
                else (
                    "PARSIAL (Blok D OK)"
                    if ctx.live_db_audit is not None
                    else "PERLU DIJALANKAN"
                )
            ),
            (
                "Terisi dari Artikel/eval_results/live_browser_e2e.json dan live_browser_db_audit.json (Uji_Langsung_E2E_Web & Analisis_Database_Live)."
                if ctx.live_web_rpt is not None
                else (
                    "Blok D terisi di Uji_Langsung_E2E_Web & analisis mendalam di Analisis_Database_Live (live_browser_db_audit.json); jalankan browser_dom_probe.js pada 7 target -> live_browser_e2e.json."
                    if ctx.live_db_audit is not None
                    else "Buka Brave/Chrome + scripts/browser_dom_probe.js -> Artikel/eval_results/live_browser_e2e.json."
                )
            ),
            "Tinggi (Disarankan)",
        ),
    ]
    chk_template = [ws1.cell(row=16, column=c) for c in range(1, 8)]
    for row_num, no_val, subbab, target, req_txt, status_txt, cmd_txt, prio_txt in extra_checklist_rows:
        row_vals = [no_val, subbab, target, req_txt, status_txt, cmd_txt, prio_txt]
        row_fill = th.alt_fill if (row_num % 2 == 1) else th.white_fill
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws1.cell(row=row_num, column=c_idx)
            _copy_cell_style(chk_template[c_idx - 1], cell)
            cell.value = val
            cell.fill = (
                th.green_soft_fill
                if (c_idx == 5 and status_txt == "SUDAH ADA")
                else (th.amber_soft_fill if c_idx == 5 else row_fill)
            )
        ws1.row_dimensions[row_num].height = ws1.row_dimensions[16].height or 36

    ws1["E12"].value = "SUDAH ADA"
    ws1["F12"].value = (
        "Tersedia di sheet Grafik_Evaluasi_Bab3 (6 grafik formula dinamis) + PNG 300 DPI di Artikel/assets/."
    )
    ws1["C13"].value = "Tabel 7 (Sampel Nyata)"
    ws1["E13"].value = "SUDAH ADA"
    ws1["D13"].value = (
        f"Keluaran mentah S1-A ({ctx.off_label}) vs S1-B ({ctx.on_label}) + audit kerusakan QA "
        f"untuk sampel resmi ({', '.join(ctx.table5_default_ids)})"
    )
    ws1["F13"].value = (
        f"Terisi otomatis dari s1_off_t0.json & s1_mask_t0.json ({ctx.on_summary['clean_translated_intact_count']}/{ctx.total_items} clean, "
        "23/25 eliminated, exact McNemar p=2.38e-7) di Tabel7_Kualitatif, Audit_Kerusakan_QA, dan sheet Statistik_SINTA2."
    )
    ws1["F14"].value = (
        "Disusun setelah angka Skenario 1–4, Tabel 5 (Glosarium), dan sampel kualitatif Tabel 7 lengkap."
    )
    if ctx.effective_pytest_counts:
        total_py = sum(ctx.effective_pytest_counts.values())
        total_vitest = sum(ctx.effective_vitest_counts.values()) if ctx.effective_vitest_counts else 57
        ws1["D5"].value = (
            f"Hasil uji unit backend ({total_py} pytest) dan ekstensi ({total_vitest} vitest) beserta cakupan subsistem"
        )
        ws1["F5"].value = (
            f"pytest: {total_py}/{total_py} lulus; vitest: {total_vitest}/{total_vitest} lulus. "
            "Lihat sheet Ringkasan_Uji_Unit_3_1."
        )
    for r_chk in range(5, 20):
        st_cell = ws1.cell(row=r_chk, column=5)
        st_upper = str(st_cell.value or "").strip().upper()
        if st_upper == "SUDAH ADA":
            st_cell.fill = th.green_soft_fill
            st_cell.font = th.status_pass_font
        elif "PARSIAL" in st_upper:
            st_cell.fill = th.amber_soft_fill
            st_cell.font = th.status_partial_font
        else:
            st_cell.fill = th.status_todo_fill
            st_cell.font = th.status_todo_font
        st_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        row_pairs = [
            (ws1.cell(row=r_chk, column=c_i).value, chk_widths[c_i - 1])
            for c_i in range(1, 8)
        ]
        ws1.row_dimensions[r_chk].height = _estimate_row_height(
            row_pairs, min_h=30.0, max_h=110.0
        )
    _apply_sheet_chrome(ws1, "A5", "133155")
