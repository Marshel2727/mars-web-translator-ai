"""Shared openpyxl styling palette, table chrome, and chart layout helpers."""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True)
class ExcelTheme:
    """Immutable bundle of openpyxl fills, fonts, and borders for Bab 3 sheets."""

    navy_fill: Any
    sub_fill: Any
    alt_fill: Any
    white_fill: Any
    blue_soft_fill: Any
    green_soft_fill: Any
    red_soft_fill: Any
    amber_soft_fill: Any
    yellow_todo_fill: Any
    neutral_empty_fill: Any
    status_pass_font: Any
    status_partial_font: Any
    status_todo_fill: Any
    status_todo_font: Any
    title_font: Any
    subtitle_font: Any
    section_font: Any
    header_font: Any
    body_font: Any
    bold_font: Any
    code_font: Any
    thin_side: Any
    thin_border: Any
    banner_bottom_border: Any


def build_excel_theme() -> ExcelTheme:
    """Construct the consistent Navy/Slate/Teal styling palette."""
    from openpyxl.styles import Border, Font, PatternFill, Side

    thin_side = Side(style="thin", color="CBD5E1")
    return ExcelTheme(
        navy_fill=PatternFill("solid", fgColor="133155"),
        sub_fill=PatternFill("solid", fgColor="1E3A5F"),
        alt_fill=PatternFill("solid", fgColor="F8FAFC"),
        white_fill=PatternFill("solid", fgColor="FFFFFF"),
        blue_soft_fill=PatternFill("solid", fgColor="EFF6FF"),
        green_soft_fill=PatternFill("solid", fgColor="DCFCE7"),
        red_soft_fill=PatternFill("solid", fgColor="FEE2E2"),
        amber_soft_fill=PatternFill("solid", fgColor="FEF3C7"),
        yellow_todo_fill=PatternFill("solid", fgColor="FEF9C3"),
        neutral_empty_fill=PatternFill("solid", fgColor="F1F5F9"),
        status_pass_font=Font(name="Calibri", size=10, bold=True, color="166534"),
        status_partial_font=Font(name="Calibri", size=10, bold=True, color="92400E"),
        status_todo_fill=PatternFill("solid", fgColor="EFF6FF"),
        status_todo_font=Font(name="Calibri", size=10, bold=True, color="1E40AF"),
        title_font=Font(name="Calibri", size=13, bold=True, color="133155"),
        subtitle_font=Font(name="Calibri", size=10, italic=True, color="475569"),
        section_font=Font(name="Calibri", size=11, bold=True, color="133155"),
        header_font=Font(name="Calibri", size=10, bold=True, color="FFFFFF"),
        body_font=Font(name="Calibri", size=10, color="0F172A"),
        bold_font=Font(name="Calibri", size=10, bold=True, color="0F172A"),
        code_font=Font(name="Consolas", size=9.5, color="0F172A"),
        thin_side=thin_side,
        thin_border=Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side),
        banner_bottom_border=Border(bottom=Side(style="medium", color="133155")),
    )


def _copy_cell_style(src_cell: Any, dst_cell: Any) -> None:
    if src_cell.has_style:
        dst_cell.font = copy(src_cell.font)
        dst_cell.fill = copy(src_cell.fill)
        dst_cell.border = copy(src_cell.border)
        dst_cell.alignment = copy(src_cell.alignment)
        dst_cell.number_format = src_cell.number_format


def _style_table_header_row(
    ws: Any,
    row_idx: int,
    headers: list[str],
    header_font: Any,
    header_fill: Any,
    thin_border: Any,
    center_cols: set[int] | None = None,
    height: float = 28.0,
) -> None:
    from openpyxl.styles import Alignment

    center_set = center_cols or set()
    for c_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=c_idx, value=text)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(
            horizontal="center" if c_idx in center_set else "left",
            vertical="center",
            wrap_text=True,
        )
    ws.row_dimensions[row_idx].height = height


def _estimate_row_height(
    pairs: list[tuple[Any, float]],
    min_h: float = 24.0,
    max_h: float = 160.0,
    line_h: float = 14.5,
    pad: float = 8.0,
) -> float:
    max_lines = 1
    for val, width in pairs:
        if val is None:
            continue
        text = str(val)
        if not text.strip() or text.startswith("="):
            continue
        eff_w = max(10.0, float(width) - 2.0)
        lines_cnt = 0
        for raw_line in text.splitlines() or [""]:
            lines_cnt += max(1, math.ceil(len(raw_line) / eff_w))
        if lines_cnt > max_lines:
            max_lines = lines_cnt
    return min(max_h, max(min_h, max_lines * line_h + pad))


def _style_sheet_banner(
    ws: Any,
    last_col: int,
    title_text: str,
    subtitle_text: str,
    total_width: float,
    theme: ExcelTheme | None = None,
) -> None:
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    th = theme or build_excel_theme()
    for rng in list(ws.merged_cells.ranges):
        if rng.min_row <= 2 <= rng.max_row or rng.min_row <= 1 <= rng.max_row:
            ws.unmerge_cells(str(rng))
    ws["A1"] = title_text
    ws["A1"].font = th.title_font
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    for c_i in range(1, last_col + 1):
        ws.cell(row=1, column=c_i).border = th.banner_bottom_border
    ws.row_dimensions[1].height = 28

    ws["A2"] = subtitle_text
    ws["A2"].font = th.subtitle_font
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = _estimate_row_height(
        [(subtitle_text, total_width)], min_h=22.0, max_h=80.0
    )
    ws.row_dimensions[3].height = 8

    last_col_let = get_column_letter(last_col)
    ws.merge_cells(f"A1:{last_col_let}1")
    ws.merge_cells(f"A2:{last_col_let}2")


def _apply_sheet_chrome(
    ws: Any,
    freeze_cell: str,
    tab_color: str,
    show_gridlines: bool = True,
) -> None:
    ws.freeze_panes = freeze_cell
    ws.sheet_properties.tabColor = tab_color
    ws.views.sheetView[0].showGridLines = show_gridlines
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = 0.4
    ws.page_margins.right = 0.4
    ws.page_margins.top = 0.45
    ws.page_margins.bottom = 0.45


def _soft_gridlines(color: str = "CBD5E1", width_emu: int = 6350) -> Any:
    from openpyxl.chart.axis import ChartLines
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties

    gl = ChartLines()
    gl.spPr = GraphicalProperties(ln=LineProperties(solidFill=color, w=width_emu))
    return gl


def _axis_line(color: str = "94A3B8", width_emu: int = 9525) -> Any:
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties

    return GraphicalProperties(ln=LineProperties(solidFill=color, w=width_emu))


def _make_data_labels(
    show_val: bool = True,
    pos: str | None = None,
    num_fmt: str | None = None,
) -> Any:
    from openpyxl.chart.label import DataLabelList

    dl = DataLabelList()
    dl.showVal = show_val
    dl.showSerName = False
    dl.showCatName = False
    dl.showPercent = False
    dl.showLegendKey = False
    if pos is not None:
        dl.dLblPos = pos
    if num_fmt is not None:
        dl.numFmt = num_fmt
    return dl


def _finalize_chart_layout(
    chart: Any,
    width: float = 18.5,
    height: float = 11.5,
    legend_pos: str | None = "b",
) -> None:
    chart.width = width
    chart.height = height
    if chart.title is not None:
        chart.title.overlay = False
    if legend_pos is None:
        chart.legend = None
    elif chart.legend is not None:
        chart.legend.position = legend_pos
        chart.legend.overlay = False
    for ax in (chart.x_axis, chart.y_axis):
        ax.delete = False
        if ax.title is not None:
            ax.title.overlay = False
        ax.spPr = _axis_line()
