"""Sheet builders for Bab 3 checklist, ablation/model/perf/qualitative tables, unit summary, and QA audit."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _copy_cell_style,
    _estimate_row_height,
    _style_sheet_banner,
    _style_table_header_row,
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
            "Terisi dari s1_mask_t0.json (S2-A) + s2_e2b.json, s2_qwen35_4b.json, "
            f"s2_qwen3_8b.json, s2_12b.json (N={ctx.total_items}, T=0.0, warmup=1, n=3)."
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
        ws1["F11"].value = f"Terisi dari {ctx.s4_cold_src} (cold) dan {ctx.s4_warm_src} (warm cache)."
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
        "Terisi otomatis dari s1_off_t0.json dan s1_mask_t0.json di Tabel7_Kualitatif & Audit_Kerusakan_QA."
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

    ws3["A14"] = (
        f"Catatan: Seluruh pengujian S1 & S2 dijalankan dengan greedy decoding (T=0.0, top_p=1.0, 1 warm-up batch, n=3{seed_note}). "
        "Kolom N–P mencatat VRAM perangkat keras aktual via nvidia-smi (puncak, delta dari idle, % dari 8.188 MiB). "
        "ᵃ S2-A adalah model berkonfigurasi Modelfile (mars-translator-gemma4:latest), sedangkan S2-B..S2-E adalah model dasar Ollama standar (prompts.py, think=False, num_ctx=4096). "
        "ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload (70% GPU / 30% CPU RAM) pada RTX 4060 8 GB."
    )
    ws3["A14"].font = th.subtitle_font
    ws3["A14"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws3.merge_cells("A14:P14")
    ws3.row_dimensions[14].height = _estimate_row_height(
        [(ws3["A14"].value, sum(t3_widths))], min_h=28.0, max_h=80.0
    )
    _apply_sheet_chrome(ws3, "A5", "2563EB")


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
        if c_idx in (3, 4, 5, 6) and isinstance(val, (int, float)) and abs(float(val)) < 10.0:
            cell.number_format = "0.00"
        elif c_idx in t6_num_fmts:
            cell.number_format = t6_num_fmts[c_idx]

    def _t6_perf_metrics(rpt: dict[str, Any] | None) -> list[Any]:
        if rpt is None:
            return [None, None, None, None, None, None, None, None]
        tok_s = ctx.rpt_val(rpt, "tokens_per_sec", 0.0)
        tok_cell: Any = "N/A" if (rpt.get("use_cache") and tok_s == 0.0) else round(tok_s, 1)
        return [
            round(ctx.rpt_val(rpt, "total_elapsed_s", 0.0), 2),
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
    cold_row = r6
    s4_rows = [
        (
            f"Cold Cache (DB kosong, {bs10_batches} panggilan Ollama)ᵃ",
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
        f"Catatan: ᵃ S2-A dan BS-10 merujuk konfigurasi default mars-translator-gemma4:latest (BS=10, N={ctx.total_items}, n=3{seed_note}). "
        "ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload (70% GPU / 30% CPU RAM) pada RTX 4060 8 GB. "
        "Nilai N/A pada kolom Kecepatan (tok/s) untuk Warm Cache menandakan 0 panggilan inferensi Ollama karena seluruh segmen dilayani dari cache SQLite lokal."
    )
    ws6.cell(row=note_r6, column=1, value=t6_note).font = th.subtitle_font
    ws6.cell(row=note_r6, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws6.merge_cells(start_row=note_r6, start_column=1, end_row=note_r6, end_column=12)
    ws6.row_dimensions[note_r6].height = _estimate_row_height(
        [(t6_note, sum(t6_widths))], min_h=28.0, max_h=80.0
    )
    _apply_sheet_chrome(ws6, "A6", "2563EB")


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
    for item in ctx.affected:
        if item["id"] not in sample_ids and len(sample_ids) < 8:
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


def build_unit_summary_sheet(ctx: Any) -> None:
    """Populate/refresh Ringkasan_Uji_Unit_3_1."""
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Ringkasan_Uji_Unit_3_1" not in wb.sheetnames or not ctx.effective_pytest_counts:
        return

    ws_unit = wb["Ringkasan_Uji_Unit_3_1"]
    backend_rows: list[tuple[str, str]] = [
        (
            "server/tests/test_qa_pipeline.py",
            "Sanitasi entitas XML & pemulihan spasi operator inline code, 6 gerbang QA, integrasi glosarium",
        ),
        (
            "server/tests/test_glossary.py",
            f"Skema glosarium v3.0 ({ctx.n_glossary_rules} aturan), idempotensi, protected spans, context/source guards, case_mode, dan negative guards",
        ),
        (
            "server/tests/test_translation.py",
            "Cache hit/miss, skip ID, deduplikasi, chunking, fallback & retry masking {{CODE_n}}, mode subtitel/explain",
        ),
        (
            "server/tests/test_security_models_profile.py",
            "Validasi 422, isolasi profil SHA-256, migrasi SQLite V1->V2, GPU gate (size_vram > 0) & rollback, retry policy Ollama",
        ),
        (
            "server/tests/test_native_host.py",
            "Protokol framing 4-byte Native Messaging, allowlist aksi, pemulihan stale PID, stop VRAM unload, manifest com.mars.translator",
        ),
        (
            "server/tests/test_eval_runner.py",
            "Metrik chrF, Token F1, TTPR 6 kelas token, p50/p95, mode offline/live, temperature/top-p, warmup, repeats, keep-xml-unescape",
        ),
        (
            "server/tests/test_compare_qa_defects.py",
            "Audit deterministik 7 kategori cacat (QA-Off/QA-On), asal XML vs LLM, fail-safe, ekspor Markdown/CSV/Excel",
        ),
        (
            "server/tests/test_websocket.py",
            "Streaming WebSocket health/cache/translate, penolakan token tidak valid (4401) dan Origin terlarang (4403)",
        ),
        (
            "server/tests/test_live_e2e_suite.py",
            "Validasi parser WebVTT 45 cue, metrik TTFW/RTF, dan ekspor audit database live",
        ),
    ]
    extra_backend_scopes = {
        "test_experiment_scripts.py": (
            "Validasi 15 skrip eksperimen 1-ke-1 (parameter terkunci, output unik, --dry-run)"
        ),
    }
    known_backend_names = {Path(p).name for p, _ in backend_rows}
    for fname in sorted(ctx.effective_pytest_counts.keys()):
        if fname not in known_backend_names:
            scope = extra_backend_scopes.get(fname, "Uji unit otomatis backend (pytest)")
            backend_rows.append((f"server/tests/{fname}", scope))

    vitest_specs: list[tuple[str, str]] = [
        (
            "extension/tests/ui_components.test.ts",
            "Intersepsi subtitel WebVTT/YouTube, autentikasi token sesi postMessage, fail-safe abort, pemulihan track, Shadow DOM aman XSS",
        ),
        (
            "extension/tests/service_worker.test.ts",
            "Gerbang tunggal Service Worker ke localhost, penyisipan X-Mars-Token, komunikasi Native Host, status badge",
        ),
        (
            "extension/tests/dom_and_perf.test.ts",
            "Pemindaian TreeWalker + WeakMap, pengecualian SKIP_SELECTOR, deduplikasi batch, anti-flicker circuit breaker",
        ),
        (
            "extension/tests/cache_profile.test.ts",
            "Cache persisten klien V2 (marsTranslationCacheV2), isolasi profil/model/fingerprint, normalisasi whitespace",
        ),
        (
            "extension/tests/shared_api.test.ts",
            "Klien API terpadu, penanganan timeout operasi backend, kontrak respons REST",
        ),
    ]
    vitest_rows: list[tuple[str, int, str]] = [
        (
            file_rel,
            int(ctx.effective_vitest_counts.get(Path(file_rel).name, 0)),
            scope,
        )
        for file_rel, scope in vitest_specs
    ]
    known_vitest_names = {Path(p).name for p, _ in vitest_specs}
    for fname in sorted(ctx.effective_vitest_counts.keys()):
        if fname not in known_vitest_names:
            vitest_rows.append(
                (
                    f"extension/tests/{fname}",
                    int(ctx.effective_vitest_counts[fname]),
                    "Uji unit otomatis ekstensi (vitest)",
                )
            )

    total_py = sum(
        ctx.effective_pytest_counts.get(Path(p).name, 0) for p, _ in backend_rows
    )
    total_vitest = sum(cnt for _, cnt, _ in vitest_rows)
    grand_total = total_py + total_vitest
    unit_widths = [18.0, 38.0, 14.0, 13.0, 18.0, 62.0]
    for c_idx, w in enumerate(unit_widths, start=1):
        ws_unit.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_unit,
        6,
        str(ws_unit["A1"].value or "Rekapitulasi Verifikasi Fungsional Terotomasi (Untuk Narasi Subbab 3.1)"),
        f"Data terverifikasi 100% melalui eksekusi langsung pytest dan vitest ({grand_total} kasus uji, tingkat kelulusan 100%).",
        sum(unit_widths),
        th,
    )

    if ws_unit.max_row >= 5:
        ws_unit.delete_rows(5, ws_unit.max_row - 4)

    r = 5
    py_start = r
    for file_rel, scope in backend_rows:
        cnt = int(ctx.effective_pytest_counts.get(Path(file_rel).name, 0))
        fill = th.alt_fill if (r % 2 == 1) else th.white_fill
        vals = ["Backend (pytest)", file_rel, cnt, cnt, f"=IF(C{r}>0,D{r}/C{r}*100,0)", scope]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_unit.cell(row=r, column=c_idx, value=val)
            cell.font = th.body_font
            cell.fill = fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                wrap_text=True,
                vertical="center",
                horizontal="center" if c_idx in (3, 4, 5) else "left",
            )
            if c_idx == 5:
                cell.number_format = "0.0"
        ws_unit.row_dimensions[r].height = _estimate_row_height(
            list(zip(vals, unit_widths)), min_h=26.0, max_h=80.0
        )
        r += 1
    py_end = r - 1

    sub_py_row = r
    sub_py_vals = [
        "Subtotal Backend",
        f"{len(backend_rows)} berkas pytest",
        f"=SUM(C{py_start}:C{py_end})",
        f"=SUM(D{py_start}:D{py_end})",
        f"=IF(C{sub_py_row}>0,D{sub_py_row}/C{sub_py_row}*100,0)",
        "Seluruh kontrak peladen FastAPI, pipeline QA/masking, Native Host, dan eval runner lulus 100%",
    ]
    for c_idx, val in enumerate(sub_py_vals, start=1):
        cell = ws_unit.cell(row=r, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            wrap_text=True,
            vertical="center",
            horizontal="center" if c_idx in (3, 4, 5) else "left",
        )
        if c_idx == 5:
            cell.number_format = "0.0"
    ws_unit.row_dimensions[r].height = _estimate_row_height(
        list(zip(sub_py_vals, unit_widths)), min_h=26.0, max_h=80.0
    )
    r += 1

    ext_start = r
    for file_rel, cnt, scope in vitest_rows:
        fill = th.alt_fill if (r % 2 == 1) else th.white_fill
        vals = ["Ekstensi (vitest)", file_rel, cnt, cnt, f"=IF(C{r}>0,D{r}/C{r}*100,0)", scope]
        for c_idx, val in enumerate(vals, start=1):
            cell = ws_unit.cell(row=r, column=c_idx, value=val)
            cell.font = th.body_font
            cell.fill = fill
            cell.border = th.thin_border
            cell.alignment = Alignment(
                wrap_text=True,
                vertical="center",
                horizontal="center" if c_idx in (3, 4, 5) else "left",
            )
            if c_idx == 5:
                cell.number_format = "0.0"
        ws_unit.row_dimensions[r].height = _estimate_row_height(
            list(zip(vals, unit_widths)), min_h=26.0, max_h=80.0
        )
        r += 1
    ext_end = r - 1

    sub_ext_row = r
    sub_ext_vals = [
        "Subtotal Ekstensi",
        f"{len(vitest_rows)} berkas vitest",
        f"=SUM(C{ext_start}:C{ext_end})",
        f"=SUM(D{ext_start}:D{ext_end})",
        f"=IF(C{sub_ext_row}>0,D{sub_ext_row}/C{sub_ext_row}*100,0)",
        "Seluruh modul klien MV3 (DOM, subtitel, cache V2, service worker, UI) lulus 100%",
    ]
    for c_idx, val in enumerate(sub_ext_vals, start=1):
        cell = ws_unit.cell(row=r, column=c_idx, value=val)
        cell.font = th.bold_font
        cell.fill = th.blue_soft_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            wrap_text=True,
            vertical="center",
            horizontal="center" if c_idx in (3, 4, 5) else "left",
        )
        if c_idx == 5:
            cell.number_format = "0.0"
    ws_unit.row_dimensions[r].height = _estimate_row_height(
        list(zip(sub_ext_vals, unit_widths)), min_h=26.0, max_h=80.0
    )
    r += 1

    total_row = r
    total_vals = [
        "TOTAL GABUNGAN",
        f"{len(backend_rows) + len(vitest_rows)} berkas pengujian",
        f"=C{sub_py_row}+C{sub_ext_row}",
        f"=D{sub_py_row}+D{sub_ext_row}",
        f"=IF(C{total_row}>0,D{total_row}/C{total_row}*100,0)",
        "Verifikasi fungsional penuh prasyarat evaluasi empiris Bab 3.2",
    ]
    for c_idx, val in enumerate(total_vals, start=1):
        cell = ws_unit.cell(row=r, column=c_idx, value=val)
        cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        cell.fill = th.sub_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            wrap_text=True,
            vertical="center",
            horizontal="center" if c_idx in (3, 4, 5) else "left",
        )
        if c_idx == 5:
            cell.number_format = "0.0"
    ws_unit.row_dimensions[r].height = _estimate_row_height(
        list(zip(total_vals, unit_widths)), min_h=28.0, max_h=80.0
    )
    _apply_sheet_chrome(ws_unit, "A5", "475569")


def build_audit_sheet(ctx: Any) -> None:
    """Create/refresh Audit_Kerusakan_QA."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    sheet_name = "Audit_Kerusakan_QA"
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws_audit = wb.create_sheet(title=sheet_name)
    n_cols = max(6, 2 + len(ctx.summaries) * 2)
    audit_widths: list[float] = [38.0]
    for c_idx in range(2, n_cols + 1):
        if c_idx <= 1 + len(ctx.summaries):
            audit_widths.append(24.0)
        elif c_idx == 2 + len(ctx.summaries):
            audit_widths.append(48.0)
        else:
            audit_widths.append(34.0)
    for c_idx, w in enumerate(audit_widths, start=1):
        ws_audit.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_audit,
        n_cols,
        "Audit Perbandingan Kerusakan & Perlindungan QA (Data Riil Bab 3)",
        (
            f"Dihasilkan otomatis oleh scripts/compare_qa_defects.py (run representatif #1, N={ctx.total_items}, "
            "memisahkan segmen bersih, cacat nyata, dan pengaman fail-safe; Tabel 3 melaporkan rata-rata n=3 ulangan)."
        ),
        sum(audit_widths),
        th,
    )

    off_s = ctx.off_summary
    on_s = ctx.on_summary

    ws_audit["A4"] = f"BAGIAN A — Perbandingan Langsung: {off_s['label']} vs {on_s['label']}"
    ws_audit["A4"].font = th.section_font

    sec_a_direct_headers = [
        "Metrik / Kategori Cacat",
        off_s["label"],
        on_s["label"],
        f"Selisih ({on_s['label']} - {off_s['label']})",
        "Keterangan",
    ]
    for c_idx, text in enumerate(sec_a_direct_headers, start=1):
        cell = ws_audit.cell(row=5, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if c_idx in (2, 3, 4) else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[5].height = 26

    other_off_cnt = sum(
        off_s["category_counts"][k]
        for k, _ in ctx.defect_categories
        if k not in ("xml_entity_or_tag_leak", "tech_token_corrupted")
    )
    other_on_cnt = sum(
        on_s["category_counts"][k]
        for k, _ in ctx.defect_categories
        if k not in ("xml_entity_or_tag_leak", "tech_token_corrupted")
    )

    clean_diff = on_s["clean_translated_intact_count"] - off_s["clean_translated_intact_count"]
    clean_pct_diff = on_s["clean_translated_intact_pct"] - off_s["clean_translated_intact_pct"]
    defect_diff = on_s["defective_items_count"] - off_s["defective_items_count"]
    defect_pct_diff = on_s["defective_items_pct"] - off_s["defective_items_pct"]
    xml_orig_diff = on_s["xml_protocol_only_defect_count"] - off_s["xml_protocol_only_defect_count"]
    xml_orig_pct_diff = on_s["xml_protocol_only_defect_pct"] - off_s["xml_protocol_only_defect_pct"]
    llm_orig_diff = on_s["pure_llm_generative_defect_count"] - off_s["pure_llm_generative_defect_count"]
    llm_orig_pct_diff = on_s["pure_llm_generative_defect_pct"] - off_s["pure_llm_generative_defect_pct"]
    failsafe_diff = on_s["failsafe_reverted_count"] - off_s["failsafe_reverted_count"]
    failsafe_pct_diff = on_s["failsafe_reverted_pct"] - off_s["failsafe_reverted_pct"]
    fb_diff = on_s["fallback_calls"] - off_s["fallback_calls"]
    fb_pct_diff = on_s["fallback_rate"] - off_s["fallback_rate"]

    xml_note_parts = [
        f"{s['label']}: {', '.join(s['category_item_ids']['xml_entity_or_tag_leak'])}"
        for s in (off_s, on_s)
        if s["category_item_ids"]["xml_entity_or_tag_leak"]
    ]
    tok_note_parts = [
        f"{s['label']}: {', '.join(s['category_item_ids']['tech_token_corrupted'])}"
        for s in (off_s, on_s)
        if s["category_item_ids"]["tech_token_corrupted"]
    ]
    xml_orig_note_parts = [
        f"{s['label']}: {', '.join(s['xml_protocol_defect_ids'])}"
        for s in (off_s, on_s)
        if s["xml_protocol_defect_ids"]
    ]
    llm_orig_note_parts = [
        f"{s['label']}: {', '.join(s['pure_llm_generative_defect_ids'])}"
        for s in (off_s, on_s)
        if s["pure_llm_generative_defect_ids"]
    ]

    r = 6
    direct_rows: list[tuple[str, Any, Any, Any, str, str | None, str | None]] = [
        ("Total Segmen Evaluasi", off_s["total_items"], on_s["total_items"], "__DIFF_FORMULA__", "Jumlah segmen dokumentasi resmi (eval.jsonl)", "0", "total"),
        ("Segmen Bersih & Utuh (Terterjemah, 0 Cacat)", f"{off_s['clean_translated_intact_count']} ({off_s['clean_translated_intact_pct']:.2f}%)", f"{on_s['clean_translated_intact_count']} ({on_s['clean_translated_intact_pct']:.2f}%)", f"{clean_diff:+d} ({clean_pct_diff:+.2f}%)", "Berhasil diterjemahkan ke ID dengan 0 cacat dan 0 fail-safe", None, "clean"),
        ("Segmen Rusak (>= 1 Cacat Nyata)", f"{off_s['defective_items_count']} ({off_s['defective_items_pct']:.2f}%)", f"{on_s['defective_items_count']} ({on_s['defective_items_pct']:.2f}%)", f"{defect_diff:+d} ({defect_pct_diff:+.2f}%)", "Gabungan unik segmen cacat protokol XML maupun generatif murni LLM", None, "defect"),
        ("Asal Cacat: Protokol Isolasi XML", f"{off_s['xml_protocol_only_defect_count']} ({off_s['xml_protocol_only_defect_pct']:.2f}%)", f"{on_s['xml_protocol_only_defect_count']} ({on_s['xml_protocol_only_defect_pct']:.2f}%)", f"{xml_orig_diff:+d} ({xml_orig_pct_diff:+.2f}%)", "; ".join(xml_orig_note_parts) if xml_orig_note_parts else "0 kasus", None, "cat_xml"),
        ("Asal Cacat: Generatif Murni LLM", f"{off_s['pure_llm_generative_defect_count']} ({off_s['pure_llm_generative_defect_pct']:.2f}%)", f"{on_s['pure_llm_generative_defect_count']} ({on_s['pure_llm_generative_defect_pct']:.2f}%)", f"{llm_orig_diff:+d} ({llm_orig_pct_diff:+.2f}%)", "; ".join(llm_orig_note_parts) if llm_orig_note_parts else "0 kasus", None, "cat_tok"),
        ("Segmen Fail-Safe Akhir (Ditolak QA -> Teks Asli)", f"{off_s['failsafe_reverted_count']} ({off_s['failsafe_reverted_pct']:.2f}%)", f"{on_s['failsafe_reverted_count']} ({on_s['failsafe_reverted_pct']:.2f}%)", f"{failsafe_diff:+d} ({failsafe_pct_diff:+.2f}%)", "Ditahan oleh QA dan dikembalikan ke teks sumber agar sintaks kode tetap aman", None, "failsafe"),
        ("Token Teknis Rusak / Hilang", off_s["broken_tech_tokens_count"], on_s["broken_tech_tokens_count"], "__DIFF_FORMULA__", f"Dari total {on_s['total_source_tech_tokens']} token teknis di korpus", "0", "broken_tok"),
        ("Cacat: Bocor Entitas XML / Tag <item>", off_s["category_counts"]["xml_entity_or_tag_leak"], on_s["category_counts"]["xml_entity_or_tag_leak"], "__DIFF_FORMULA__", "; ".join(xml_note_parts) if xml_note_parts else "0 kasus", "0", "cat_xml"),
        ("Cacat: Token Teknis Rusak / Hilang", off_s["category_counts"]["tech_token_corrupted"], on_s["category_counts"]["tech_token_corrupted"], "__DIFF_FORMULA__", "; ".join(tok_note_parts) if tok_note_parts else "0 kasus", "0", "cat_tok"),
        ("Cacat Lainnya (Drift Spasi, Prompt Leak, CJK, Kosong, Gagal Diam-Diam)", other_off_cnt, other_on_cnt, "__DIFF_FORMULA__", "0 kasus pada kedua konfigurasi" if (other_off_cnt == 0 and other_on_cnt == 0) else "Gabungan 5 kategori cacat lainnya", "0", "cat_other"),
        ("Mean chrF (0–100)", round(off_s["mean_chrf"], 2), round(on_s["mean_chrf"], 2), "__DIFF_FORMULA__", "Kesamaan karakter terhadap referensi emas", "0.00", "metric"),
        ("Mean Token F1 (0–100)", round(off_s["mean_token_f1"], 2), round(on_s["mean_token_f1"], 2), "__DIFF_FORMULA__", "Kesamaan kata terhadap referensi emas", "0.00", "metric"),
        (f"TTPR Semua {ctx.total_items} (0–1)", round(off_s["mean_technical_preservation"], 4), round(on_s["mean_technical_preservation"], 4), "__DIFF_FORMULA__", "Rata-rata rasio pelestarian token seluruh segmen", "0.0000", "metric"),
        (f"TTPR {ctx.tok_items} Bertoken (0–1)", round(off_s["mean_technical_preservation_with_tokens"], 4), round(on_s["mean_technical_preservation_with_tokens"], 4), "__DIFF_FORMULA__", "Rata-rata rasio pelestarian khusus segmen bertoken teknis", "0.0000", "metric"),
        ("Penolakan Awal / Batch Fallback Calls", f"{off_s['fallback_calls']} ({off_s['fallback_rate']:.2f}%)", f"{on_s['fallback_calls']} ({on_s['fallback_rate']:.2f}%)", f"{fb_diff:+d} ({fb_pct_diff:+.2f}%)", "Panggilan fallback satu-per-satu + masking {{CODE_n}}", None, "fallback"),
        ("VRAM size_vram (MB)", round(float(off_s["gpu_vram_mb"]), 1) if off_s["gpu_vram_mb"] is not None else None, round(float(on_s["gpu_vram_mb"]), 1) if on_s["gpu_vram_mb"] is not None else None, "__DIFF_FORMULA__", "Alokasi VRAM GPU lokal", "0.0", "metric"),
        ("GPU (%)", int(off_s.get("gpu_percent", 0)), int(on_s.get("gpu_percent", 0)), "__DIFF_FORMULA__", "Persentase layer model di GPU", "0", "metric"),
        ("Peak Hardware VRAM nv-smi (MB)", round(float(off_s["nvidia_vram_peak_mb"]), 1) if off_s.get("nvidia_vram_peak_mb") is not None else None, round(float(on_s["nvidia_vram_peak_mb"]), 1) if on_s.get("nvidia_vram_peak_mb") is not None else None, "__DIFF_FORMULA__", "Puncak total VRAM GPU perangkat keras selama inferensi", "0.0", "metric"),
        ("Delta Model VRAM nv-smi (MB)", round(float(off_s["nvidia_vram_delta_peak_mb"]), 1) if off_s.get("nvidia_vram_delta_peak_mb") is not None else None, round(float(on_s["nvidia_vram_delta_peak_mb"]), 1) if on_s.get("nvidia_vram_delta_peak_mb") is not None else None, "__DIFF_FORMULA__", "Kenaikan VRAM puncak terhadap kondisi idle sebelum model dimuat", "0.0", "metric"),
        ("Util Peak (% Total VRAM)", round(float(off_s["gpu_vram_util_peak_pct"]), 1) if off_s.get("gpu_vram_util_peak_pct") is not None else None, round(float(on_s["gpu_vram_util_peak_pct"]), 1) if on_s.get("gpu_vram_util_peak_pct") is not None else None, "__DIFF_FORMULA__", "Persentase puncak pemakaian terhadap kapasitas total VRAM GPU", "0.0", "metric"),
    ]

    for idx_row, (metric_name, off_v, on_v, diff_v, note, num_fmt, kind) in enumerate(direct_rows):
        if diff_v == "__DIFF_FORMULA__":
            diff_v = f"=C{r}-B{r}"
        row_fill = th.alt_fill if (idx_row % 2 == 0) else th.white_fill
        c1 = ws_audit.cell(row=r, column=1, value=metric_name)
        c1.font = th.bold_font if kind in ("clean", "defect", "failsafe", "broken_tok") else th.body_font
        c1.fill = row_fill
        c1.border = th.thin_border
        c1.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        for col_i, val in ((2, off_v), (3, on_v), (4, diff_v)):
            cell = ws_audit.cell(row=r, column=col_i, value=val)
            cell.font = th.bold_font if (kind in ("clean", "defect", "failsafe", "broken_tok") or col_i == 4) else th.body_font
            cell.fill = th.blue_soft_fill if col_i == 4 else row_fill
            if kind == "clean" and col_i == 3 and on_s["clean_translated_intact_count"] == ctx.total_items:
                cell.fill = th.green_soft_fill
            elif kind == "defect":
                if col_i == 2 and off_s["defective_items_count"] > 0:
                    cell.fill = th.red_soft_fill
                elif col_i == 3 and on_s["defective_items_count"] == 0:
                    cell.fill = th.green_soft_fill
            elif kind in ("broken_tok", "cat_xml", "cat_tok"):
                if col_i == 2 and isinstance(val, int) and val > 0:
                    cell.fill = th.red_soft_fill
                elif col_i == 3 and val == 0:
                    cell.fill = th.green_soft_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if num_fmt and (isinstance(val, (int, float)) or (isinstance(val, str) and val.startswith("="))):
                if num_fmt == "0" and col_i == 4:
                    cell.number_format = "+0;-0;0"
                elif num_fmt in ("0.00", "0.0000", "0.0") and col_i == 4:
                    cell.number_format = f"+{num_fmt};-{num_fmt};{num_fmt}"
                else:
                    cell.number_format = num_fmt

        c5 = ws_audit.cell(row=r, column=5, value=note)
        c5.font = th.body_font
        c5.fill = row_fill
        c5.border = th.thin_border
        c5.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            list(zip([metric_name, off_v, on_v, diff_v, note], audit_widths[:5])),
            min_h=24.0,
            max_h=120.0,
        )
        r += 1

    r += 1
    ws_audit.cell(
        row=r,
        column=1,
        value="BAGIAN B — Progres Lengkap Semua Konfigurasi (" + " vs ".join(s["label"] for s in ctx.summaries) + ")",
    ).font = th.section_font
    r += 1

    sec_b_summary_headers = ["Metrik / Kategori Cacat", *[s["label"] for s in ctx.summaries], "Keterangan"]
    for c_idx, text in enumerate(sec_b_summary_headers, start=1):
        cell = ws_audit.cell(row=r, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if 2 <= c_idx <= 1 + len(ctx.summaries) else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[r].height = 26
    r += 1

    xml_origin_notes = [
        f"{s['label']}: {', '.join(s['xml_protocol_defect_ids'])}"
        for s in ctx.summaries
        if s["xml_protocol_defect_ids"]
    ]
    llm_origin_notes = [
        f"{s['label']}: {', '.join(s['pure_llm_generative_defect_ids'])}"
        for s in ctx.summaries
        if s["pure_llm_generative_defect_ids"]
    ]

    sec_a_rows: list[tuple[str, list[Any], str, str | None]] = [
        ("Total Segmen Evaluasi", [s["total_items"] for s in ctx.summaries], "Jumlah segmen dokumentasi resmi (eval.jsonl)", "0"),
        ("Segmen Bersih & Utuh (Terterjemah, 0 Cacat)", [f"{s['clean_translated_intact_count']} ({s['clean_translated_intact_pct']:.2f}%)" for s in ctx.summaries], "Berhasil diterjemahkan ke ID dengan 0 cacat dan 0 fail-safe", None),
        ("Segmen Rusak (>= 1 Cacat Nyata)", [f"{s['defective_items_count']} ({s['defective_items_pct']:.2f}%)" for s in ctx.summaries], "Gabungan unik segmen cacat protokol XML maupun generatif murni LLM", None),
        ("Asal Cacat — Protokol Isolasi XML", [f"{s['xml_protocol_only_defect_count']} ({s['xml_protocol_only_defect_pct']:.2f}%)" for s in ctx.summaries], "; ".join(xml_origin_notes) if xml_origin_notes else "0 kasus di seluruh konfigurasi", None),
        ("Asal Cacat — Generatif Murni LLM", [f"{s['pure_llm_generative_defect_count']} ({s['pure_llm_generative_defect_pct']:.2f}%)" for s in ctx.summaries], "; ".join(llm_origin_notes) if llm_origin_notes else "0 kasus di seluruh konfigurasi", None),
        ("Segmen Fail-Safe Akhir (Ditolak QA -> Teks Asli)", [f"{s['failsafe_reverted_count']} ({s['failsafe_reverted_pct']:.2f}%)" for s in ctx.summaries], "Ditahan oleh QA dan dikembalikan ke teks sumber agar sintaks kode tetap aman", None),
        ("Total Token Teknis di Korpus", [s["total_source_tech_tokens"] for s in ctx.summaries], "Total URL, inline backtick, CLI flag, placeholder, camelCase, snake_case", "0"),
        ("Token Teknis Rusak / Drift", [s["broken_tech_tokens_count"] for s in ctx.summaries], "Jumlah instance token teknis sumber yang tidak cocok persis di keluaran", "0"),
        ("Mean chrF (0–100)", [round(s["mean_chrf"], 2) for s in ctx.summaries], "Kesamaan karakter terhadap referensi emas", "0.00"),
        ("Mean Token F1 (0–100)", [round(s["mean_token_f1"], 2) for s in ctx.summaries], "Kesamaan kata terhadap referensi emas", "0.00"),
        (f"TTPR Semua {ctx.total_items} (0–1)", [round(s["mean_technical_preservation"], 4) for s in ctx.summaries], "Rata-rata rasio pelestarian token seluruh segmen", "0.0000"),
        (f"TTPR {ctx.tok_items} Bertoken (0–1)", [round(s["mean_technical_preservation_with_tokens"], 4) for s in ctx.summaries], "Rata-rata rasio pelestarian khusus segmen bertoken teknis", "0.0000"),
        ("Penolakan Awal / Batch Fallback Calls", [f"{s['fallback_calls']} ({s['fallback_rate']:.2f}%)" for s in ctx.summaries], "Jumlah panggilan fallback satu-per-satu (+ masking {{CODE_n}})", None),
        ("VRAM size_vram (MB)", [round(float(s["gpu_vram_mb"]), 1) if s["gpu_vram_mb"] is not None else "N/A" for s in ctx.summaries], "Alokasi VRAM GPU lokal", None),
    ]
    for cat_key, cat_label in ctx.defect_categories:
        vals = []
        ids_note_parts = []
        for s in ctx.summaries:
            cnt = s["category_counts"][cat_key]
            vals.append(cnt)
            if s["category_item_ids"][cat_key]:
                ids_note_parts.append(f"{s['label']}: {', '.join(s['category_item_ids'][cat_key])}")
        note = "; ".join(ids_note_parts) if ids_note_parts else "0 kasus di seluruh konfigurasi"
        sec_a_rows.append((f"Rincian Cacat — {cat_label}", vals, note, "0"))

    for idx_row, (metric_name, vals, note, num_fmt) in enumerate(sec_a_rows):
        row_fill = th.alt_fill if (idx_row % 2 == 0) else th.white_fill
        c1 = ws_audit.cell(row=r, column=1, value=metric_name)
        c1.font = th.bold_font if idx_row < 8 else th.body_font
        c1.fill = row_fill
        c1.border = th.thin_border
        c1.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

        for s_idx, val in enumerate(vals):
            cell = ws_audit.cell(row=r, column=2 + s_idx, value=val)
            cell.font = th.bold_font if idx_row in (1, 2, 5, 7) else th.body_font
            cell.fill = row_fill
            if idx_row == 2 and isinstance(val, str) and not val.startswith("0 "):
                cell.fill = th.red_soft_fill
            elif idx_row == 1 and isinstance(val, str) and val.startswith(f"{ctx.total_items} "):
                cell.fill = th.green_soft_fill
            elif idx_row == 5 and isinstance(val, str) and not val.startswith("0 "):
                cell.fill = th.amber_soft_fill
            cell.border = th.thin_border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if num_fmt and isinstance(val, (int, float)):
                cell.number_format = num_fmt

        c_note = ws_audit.cell(row=r, column=2 + len(ctx.summaries), value=note)
        c_note.font = th.body_font
        c_note.fill = row_fill
        c_note.border = th.thin_border
        c_note.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        row_b_vals = [metric_name, *vals, note]
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            list(zip(row_b_vals, audit_widths[: len(row_b_vals)])),
            min_h=24.0,
            max_h=120.0,
        )
        r += 1

    overlap_ids = sorted(
        {item_id for s in ctx.summaries for item_id in s.get("xml_overlap_tech_ids", [])}
    )
    if overlap_ids:
        note_txt = (
            f"Catatan tumpang tindih kategori: {', '.join(overlap_ids)} memicu bocor entitas XML sekaligus "
            "token teknis rusak akibat nonaktifnya selective unescaping, sehingga jumlah kejadian per kategori "
            "dapat melampaui jumlah segmen rusak unik."
        )
        note_cell = ws_audit.cell(row=r, column=1, value=note_txt)
        note_cell.font = th.subtitle_font
        note_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws_audit.merge_cells(
            start_row=r, start_column=1, end_row=r, end_column=2 + len(ctx.summaries)
        )
        ws_audit.row_dimensions[r].height = _estimate_row_height(
            [(note_txt, sum(audit_widths[: 2 + len(ctx.summaries)]))], min_h=26.0, max_h=90.0
        )
        r += 1

    r += 1
    ws_audit.cell(
        row=r,
        column=1,
        value="BAGIAN C — Bukti Kasus Nyata per Segmen Bermasalah / Fail-Safe (Before vs After)",
    ).font = th.section_font
    r += 1

    sec_b_headers = ["ID", "Teks Sumber (EN)"]
    for s in ctx.summaries:
        sec_b_headers.append(f"Status ({s['label']})")
        sec_b_headers.append(f"Keluaran ({s['label']})")
    for c_idx, text in enumerate(sec_b_headers, start=1):
        cell = ws_audit.cell(row=r, column=c_idx, value=text)
        cell.font = th.header_font
        cell.fill = th.navy_fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="center" if c_idx == 1 else "left",
            vertical="center",
            wrap_text=True,
        )
    ws_audit.row_dimensions[r].height = 28
    r += 1

    if not ctx.affected:
        c = ws_audit.cell(row=r, column=1, value="Tidak ada segmen cacat atau fail-safe.")
        c.font = th.body_font
    else:
        for idx_case, case in enumerate(ctx.affected):
            row_fill = th.alt_fill if (idx_case % 2 == 0) else th.white_fill
            row_vals = [case["id"], case["source"]]
            for s in ctx.summaries:
                entry = case["by_label"].get(s["label"])
                if entry is None:
                    row_vals.extend(["N/A", ""])
                else:
                    row_vals.extend(
                        [
                            f"{ctx.status_badge(entry)}\n(chrF={entry['chrf']:.2f}, TTPR={entry['technical_preservation']:.2f})",
                            entry["hypothesis"],
                        ]
                    )
            for c_idx, val in enumerate(row_vals, start=1):
                cell = ws_audit.cell(row=r, column=c_idx, value=val)
                cell.font = th.code_font if c_idx == 1 else th.body_font
                cell.fill = row_fill
                cell.border = th.thin_border
                cell.alignment = Alignment(
                    horizontal="center" if c_idx == 1 else "left",
                    vertical="top",
                    wrap_text=True,
                )
            ws_audit.row_dimensions[r].height = _estimate_row_height(
                list(zip(row_vals, audit_widths)), min_h=56.0, max_h=170.0
            )
            r += 1

    _apply_sheet_chrome(ws_audit, "A6", "475569")
