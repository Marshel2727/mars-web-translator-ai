#!/usr/bin/env python3
"""Create a clean, blank-data copy of Data_Evaluasi_Bab3_MarsTranslator.xlsx for N=500.

Clones the existing workbook so all sheet structure, styling, column widths,
row heights, merged cells, freeze panes, guarded formulas, and embedded native
charts remain intact while all measurement/result cells are cleared for fresh
data collection.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from excel_report.styles import build_excel_theme  # noqa: E402

DEFAULT_SOURCE_XLSX = REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator.xlsx"
DEFAULT_OUTPUT_XLSX = (
    REPO_ROOT / "Artikel" / "Data_Evaluasi_Bab3_MarsTranslator_Kosong_N500.xlsx"
)


def _clear_cells(
    ws: Any,
    ranges: tuple[str, ...],
    *,
    fill: Any | None = None,
) -> None:
    """Set cell values to None across one or more A1 ranges/coords."""
    for spec in ranges:
        if ":" in spec:
            for row in ws[spec]:
                for cell in row:
                    cell.value = None
                    if fill is not None:
                        cell.fill = fill
        else:
            cell = ws[spec]
            cell.value = None
            if fill is not None:
                cell.fill = fill


def _reset_checklist_sheet(ws: Any, th: Any) -> None:
    from openpyxl.styles import Alignment

    ws["A2"].value = (
        "Catatan: Jalankan perintah PowerShell dengan $env:NO_PROXY='127.0.0.1,localhost' "
        "agar trafik Ollama lokal tidak melewati proxy. Sel kuning = perlu dijalankan / belum diisi."
    )

    for cell_ref in ("D7", "D8", "D10", "D11", "D14"):
        val = ws[cell_ref].value
        if isinstance(val, str):
            val = re.sub(r"N=\d+", "N=500", val)
            val = re.sub(r"\b\d+-tok\b", "340-tok", val)
            val = re.sub(r"\b\d+/\d+(?=\s+item bertoken\b)", "340/500", val)
            ws[cell_ref].value = val

    ws["D5"].value = (
        "Hasil uji unit backend (pytest) dan ekstensi (vitest) beserta cakupan subsistem"
    )
    ws["D13"].value = (
        "Keluaran mentah S1-A (QA-Off) vs S1-B (QA-On) + audit kerusakan QA untuk sampel resmi N=500"
    )
    ws["D19"].value = (
        "Pengukuran ekstensi browser pada 6 dokumentasi web + 1 video YouTube serta "
        "audit simpul DOM nyata di translation_cache.db & server.log"
    )

    command_updates = {
        5: "Jalankan: $env:PYTHONPATH='server'; python -m pytest server/tests/ -v dan npm test di extension/.",
        6: "Verifikasi tangkapan layar UI Chrome terbaru di Artikel/assets/gambar4_implementasi_ui_chrome.png.",
        7: "Jalankan: python scripts/experiments/exp_s1a_qa_off.py -> Artikel/eval_results/s1_off_t0.json",
        8: "Jalankan: python scripts/experiments/exp_s1b_qa_on.py -> Artikel/eval_results/s1_mask_t0.json",
        9: "Jalankan: exp_s2b_gemma4_2b.py, exp_s2c_qwen35_4b.py, exp_s2d_qwen3_8b.py, exp_s2e_gemma4_12b.py (N=500).",
        10: "Jalankan: exp_s3_batch_size_1.py, exp_s3_batch_size_5.py, exp_s3_batch_size_20.py (N=500).",
        11: "Jalankan: python scripts/experiments/exp_s4_warm_cache.py -> Artikel/eval_results/s4_warm_bs10.json",
        12: "Jalankan: python scripts/experiments/build_excel_and_charts.py setelah semua JSON N=500 tersedia.",
        13: "Jalankan: python scripts/compare_qa_defects.py untuk mengisi Tabel7_Kualitatif & Audit_Kerusakan_QA.",
        14: "Disusun setelah angka Skenario 1–4 (N=500), Tabel 5 (Glosarium), dan sampel kualitatif Tabel 7 lengkap.",
        15: "Isi setelah Bab 3 selesai; jaga panjang Abstrak ID & EN tetap 150–200 kata sesuai aturan JICOM.",
        16: "Disusun setelah Bab 3 lengkap; jaga total artikel final berada di rentang 10–12 halaman.",
        17: "Jalankan: python scripts/experiments/exp_live_api_ws.py -> Artikel/eval_results/live_api_e2e.json",
        18: "Jalankan: python scripts/experiments/exp_live_subtitle_vtt.py -> Artikel/eval_results/live_subtitle_e2e.json",
        19: "Jalankan browser_dom_probe.js pada 7 target -> live_browser_e2e.json dan python scripts/experiments/exp_live_db_audit.py.",
    }
    for row_idx, cmd_text in command_updates.items():
        ws.cell(row=row_idx, column=6).value = cmd_text

    status_updates = {
        5: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        6: ("PERLU VERIFIKASI", th.amber_soft_fill, th.status_partial_font),
        7: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        8: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        9: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        10: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        11: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        12: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        13: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        14: ("MENUNGGU DATA", th.status_todo_fill, th.status_todo_font),
        15: ("MENUNGGU DATA", th.status_todo_fill, th.status_todo_font),
        16: ("MENUNGGU DATA", th.status_todo_fill, th.status_todo_font),
        17: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        18: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
        19: ("PERLU DIJALANKAN", th.amber_soft_fill, th.status_partial_font),
    }
    for row_idx, (label, fill, font) in status_updates.items():
        st_cell = ws.cell(row=row_idx, column=5)
        st_cell.value = label
        st_cell.fill = fill
        st_cell.font = font
        st_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _reset_tabel3_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Korpus: dataset/eval/eval.jsonl (N=500 pasang dokumentasi resmi; 340 item bertoken teknis). "
        "Protokol terkunci (T=0.0, top_p=1.0, warmup=1, n=3); sel kuning menunggu data baru; baris Delta terhitung otomatis."
    )
    ws["G4"].value = "TTPR Semua 500 (0–1)"
    ws["H4"].value = "TTPR 340 Bertoken (0–1)"

    for row_idx in (5, 6, 8, 9, 10, 11, 12):
        ws.cell(row=row_idx, column=4).value = 500
    ws["D7"].value = 0

    _clear_cells(
        ws,
        ("E5:L6", "N5:P6", "E8:L12", "N8:P12"),
        fill=th.yellow_todo_fill,
    )
    ws["I7"].value = None


def _reset_tabel5_sheet(ws: Any, th: Any) -> None:
    ws["B11"].value = "Aktivasi Aturan (/215)"
    ws["A13"].value = "G-On (Live + 215 Aturan Glosarium)"

    _clear_cells(ws, ("B6:G7", "B12:G13"), fill=th.yellow_todo_fill)
    ws["B8"].value = None
    ws["B14"].value = None


def _reset_tabel6_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Protokol terkunci: temperature=0.0, top_p=1.0, 1 warm-up batch dibuang, n=3 ulangan (rata-rata). "
        "Sel kuning menunggu hasil evaluasi baru N=500."
    )
    ws["A4"].value = "BLOK A — Skenario 2: Perbandingan Model Lokal (RTX 4060 8 GB, BS = 10, N = 500)"
    ws["A12"].value = (
        "BLOK B — Skenario 3: Variasi Ukuran Batch (mars-translator-gemma4:latest, Cold Cache, N = 500)"
    )
    ws["A14"].value = "BS-1 (Baseline per item, 500 batch)"
    ws["A15"].value = "BS-5 (100 batch)"
    ws["A16"].value = "BS-10 (Default evaluasi, 50 batch)ᵃ"
    ws["A17"].value = "BS-20 (Maksimum batch, 25 batch)"
    ws["A19"].value = "BLOK C — Skenario 4: Cold Cache vs Warm Cache SQLite WAL V2 (BS = 10, N = 500)"
    ws["A21"].value = "Cold Cache (DB kosong, 50 panggilan Ollama)ᵃ"
    ws["A24"].value = (
        "Catatan: ᵃ S2-A dan BS-10 merujuk konfigurasi default mars-translator-gemma4:latest "
        "(BS=10, N=500, n=3). ᵇ S2-E (gemma4:12b-it-qat) berjalan dengan partial GPU offload "
        "(70% GPU / 30% CPU RAM) pada RTX 4060 8 GB. Nilai N/A pada kolom Kecepatan (tok/s) untuk "
        "Warm Cache menandakan 0 panggilan inferensi Ollama karena seluruh segmen dilayani dari cache SQLite lokal."
    )

    _clear_cells(ws, ("B6:I10", "B14:I17", "B21:I22"), fill=th.yellow_todo_fill)
    ws["J6"].value = '=IF(AND(ISNUMBER(B6),B6>0),1,"")'
    ws["J6"].number_format = '0.00"x"'


def _reset_tabel7_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Sampel dokumentasi resmi dari dataset/eval/eval.jsonl (N=500), "
        "s1_off_t0.json (QA-Off), dan s1_mask_t0.json (QA-On). Baris tabel menunggu hasil audit baru."
    )
    for r_idx in range(5, 13):
        row_fill = th.alt_fill if (r_idx % 2 == 1) else th.white_fill
        for c_idx in range(1, 9):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.value = None
            cell.fill = row_fill
        ws.row_dimensions[r_idx].height = 36.0


def _reset_live_e2e_sheet(ws: Any, th: Any) -> None:
    _clear_cells(ws, ("F6:H13", "C17:E18", "G17:I18", "D33:F38"), fill=th.yellow_todo_fill)
    _clear_cells(ws, ("D22:J28",), fill=th.neutral_empty_fill)


def _reset_live_db_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Partisi lintas sesi dinamis (gap >= 600s), distribusi panjang segmen, partisi kronologis "
        "situs Sesi 1, audit latensi server.log, dan sampel token teknis. Sel kuning menunggu pengambilan data baru."
    )
    ws["A4"].value = "TABEL A — Ringkasan Lintas Sesi Database (translation_cache.db)"
    ws["A6"].value = "Sesi 1: Dokumentasi Teknis Resmi (6 Situs)"
    ws["A7"].value = "Sesi 2: Web Sosial & Umum"
    ws["A8"].value = "Sesi 3: YouTube & Subtitel Live"
    ws["A9"].value = "Sesi 4: Web Sosial & Umum"

    ws["A21"].value = "TABEL C — Estimasi Partisi Kronologis per Situs Dokumentasi (Sesi 1)"
    ws["A30"].value = (
        "Catatan: Partisi per situs pada Tabel C merupakan estimasi kronologis berdasarkan "
        "jendela kemunculan penanda situs pada urutan penelusuran nyata Sesi 1."
    )
    ws["A34"].value = "Sesi 1: Dokumentasi Resmi"
    ws["A35"].value = "Sesi 2–4: Penelusuran Lanjutan"
    ws["A37"].value = "Ember Latensi HTTP 200"
    ws["A45"].value = "TABEL E — Bukti Nyata Pelestarian Token Teknis dari Database Live (Sampel)"

    _clear_cells(
        ws,
        ("B6:E9", "G6:M9", "B14:D18", "B23:B28", "D23:E28", "G23:H28", "B34:C35", "E34:G35", "B38:B42"),
        fill=th.yellow_todo_fill,
    )
    ws["B10"].value = None

    # Guard Tabel A aggregate formulas so empty cells display cleanly instead of 0
    ws["C10"].value = '=IF(COUNT(C6:C9)>0,SUM(C6:C9),"")'
    ws["D10"].value = '=IF(COUNT(D6:D9)>0,SUM(D6:D9),"")'
    ws["E10"].value = '=IF(COUNT(E6:E9)>0,SUM(E6:E9),"")'
    ws["F10"].value = '=IF(AND(ISNUMBER(D10),D10>0),E10/D10,"")'
    ws["G10"].value = '=IF(AND(ISNUMBER(C10),C10>0),SUMPRODUCT(C6:C9,G6:G9)/C10,"")'
    ws["I10"].value = '=IF(COUNT(I6:I9)>0,SUM(I6:I9),"")'
    ws["J10"].value = '=IF(COUNT(J6:J9)>0,SUM(J6:J9),"")'
    ws["K10"].value = '=IF(COUNT(K6:K9)>0,SUM(K6:K9),"")'
    ws["L10"].value = '=IF(COUNT(L6:L9)>0,SUM(L6:L9),"")'
    ws["M10"].value = '=IF(COUNT(M6:M9)>0,MIN(M6:M9),"")'

    # Guard Tabel B percentage cells so blank denominators stay clean
    for r_idx in range(14, 19):
        ws.cell(row=r_idx, column=5).value = f'=IF(COUNT(B{r_idx}:D{r_idx})>0,SUM(B{r_idx}:D{r_idx}),"")'
        ws.cell(row=r_idx, column=6).value = f'=IF(AND(ISNUMBER($B$19),$B$19>0),B{r_idx}/$B$19,"")'
        ws.cell(row=r_idx, column=7).value = f'=IF(AND(ISNUMBER($E$19),$E$19>0),E{r_idx}/$E$19,"")'

    # Guard Tabel C percentage/average cells
    for r_idx in range(23, 29):
        ws.cell(row=r_idx, column=3).value = f'=IF(AND(ISNUMBER($B$29),$B$29>0),B{r_idx}/$B$29,"")'
    ws["F29"].value = '=IF(AND(ISNUMBER(D29),D29>0),E29/D29,"")'
    ws["G29"].value = '=IF(AND(ISNUMBER(B29),B29>0),SUMPRODUCT(B23:B28,G23:G28)/B29,"")'

    # Clear Tabel E sample rows (keep F47:F65 guarded length ratio formulas)
    for r_idx in range(47, 66):
        row_fill = th.white_fill if (r_idx % 2 == 1) else th.alt_fill
        for c_idx in (1, 2, 3, 4, 5, 7):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.value = None
            cell.fill = row_fill
        ws.row_dimensions[r_idx].height = 24.0


def _reset_charts_dashboard_sheet(ws: Any, th: Any) -> None:
    ws["A27"].value = "Korpus 500 Segmen (S4 BS-10)"

    # DATA 1 (Skenario 1) — guard cross-sheet references and subtraction
    s1_map = ((6, 5), (7, 6))
    for dst_r, src_r in s1_map:
        ws[f"B{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!E{src_r}),Tabel3_Mutu_dan_Model!E{src_r},"")'
        ws[f"C{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!F{src_r}),Tabel3_Mutu_dan_Model!F{src_r},"")'
        ws[f"D{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!G{src_r}),Tabel3_Mutu_dan_Model!G{src_r}*100,"")'
        ws[f"E{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!H{src_r}),Tabel3_Mutu_dan_Model!H{src_r}*100,"")'
    for col_let in ("B", "C", "D", "E"):
        ws[f"{col_let}8"].value = (
            f'=IF(AND(ISNUMBER({col_let}7),ISNUMBER({col_let}6)),{col_let}7-{col_let}6,"")'
        )

    # DATA 2 (Skenario 2)
    s2_map = ((12, 8, 6), (13, 9, 7), (14, 10, 8), (15, 11, 9), (16, 12, 10))
    for dst_r, t3r, t6r in s2_map:
        ws[f"B{dst_r}"].value = f'=IF(ISNUMBER(Tabel6_Model_Batch_Cache!B{t6r}),Tabel6_Model_Batch_Cache!B{t6r},"")'
        ws[f"C{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!E{t3r}),Tabel3_Mutu_dan_Model!E{t3r},"")'
        ws[f"D{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!F{t3r}),Tabel3_Mutu_dan_Model!F{t3r},"")'
        ws[f"E{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!K{t3r}),Tabel3_Mutu_dan_Model!K{t3r},"")'
        ws[f"F{dst_r}"].value = f'=IF(ISNUMBER(Tabel3_Mutu_dan_Model!N{t3r}),Tabel3_Mutu_dan_Model!N{t3r},"")'

    # DATA 3 (Skenario 3)
    for dst_r, t6r in ((20, 14), (21, 15), (22, 16), (23, 17)):
        ws[f"B{dst_r}"].value = f'=IF(ISNUMBER(Tabel6_Model_Batch_Cache!B{t6r}),Tabel6_Model_Batch_Cache!B{t6r},"")'
        ws[f"C{dst_r}"].value = f'=IF(ISNUMBER(Tabel6_Model_Batch_Cache!G{t6r}),Tabel6_Model_Batch_Cache!G{t6r},"")'
        ws[f"D{dst_r}"].value = f'=IF(ISNUMBER(Tabel6_Model_Batch_Cache!I{t6r}),Tabel6_Model_Batch_Cache!I{t6r},"")'
        ws[f"E{dst_r}"].value = f'=IF(ISNUMBER(Tabel6_Model_Batch_Cache!J{t6r}),Tabel6_Model_Batch_Cache!J{t6r},"")'

    # DATA 4 (Skenario 4 & Subtitel WebVTT)
    ws["B27"].value = '=IF(ISNUMBER(Tabel6_Model_Batch_Cache!B21),Tabel6_Model_Batch_Cache!B21,"")'
    ws["C27"].value = '=IF(ISNUMBER(Tabel6_Model_Batch_Cache!B22),Tabel6_Model_Batch_Cache!B22,"")'
    ws["B28"].value = '=IF(ISNUMBER(Uji_Langsung_E2E_Web!E17),Uji_Langsung_E2E_Web!E17,"")'
    ws["C28"].value = '=IF(ISNUMBER(Uji_Langsung_E2E_Web!E18),Uji_Langsung_E2E_Web!E18,"")'

    # DATA 5 (REST vs WebSocket)
    ws["B32"].value = '=IF(ISNUMBER(Uji_Langsung_E2E_Web!G10),Uji_Langsung_E2E_Web!G10,"")'
    ws["B33"].value = None
    ws["B33"].fill = th.yellow_todo_fill
    ws["B34"].value = '=IF(ISNUMBER(Uji_Langsung_E2E_Web!G11),Uji_Langsung_E2E_Web!G11,"")'

    # Update ScatterChart X-axis title from 300 to 500 while preserving rich text properties
    for ch in getattr(ws, "_charts", ()):
        x_axis = getattr(ch, "x_axis", None)
        title = getattr(x_axis, "title", None)
        rich = getattr(getattr(title, "tx", None), "rich", None)
        if rich is not None:
            for p in getattr(rich, "p", ()):
                for r in getattr(p, "r", ()):
                    if isinstance(getattr(r, "t", None), str) and "300" in r.t:
                        r.t = r.t.replace("300", "500")


def _reset_unit_summary_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Isi jumlah kasus uji dan status lulus dari eksekusi terbaru pytest (backend) "
        "dan vitest (ekstensi)."
    )
    ws["B6"].value = (
        "Skema glosarium v3.0 (215 aturan), idempotensi, protected spans, context/source guards, "
        "case_mode, dan negative guards (200 kasus)"
    )

    _clear_cells(ws, ("C5:D14", "C16:D20"), fill=th.yellow_todo_fill)
    for r_idx in (*range(5, 16), *range(16, 23)):
        ws.cell(row=r_idx, column=5).value = (
            f'=IF(AND(ISNUMBER(C{r_idx}),C{r_idx}>0),D{r_idx}/C{r_idx}*100,"")'
        )
    for sub_r, start_r, end_r in ((15, 5, 14), (21, 16, 20)):
        ws.cell(row=sub_r, column=3).value = (
            f'=IF(COUNT(C{start_r}:C{end_r})>0,SUM(C{start_r}:C{end_r}),"")'
        )
        ws.cell(row=sub_r, column=4).value = (
            f'=IF(COUNT(D{start_r}:D{end_r})>0,SUM(D{start_r}:D{end_r}),"")'
        )
    ws["C22"].value = '=IF(AND(ISNUMBER(C15),ISNUMBER(C21)),C15+C21,"")'
    ws["D22"].value = '=IF(AND(ISNUMBER(D15),ISNUMBER(D21)),D15+D21,"")'


def _reset_audit_qa_sheet(ws: Any, th: Any) -> None:
    ws["A2"].value = (
        "Dihasilkan otomatis oleh scripts/compare_qa_defects.py (run representatif #1, N=500, "
        "memisahkan segmen bersih, cacat nyata, dan pengaman fail-safe; Tabel 3 melaporkan rata-rata n=3 ulangan)."
    )

    # Bagian A (rows 6..25)
    ws["A18"].value = "TTPR Semua 500 (0–1)"
    ws["A19"].value = "TTPR 340 Bertoken (0–1)"
    ws["E12"].value = "Dari total 680 token teknis di korpus"

    _clear_cells(ws, ("B6:C25",), fill=th.yellow_todo_fill)
    for r_idx in (7, 8, 9, 10, 11, 20):
        ws.cell(row=r_idx, column=4).value = None
    for r_idx in (6, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25):
        ws.cell(row=r_idx, column=4).value = (
            f'=IF(AND(ISNUMBER(C{r_idx}),ISNUMBER(B{r_idx})),C{r_idx}-B{r_idx},"")'
        )
    for r_idx in (9, 10, 13, 14):
        ws.cell(row=r_idx, column=5).value = "Menunggu data audit N=500"
    ws["E15"].value = "Gabungan 5 kategori cacat lainnya"

    # Bagian B (rows 29..49)
    ws["A39"].value = "TTPR Semua 500 (0–1)"
    ws["A40"].value = "TTPR 340 Bertoken (0–1)"
    _clear_cells(ws, ("B29:C49",), fill=th.yellow_todo_fill)
    for r_idx in (32, 33, 43, 44, 45):
        ws.cell(row=r_idx, column=4).value = "Menunggu data audit N=500"
    ws["A50"].value = (
        "Catatan tumpang tindih kategori: akan terisi otomatis jika ada item yang memicu "
        "beberapa kategori cacat sekaligus."
    )

    # Bagian C (rows 54..71 -> shrink to 8 clean empty template rows 54..61)
    if ws.max_row >= 62:
        ws.delete_rows(62, ws.max_row - 61)
    for r_idx in range(54, 62):
        row_fill = th.alt_fill if (r_idx % 2 == 0) else th.white_fill
        for c_idx in range(1, 7):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.value = None
            cell.fill = row_fill
        ws.row_dimensions[r_idx].height = 36.0


def create_blank_workbook(
    source_path: Path = DEFAULT_SOURCE_XLSX,
    output_path: Path = DEFAULT_OUTPUT_XLSX,
) -> Path:
    """Clone ``source_path`` and write a blank N=500 template to ``output_path``."""
    import openpyxl

    if not source_path.exists():
        raise FileNotFoundError(f"Source workbook not found: {source_path}")
    if source_path.resolve() == output_path.resolve():
        raise ValueError("Refusing to overwrite the source archive workbook in place.")

    wb = openpyxl.load_workbook(source_path)
    th = build_excel_theme()

    handlers = {
        "Checklist_Data_Bab3": _reset_checklist_sheet,
        "Tabel3_Mutu_dan_Model": _reset_tabel3_sheet,
        "Tabel5_Ablasi_Glosarium": _reset_tabel5_sheet,
        "Tabel6_Model_Batch_Cache": _reset_tabel6_sheet,
        "Tabel7_Kualitatif": _reset_tabel7_sheet,
        "Uji_Langsung_E2E_Web": _reset_live_e2e_sheet,
        "Analisis_Database_Live": _reset_live_db_sheet,
        "Grafik_Evaluasi_Bab3": _reset_charts_dashboard_sheet,
        "Ringkasan_Uji_Unit_3_1": _reset_unit_summary_sheet,
        "Audit_Kerusakan_QA": _reset_audit_qa_sheet,
    }
    for name, fn in handlers.items():
        if name in wb.sheetnames:
            fn(wb[name], th)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate a blank N=500 copy of Data_Evaluasi_Bab3_MarsTranslator.xlsx."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE_XLSX,
        help="Path to the populated source workbook.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_XLSX,
        help="Path to the blank N=500 output workbook.",
    )
    args = parser.parse_args(argv)
    out = create_blank_workbook(args.source, args.output)
    print(f"Blank N=500 workbook written to: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
