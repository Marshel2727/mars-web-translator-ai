"""Sheet builder for Grafik_Evaluasi_Bab3 (5 formula tables + 6 native openpyxl charts)."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _axis_line,
    _finalize_chart_layout,
    _make_data_labels,
    _soft_gridlines,
    _style_sheet_banner,
    _style_table_header_row,
)


def build_charts_dashboard_sheet(ctx: Any) -> None:
    """Create/refresh Grafik_Evaluasi_Bab3."""
    from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    if "Grafik_Evaluasi_Bab3" in wb.sheetnames:
        del wb["Grafik_Evaluasi_Bab3"]
    ws_chart = wb.create_sheet(title="Grafik_Evaluasi_Bab3")
    chart_widths = [32, 16, 16, 17, 20, 18, 16, 3]
    for c_idx, w in enumerate(chart_widths, start=1):
        ws_chart.column_dimensions[get_column_letter(c_idx)].width = w
    _style_sheet_banner(
        ws_chart,
        7,
        "Dashboard Grafik Evaluasi Bab 3 — Berbasis Formula Dinamis",
        (
            "Seluruh tabel bantu (kolom A–G) terhubung otomatis dengan formula Excel ke "
            "Tabel3_Mutu_dan_Model, Tabel6_Model_Batch_Cache, dan Uji_Langsung_E2E_Web. "
            "Perubahan data sumber otomatis memperbarui seluruh 6 grafik."
        ),
        sum(chart_widths[:7]),
        th,
    )

    def _style_chart_block(
        section_row: int,
        section_title: str,
        headers: list[str],
        rows_data: list[tuple[list[Any], bool]],
        col_fmts: dict[int, str],
    ) -> None:
        ws_chart.cell(row=section_row, column=1, value=section_title).font = th.section_font
        ws_chart.row_dimensions[section_row].height = 22
        hdr_row = section_row + 1
        _style_chart_cols = set(range(2, len(headers) + 1))
        _style_table_header_row(
            ws_chart,
            hdr_row,
            headers,
            th.header_font,
            th.navy_fill,
            th.thin_border,
            center_cols=_style_chart_cols,
        )
        for offset, (vals, is_delta) in enumerate(rows_data, start=1):
            rr = hdr_row + offset
            row_fill = th.blue_soft_fill if is_delta else (th.alt_fill if offset % 2 == 0 else th.white_fill)
            for c_idx, val in enumerate(vals, start=1):
                cell = ws_chart.cell(row=rr, column=c_idx, value=val)
                cell.font = th.bold_font if (is_delta or c_idx == 1) else th.body_font
                cell.fill = row_fill
                cell.border = th.thin_border
                cell.alignment = Alignment(
                    horizontal="left" if c_idx == 1 else "center",
                    vertical="center",
                    wrap_text=True,
                )
                if c_idx in col_fmts:
                    fmt = col_fmts[c_idx]
                    if is_delta and fmt in ("0.00", "0.0", "0.0000"):
                        cell.number_format = f"+{fmt};-{fmt};{fmt}"
                    else:
                        cell.number_format = fmt
            ws_chart.row_dimensions[rr].height = 22

    # DATA 1 — Skenario 1 (rows 4..8)
    _style_chart_block(
        4,
        "DATA 1 — Skenario 1: Mutu & TTPR (QA-Off vs QA-On)",
        ["Konfigurasi", "chrF (0–100)", "Token F1 (0–100)", "TTPR Semua (%)", "TTPR Bertoken (%)"],
        [
            (["S1-A: QA-Off", "=Tabel3_Mutu_dan_Model!E5", "=Tabel3_Mutu_dan_Model!F5", "=Tabel3_Mutu_dan_Model!G5*100", "=Tabel3_Mutu_dan_Model!H5*100"], False),
            (["S1-B: QA-On", "=Tabel3_Mutu_dan_Model!E6", "=Tabel3_Mutu_dan_Model!F6", "=Tabel3_Mutu_dan_Model!G6*100", "=Tabel3_Mutu_dan_Model!H6*100"], False),
            (["Delta (QA-On - QA-Off)", "=B7-B6", "=C7-C6", "=D7-D6", "=E7-E6"], True),
        ],
        {2: "0.00", 3: "0.00", 4: "0.00", 5: "0.00"},
    )

    # DATA 2 — Skenario 2: 6 model lokal (rows 10..17)
    s2_chart_labels = [
        ("S2-A (Gemma4 4B Tuned)", 8, 6),
        ("S2-A0 (Gemma4 4B Stock)", 9, 7),
        ("S2-B (Gemma4 2B)", 10, 8),
        ("S2-C (Qwen3.5 4B)", 11, 9),
        ("S2-D (Qwen3 8B)", 12, 10),
        ("S2-E (Gemma4 12B)", 13, 11),
    ]
    s2_chart_rows = []
    for idx_m, (m_lbl, t3r, t6r) in enumerate(s2_chart_labels):
        rr = 12 + idx_m
        s2_chart_rows.append(
            (
                [
                    m_lbl,
                    f"=Tabel6_Model_Batch_Cache!B{t6r}",
                    f"=Tabel3_Mutu_dan_Model!E{t3r}",
                    f"=Tabel3_Mutu_dan_Model!F{t3r}",
                    f"=Tabel3_Mutu_dan_Model!K{t3r}",
                    f"=Tabel3_Mutu_dan_Model!N{t3r}",
                    f'=IF(AND(ISNUMBER(B{rr}),ISNUMBER($B$12),B{rr}>0),$B$12/B{rr},"")',
                ],
                False,
            )
        )
    _style_chart_block(
        10,
        "DATA 2 — Skenario 2: Perbandingan 6 Model Lokal (RTX 4060 8 GB)",
        ["Model", "Total Waktu (s)", "chrF (0–100)", "Token F1 (0–100)", "Ollama size_vram (MiB)", "Peak nv-smi (MiB)", "Speedup vs S2-A"],
        s2_chart_rows,
        {2: "0.00", 3: "0.00", 4: "0.00", 5: "#,##0.0", 6: "#,##0.0", 7: '0.00"x"'},
    )

    # DATA 3 — Skenario 3 (rows 19..24)
    s3_chart_labels = [("BS-1", 15), ("BS-5", 16), ("BS-10", 17), ("BS-20", 18)]
    s3_chart_rows = [
        (
            [
                b_lbl,
                f"=Tabel6_Model_Batch_Cache!B{t6r}",
                f"=Tabel6_Model_Batch_Cache!G{t6r}",
                f"=Tabel6_Model_Batch_Cache!I{t6r}",
                f"=Tabel6_Model_Batch_Cache!J{t6r}",
            ],
            False,
        )
        for b_lbl, t6r in s3_chart_labels
    ]
    _style_chart_block(
        19,
        "DATA 3 — Skenario 3: Variasi Ukuran Batch (Cold Cache)",
        ["Ukuran Batch", "Total Waktu (s)", "Throughput (seg/s)", "Fallback Rate (%)", "Percepatan (Speedup)"],
        s3_chart_rows,
        {2: "0.00", 3: "0.00", 4: "0.00", 5: '0.00"x"'},
    )

    # DATA 4 — Skenario 4 & Subtitel WebVTT (rows 26..29)
    _style_chart_block(
        26,
        "DATA 4 — Skenario 4 & Subtitel WebVTT: Cold Cache vs Warm Cache",
        ["Beban Kerja", "Cold Cache (s)", "Warm Cache (s)", "Speedup (x)"],
        [
            ([f"Korpus {ctx.total_items} Segmen (S4 BS-10)", "=Tabel6_Model_Batch_Cache!B22", "=Tabel6_Model_Batch_Cache!B23", '=IF(AND(ISNUMBER(B28),ISNUMBER(C28),C28>0),B28/C28,"")'], False),
            (["Subtitel WebVTT (45 Cue / 180 s)", "=Uji_Langsung_E2E_Web!E17", "=Uji_Langsung_E2E_Web!E18", '=IF(AND(ISNUMBER(B29),ISNUMBER(C29),C29>0),B29/C29,"")'], False),
        ],
        {2: "0.00", 3: "0.000", 4: '#,##0.0"x"'},
    )

    # DATA 5 — Uji Langsung Blok A: REST vs WebSocket (rows 31..35)
    ws_total_ms_val = (
        round(float(ctx.live_api_rpt["ws_total_ms"]), 1)
        if isinstance(ctx.live_api_rpt, dict) and ctx.live_api_rpt.get("ws_total_ms") is not None
        else None
    )
    _style_chart_block(
        31,
        "DATA 5 — Uji Langsung 20 Segmen: REST Batch vs WebSocket Streaming",
        ["Mode Pengiriman (20 Segmen)", "Latensi (ms)", "Waktu (detik)", "Speedup vs REST (x)"],
        [
            (["REST Batch Total (BS=20)", "=Uji_Langsung_E2E_Web!G10", '=IF(ISNUMBER(B33),B33/1000,"")', '=IF(AND(ISNUMBER(C33),C33>0),$C$33/C33,"")'], False),
            (["WebSocket Total (4 Wave)", ws_total_ms_val, '=IF(ISNUMBER(B34),B34/1000,"")', '=IF(AND(ISNUMBER(C34),ISNUMBER($C$33),C34>0),$C$33/C34,"")'], False),
            (["WebSocket TTFW (Wave #1)", "=Uji_Langsung_E2E_Web!G11", '=IF(ISNUMBER(B35),B35/1000,"")', '=IF(AND(ISNUMBER(C35),ISNUMBER($C$33),C35>0),$C$33/C35,"")'], False),
        ],
        {2: "0.0", 3: "0.00", 4: '0.00"x"'},
    )

    # Chart 1 (I4)
    c1 = BarChart()
    c1.type = "col"
    c1.grouping = "clustered"
    c1.style = 10
    c1.gapWidth = 90
    c1.overlap = -10
    c1.title = "Skenario 1: Mutu Terjemahan & TTPR (QA-Off vs QA-On)"
    c1.y_axis.title = "Skor / Persentase (%)"
    c1.y_axis.scaling.min = 0
    c1.y_axis.scaling.max = 105
    c1.y_axis.number_format = "0"
    c1.y_axis.majorGridlines = _soft_gridlines()
    c1.x_axis.tickLblPos = "low"
    c1.add_data(Reference(ws_chart, min_col=2, max_col=5, min_row=5, max_row=7), titles_from_data=True)
    c1.set_categories(Reference(ws_chart, min_col=1, min_row=6, max_row=7))
    for s_idx, col_hex in enumerate(["1B365D", "3B82F6", "0D9488", "059669"]):
        if s_idx < len(c1.series):
            c1.series[s_idx].graphicalProperties.solidFill = col_hex
    c1.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="0.00")
    _finalize_chart_layout(c1)
    ws_chart.add_chart(c1, "I4")

    # Chart 2 (U4)
    c2 = ScatterChart()
    c2.style = 10
    c2.title = "Skenario 2: Trade-off Pareto Waktu Inferensi vs Mutu (chrF)"
    c2.x_axis.title = f"Total Waktu {ctx.total_items} Segmen (s)"
    c2.y_axis.title = "Mean chrF (0–100)"
    c2.x_axis.scaling.min = 0
    c2.x_axis.scaling.max = 2600
    c2.x_axis.number_format = "#,##0"
    c2.x_axis.tickLblPos = "low"
    c2.y_axis.scaling.min = 75
    c2.y_axis.scaling.max = 84
    c2.y_axis.number_format = "0"
    c2.x_axis.majorGridlines = _soft_gridlines()
    c2.y_axis.majorGridlines = _soft_gridlines()
    pareto_colors = ["0D9488", "EA580C", "3B82F6", "D97706", "7C3AED", "E11D48"]
    pareto_symbols = ["circle", "diamond", "circle", "circle", "circle", "circle"]
    pareto_lbl_positions = ["t", "r", "t", "b", "t", "t"]
    for idx_m, r_m in enumerate(range(12, 18)):
        x_ref = Reference(ws_chart, min_col=2, min_row=r_m, max_row=r_m)
        y_ref = Reference(ws_chart, min_col=3, min_row=r_m, max_row=r_m)
        ser = Series(y_ref, x_ref, title=str(ws_chart.cell(row=r_m, column=1).value))
        ser.graphicalProperties.line.noFill = True
        ser.marker.symbol = pareto_symbols[idx_m % len(pareto_symbols)]
        ser.marker.size = 11 if pareto_symbols[idx_m] == "diamond" else 10
        ser.marker.graphicalProperties.solidFill = pareto_colors[idx_m % len(pareto_colors)]
        ser.marker.graphicalProperties.line.solidFill = "FFFFFF"
        ser.dLbls = _make_data_labels(True, pos=pareto_lbl_positions[idx_m], num_fmt="0.00")
        c2.series.append(ser)
    _finalize_chart_layout(c2)
    ws_chart.add_chart(c2, "U4")

    # Chart 3 (I28)
    c3 = BarChart()
    c3.type = "col"
    c3.grouping = "clustered"
    c3.style = 10
    c3.gapWidth = 90
    c3.overlap = -15
    c3.title = "Skenario 2: Alokasi VRAM Ollama vs Puncak VRAM GPU (8.188 MiB)"
    c3.y_axis.title = "VRAM (MiB)"
    c3.y_axis.scaling.min = 0
    c3.y_axis.scaling.max = 8500
    c3.y_axis.number_format = "#,##0"
    c3.y_axis.majorGridlines = _soft_gridlines()
    c3.x_axis.tickLblPos = "low"
    c3.add_data(Reference(ws_chart, min_col=5, max_col=6, min_row=11, max_row=17), titles_from_data=True)
    c3.set_categories(Reference(ws_chart, min_col=1, min_row=12, max_row=17))
    for s_idx, col_hex in enumerate(["1B365D", "D97706"]):
        if s_idx < len(c3.series):
            c3.series[s_idx].graphicalProperties.solidFill = col_hex
    c3.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="#,##0")
    _finalize_chart_layout(c3)
    ws_chart.add_chart(c3, "I28")

    # Chart 4 (U28)
    c4_bar = BarChart()
    c4_bar.type = "col"
    c4_bar.grouping = "clustered"
    c4_bar.style = 10
    c4_bar.gapWidth = 100
    c4_bar.title = "Skenario 3: Total Waktu (Bar) vs Batch Fallback Rate (Garis)"
    c4_bar.y_axis.title = "Total Waktu (s)"
    c4_bar.y_axis.axId = 100
    c4_bar.y_axis.scaling.min = 0
    c4_bar.y_axis.scaling.max = 1650
    c4_bar.y_axis.number_format = "0"
    c4_bar.y_axis.majorGridlines = _soft_gridlines()
    c4_bar.x_axis.tickLblPos = "low"
    c4_bar.add_data(Reference(ws_chart, min_col=2, min_row=20, max_row=24), titles_from_data=True)
    c4_bar.set_categories(Reference(ws_chart, min_col=1, min_row=21, max_row=24))
    c4_bar.series[0].graphicalProperties.solidFill = "1B365D"
    c4_bar.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="0.00")

    c4_line = LineChart()
    c4_line.add_data(Reference(ws_chart, min_col=4, min_row=20, max_row=24), titles_from_data=True)
    c4_line.y_axis.axId = 200
    c4_line.y_axis.title = "Batch Fallback Rate (%)"
    if c4_line.y_axis.title is not None:
        c4_line.y_axis.title.overlay = False
    c4_line.y_axis.scaling.min = 0
    c4_line.y_axis.scaling.max = 10
    c4_line.y_axis.number_format = "0"
    c4_line.y_axis.crosses = "max"
    c4_line.y_axis.tickLblPos = "high"
    c4_line.y_axis.majorGridlines = None
    c4_line.y_axis.spPr = _axis_line()
    c4_line.x_axis.delete = True
    c4_line.y_axis.delete = False
    c4_line.series[0].graphicalProperties.line.solidFill = "E11D48"
    c4_line.series[0].graphicalProperties.line.width = 28000
    c4_line.series[0].marker.symbol = "circle"
    c4_line.series[0].marker.size = 7
    c4_line.series[0].marker.graphicalProperties.solidFill = "E11D48"
    c4_line.dataLabels = _make_data_labels(True, pos="t", num_fmt="0.00")
    c4_bar += c4_line
    _finalize_chart_layout(c4_bar)
    ws_chart.add_chart(c4_bar, "U28")

    # Chart 5 (I52)
    c5 = BarChart()
    c5.type = "col"
    c5.grouping = "clustered"
    c5.style = 10
    c5.gapWidth = 100
    c5.overlap = -15
    c5.title = "Efisiensi Cache SQLite WAL V2: Cold vs Warm (Skala Log10)"
    c5.y_axis.title = "Total Waktu (s, skala log10)"
    c5.y_axis.scaling.logBase = 10
    c5.y_axis.scaling.min = 0.005
    c5.y_axis.scaling.max = 1000
    c5.y_axis.number_format = "0.###"
    c5.y_axis.majorGridlines = _soft_gridlines()
    c5.x_axis.tickLblPos = "low"
    c5.add_data(Reference(ws_chart, min_col=2, max_col=3, min_row=27, max_row=29), titles_from_data=True)
    c5.set_categories(Reference(ws_chart, min_col=1, min_row=28, max_row=29))
    for s_idx, col_hex in enumerate(["64748B", "0D9488"]):
        if s_idx < len(c5.series):
            c5.series[s_idx].graphicalProperties.solidFill = col_hex
    c5.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="0.000")
    _finalize_chart_layout(c5)
    ws_chart.add_chart(c5, "I52")

    # Chart 6 (U52)
    c6 = BarChart()
    c6.type = "bar"
    c6.grouping = "clustered"
    c6.style = 10
    c6.gapWidth = 90
    c6.title = "Uji Langsung 20 Segmen: REST Batch vs WebSocket Streaming"
    c6.y_axis.title = "Waktu (detik)"
    c6.y_axis.scaling.min = 0
    c6.y_axis.scaling.max = 36
    c6.y_axis.number_format = "0"
    c6.y_axis.majorGridlines = _soft_gridlines()
    c6.x_axis.tickLblPos = "low"
    c6.add_data(Reference(ws_chart, min_col=3, min_row=32, max_row=35), titles_from_data=True)
    c6.set_categories(Reference(ws_chart, min_col=1, min_row=33, max_row=35))
    c6.series[0].graphicalProperties.solidFill = "0D9488"
    c6.dataLabels = _make_data_labels(True, pos="outEnd", num_fmt="0.00")
    _finalize_chart_layout(c6, legend_pos=None)
    ws_chart.add_chart(c6, "U52")

    _apply_sheet_chrome(ws_chart, "A4", "0D9488", show_gridlines=False)
