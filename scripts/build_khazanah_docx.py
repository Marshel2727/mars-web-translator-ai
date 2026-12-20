"""Build MarsTranslator_Khazanah_SINTA2_Draft_v4_MajorRev.docx from the official Khazanah Informatika template.

Reads (read-only):
  - Artikel/Template/template_khazanah_a4_v2.3_id.docx
  - Artikel/sinta2(Khazanah)/manuscript_source_extract.json
  - Artikel/eval_results/sinta2_statistical_analysis.json (verified stats cross-check)
  - Artikel/sinta2(Khazanah)/assets/*.png (7 English 300-DPI PNGs)

Writes:
  - Artikel/sinta2(Khazanah)/MarsTranslator_Khazanah_SINTA2_Draft_v4_MajorRev.docx
  - Artikel/sinta2(Khazanah)/MarsTranslator_Khazanah_SINTA2_Draft.docx (byte-identical copy)
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree
from PIL import Image

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "Artikel" / "Template" / "template_khazanah_a4_v2.3_id.docx"
EXTRACT_PATH = ROOT / "Artikel" / "sinta2(Khazanah)" / "manuscript_source_extract.json"
STATS_JSON_PATH = ROOT / "Artikel" / "eval_results" / "sinta2_statistical_analysis.json"
ASSETS_DIR = ROOT / "Artikel" / "sinta2(Khazanah)" / "assets"
OUTPUT_PATH = ROOT / "Artikel" / "sinta2(Khazanah)" / "MarsTranslator_Khazanah_SINTA2_Draft_v4_MajorRev.docx"
LEGACY_OUTPUT_PATH = ROOT / "Artikel" / "sinta2(Khazanah)" / "MarsTranslator_Khazanah_SINTA2_Draft.docx"

# ---------------------------------------------------------------------------
# XML Namespaces
# ---------------------------------------------------------------------------
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

# A4 usable width matching template margins: 21.00 - 1.29 - 1.29 = 18.42 cm
PAGE_WIDTH_DXA = 11906
PAGE_HEIGHT_DXA = 16838
MARGIN_TOP_DXA = 1080     # 1.91 cm (template)
MARGIN_BOTTOM_DXA = 1800  # 3.17 cm (template Sec 3, clean clearance for footer1.xml)
MARGIN_LEFT_DXA = 734     # 1.29 cm (template)
MARGIN_RIGHT_DXA = 734    # 1.29 cm (template)
HEADER_DXA = 720          # 1.27 cm (template)
FOOTER_DXA = 720          # 1.27 cm (template)

# ---------------------------------------------------------------------------
# Metadata & Verified Text Constants (Symbol-Free Title & Abstract)
# ---------------------------------------------------------------------------
TITLE_EN = (
    "Local-First Technical Documentation Translation System with Deterministic "
    "Token Preservation and Streaming Caching on Consumer GPUs"
)

ABSTRACT_EN = (
    "Cloud translation APIs raise privacy concerns, recurring costs, and syntax corruption "
    "risks when translating technical documentation containing code spans, command flags, URLs, "
    "and markup tags. This study designs, implements, and evaluates MarsTranslator, a "
    "local-first three-tier system combining a Chromium Manifest V3 extension, a FastAPI "
    "backend with WebSocket streaming and deterministic SHA-256 SQLite caching, and a "
    "quantized Gemma 4 E4B model (4.5B effective parameters) served via Ollama on an 8 GB "
    "consumer GPU. Its core originality is a deterministic six-gate quality assurance pipeline "
    "with selective XML entity unescaping, inline-code masking fallback, operator whitespace "
    "restoration, and a context-guarded 215-rule technical glossary. Evaluation spans 375 "
    "automated tests, a locked 500-segment benchmark across three runs at temperature 0.0, a "
    "stock E4B baseline separating backbone capability from prompt tuning, a 215-item glossary "
    "stress suite, a 200-item negative-guard suite, live streaming and subtitle probes, and a "
    "controlled 1,699-node documentation audit. Enabling the quality pipeline raises chrF from "
    "80.77 to 81.00, Token F1 from 82.99 to 83.25, and technical token preservation on 340 "
    "tokenized segments from 0.9564 to 1.0000, eliminating 23 of 25 defective segments (92.0 "
    "percent): all 17 XML protocol defects are cleared, leaving 2 silent untranslated UI "
    "phrases (498 of 500 clean, exact McNemar p = 2.38e-7). Stock E4B outperforms smaller "
    "models, while custom Modelfile tuning maintains comparable quality and cuts fallback rate "
    "3.67 times (14.67 to 4.00 percent). Batch size 10 yields peak throughput (3.97 times "
    "single items), warm caching provides sub-millisecond lookups (0.36 ms per batch, 18.0 ms "
    "for 500 segments, zero GPU calls), WebSocket streaming lowers time to first wave to "
    "3,110.4 ms versus 30,950.2 ms for REST, subtitle translation achieves a 0.1276 real-time "
    "factor, and negative guards produce zero false positives."
)

KEYWORDS_EN = (
    "local-first translation, technical documentation, token preservation, "
    "large language model quantization, streaming caching"
)

FIGURES = [
    (
        1,
        "fig1_research_workflow_en.png",
        "End-to-end research methodology and locked experimental evaluation workflow (N=500, T=0.0, n=3).",
        15.6,
    ),
    (
        2,
        "fig2_system_architecture_en.png",
        "Three-tier local-first system architecture integrating the Chromium Manifest V3 extension, "
        "FastAPI/WebSocket/SQLite WAL backend, and Ollama inference engine.",
        15.8,
    ),
    (
        3,
        "fig3_client_pipeline_en.png",
        "Client-side selective DOM scanning, two-tier client caching (L1 and L2), viewport-prioritized "
        "WebSocket batching, and zero-refresh subtitle overlay pipeline.",
        15.6,
    ),
    (
        4,
        "fig4_qa_fallback_pipeline_en.png",
        "Deterministic six-gate quality assurance, selective XML unescaping, {{CODE_n}} inline-code "
        "masking fallback, and context-guarded glossary pipeline.",
        15.8,
    ),
    (
        5,
        "fig_qa_ablation_en.png",
        "Quality assurance ablation (S1-A vs S1-B, N=500, T=0.0, n=3): (a) point-range plot of chrF "
        "and Token F1 (mean ± SD, n=3) alongside TTPR_all and TTPR_tok; (b) deterministic defect audit "
        "separating XML protocol isolation (17 to 0), pure LLM generative defects (8 to 2 silent "
        "untranslated segments, eval-395 and eval-396; 23 of 25 eliminated, exact McNemar p = 2.38e-7), "
        "and corrupted technical tokens (25 to 0 out of 680).",
        15.8,
    ),
    (
        6,
        "fig_s2_s3_tradeoff_en.png",
        "Multi-model and batch-scaling trade-offs on RTX 4060 8 GB (N=500, T=0.0, n=3): "
        "(a) quality (chrF) versus total inference time per run (s, log scale) and VRAM footprint "
        "across S2-A, stock E4B (S2-A0), and S2-B–S2-E; (b) batch size scaling (BS=1, 5, 10, 20) "
        "showing latency, speedup, and fallback rate trade-offs.",
        15.8,
    ),
    (
        7,
        "fig_streaming_cache_subtitle_en.png",
        "Live system responsiveness and caching efficiency: (a) WebSocket streaming "
        "time-to-first-wave versus single-batch REST latency (20 segments); (b) matched SQLite WAL "
        "cold versus sub-millisecond warm cache lookup (N=500, 0.36 ms/batch) and WebVTT subtitle "
        "translation (45 cues, 180.0 s, RTF=0.1276).",
        15.8,
    ),
]

# ---------------------------------------------------------------------------
# XML & Formatting Helpers
# ---------------------------------------------------------------------------
def cm_to_dxa(cm: float) -> int:
    return int(round(cm * 566.929133858))


def set_paragraph_num_id(p, num_id: int, ilvl: int = 0) -> None:
    pPr = p._p.get_or_add_pPr()
    for old in pPr.findall(qn("w:numPr")):
        pPr.remove(old)
    numPr = OxmlElement("w:numPr")
    ilvl_el = OxmlElement("w:ilvl")
    ilvl_el.set(qn("w:val"), str(ilvl))
    nid_el = OxmlElement("w:numId")
    nid_el.set(qn("w:val"), str(num_id))
    numPr.append(ilvl_el)
    numPr.append(nid_el)
    pPr.append(numPr)


def set_run_font(run, name: str = "Garamond", size_pt: float = 10.0,
                 bold: bool | None = None, italic: bool | None = None,
                 color_rgb: tuple[int, int, int] | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), name)
    rFonts.set(qn("w:hAnsi"), name)
    rFonts.set(qn("w:cs"), name)


TOKEN_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)")


def add_rich_runs(p, text: str, font_name: str = "Garamond", size_pt: float = 10.0,
                  base_bold: bool = False, base_italic: bool = False,
                  code_scale: float = 0.86, color_rgb: tuple[int, int, int] | None = None) -> None:
    """Append runs supporting **bold**, *italic*, and `code` without touching underscores."""
    pos = 0
    for m in TOKEN_RE.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            set_run_font(r, font_name, size_pt, base_bold, base_italic, color_rgb)
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            inner = tok[2:-2]
            if "`" in inner:
                add_rich_runs(p, inner, font_name, size_pt, True, base_italic, code_scale, color_rgb)
            else:
                r = p.add_run(inner)
                set_run_font(r, font_name, size_pt, True, base_italic, color_rgb)
        elif tok.startswith("`") and tok.endswith("`"):
            inner = tok[1:-1]
            r = p.add_run(inner)
            set_run_font(r, "Consolas", max(6.0, round(size_pt * code_scale, 1)), base_bold, False, color_rgb)
        elif tok.startswith("*") and tok.endswith("*"):
            inner = tok[1:-1]
            if "`" in inner:
                add_rich_runs(p, inner, font_name, size_pt, base_bold, True, code_scale, color_rgb)
            else:
                r = p.add_run(inner)
                set_run_font(r, font_name, size_pt, base_bold, True, color_rgb)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        set_run_font(r, font_name, size_pt, base_bold, base_italic, color_rgb)


def clear_paragraph_runs(p) -> None:
    for child in list(p._p):
        if child.tag != qn("w:pPr"):
            p._p.remove(child)


def set_paragraph_spacing(p, before_pt: float = 0, after_pt: float = 0,
                          line_spacing: float = 1.08, align=None, keep_with_next: bool = False) -> None:
    pf = p.paragraph_format
    pf.space_before = Pt(before_pt)
    pf.space_after = Pt(after_pt)
    pf.line_spacing = line_spacing
    if align is not None:
        p.alignment = align
    if keep_with_next:
        pf.keep_with_next = True


def set_paragraph_page_break_before(p) -> None:
    pPr = p._p.get_or_add_pPr()
    if pPr.find(qn("w:pageBreakBefore")) is None:
        pPr.append(OxmlElement("w:pageBreakBefore"))


def _set_cell_width(cell, width_dxa: int) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:tcW")):
        tcPr.remove(old)
    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(width_dxa))
    tcW.set(qn("w:type"), "dxa")
    tcPr.append(tcW)


class DocInserter:
    """Inserts paragraphs, tables, OMML equations, and figures strictly before an anchor XML element."""

    def __init__(self, doc: Document, anchor_el):
        self.doc = doc
        self.anchor_el = anchor_el

    def _new_p(self, style_name: str = "Body Text"):
        from docx.text.paragraph import Paragraph
        p_el = OxmlElement("w:p")
        self.anchor_el.addprevious(p_el)
        p = Paragraph(p_el, self.doc._body)
        if style_name in self.doc.styles:
            p.style = self.doc.styles[style_name]
        return p

    def add_heading1(self, title: str):
        """Native Heading 1 with template numId=4 (%1.) — produces 1., 2., 3., 4., 5."""
        p = self._new_p("Heading 1")
        set_paragraph_spacing(p, before_pt=10, after_pt=3, line_spacing=1.05,
                              align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
        r = p.add_run(title)
        set_run_font(r, "Garamond", 11.0, bold=True)
        return p

    def add_heading2(self, title_with_num: str):
        """Heading 2 with numId=0 to prevent template's broken '%1.' numbering instead of '2.1'."""
        p = self._new_p("Heading 2")
        set_paragraph_num_id(p, 0)
        pPr = p._p.get_or_add_pPr()
        ind = pPr.find(qn("w:ind"))
        if ind is None:
            ind = OxmlElement("w:ind")
            pPr.append(ind)
        ind.set(qn("w:left"), "0")
        ind.set(qn("w:hanging"), "0")
        set_paragraph_spacing(p, before_pt=8, after_pt=2.5, line_spacing=1.05,
                              align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
        r = p.add_run(title_with_num)
        set_run_font(r, "Garamond", 10.0, bold=True, italic=False)
        return p

    def add_heading5(self, title: str):
        """Template Heading 5 (unnumbered) for Persantunan and Daftar Pustaka."""
        p = self._new_p("Heading 5")
        set_paragraph_num_id(p, 0)
        set_paragraph_spacing(p, before_pt=10, after_pt=3, line_spacing=1.05,
                              align=WD_ALIGN_PARAGRAPH.LEFT, keep_with_next=True)
        r = p.add_run(title)
        set_run_font(r, "Garamond", 10.5, bold=True)
        return p

    def add_body(self, text: str, after_pt: float = 4.0, first_line_cm: float = 0.0,
                 size_pt: float = 10.0, align=WD_ALIGN_PARAGRAPH.JUSTIFY, italic: bool = False):
        p = self._new_p("Body Text")
        set_paragraph_spacing(p, before_pt=0, after_pt=after_pt, line_spacing=1.08, align=align)
        if first_line_cm > 0:
            p.paragraph_format.first_line_indent = Cm(first_line_cm)
        add_rich_runs(p, text, "Garamond", size_pt, base_italic=italic)
        return p

    def add_note(self, text: str, after_pt: float = 6.0, size_pt: float = 7.8):
        p = self._new_p("Body Text")
        set_paragraph_spacing(p, before_pt=2.0, after_pt=after_pt, line_spacing=1.04,
                              align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        add_rich_runs(p, text, "Garamond", size_pt, color_rgb=(45, 45, 45))
        return p

    def add_table_caption(self, label: str, text: str):
        """Inf_tableHead style on TOP of table; numId=0 to avoid automatic Indonesian 'Tabel %1.'."""
        p = self._new_p("Inf_tableHead")
        set_paragraph_num_id(p, 0)
        set_paragraph_spacing(p, before_pt=8, after_pt=3, line_spacing=1.05,
                              align=WD_ALIGN_PARAGRAPH.CENTER, keep_with_next=True)
        r_lbl = p.add_run(label + " ")
        set_run_font(r_lbl, "Garamond", 8.5, bold=True)
        add_rich_runs(p, text, "Garamond", 8.5, base_bold=False)
        return p

    def add_figure_block(self, fig_num: int, filename: str, caption: str, width_cm: float = 15.6):
        img_path = ASSETS_DIR / filename
        if not img_path.exists():
            raise FileNotFoundError(f"Missing figure PNG: {img_path}")
        with Image.open(img_path) as im:
            px_w, px_h = im.size
        height_cm = width_cm * (px_h / px_w)

        p_img = self._new_p("inf_figureFrame" if "inf_figureFrame" in self.doc.styles else "Body Text")
        set_paragraph_num_id(p_img, 0)
        set_paragraph_spacing(p_img, before_pt=6, after_pt=2, line_spacing=1.0,
                              align=WD_ALIGN_PARAGRAPH.CENTER, keep_with_next=True)
        r_img = p_img.add_run()
        r_img.add_picture(str(img_path), width=Cm(width_cm), height=Cm(height_cm))

        p_cap = self._new_p("inf_figureCaption")
        set_paragraph_num_id(p_cap, 0)
        set_paragraph_spacing(p_cap, before_pt=1, after_pt=7, line_spacing=1.05,
                              align=WD_ALIGN_PARAGRAPH.CENTER)
        r_lbl = p_cap.add_run(f"Figure {fig_num}. ")
        set_run_font(r_lbl, "Garamond", 8.5, bold=True)
        add_rich_runs(p_cap, caption, "Garamond", 8.5)
        return p_img, p_cap

    def add_equation(self, eq_num: int, eq_title: str, omath_el, var_note: str | None = None):
        """Caption ON TOP + borderless 2-column table with centered editable OMML + right-aligned (n)."""
        p_cap = self._new_p("Body Text")
        set_paragraph_num_id(p_cap, 0)
        set_paragraph_spacing(p_cap, before_pt=5.5, after_pt=1.5, line_spacing=1.04,
                              align=WD_ALIGN_PARAGRAPH.CENTER, keep_with_next=True)
        r_lbl = p_cap.add_run(f"Equation {eq_num}. ")
        set_run_font(r_lbl, "Garamond", 8.5, bold=True)
        r_ttl = p_cap.add_run(eq_title)
        set_run_font(r_ttl, "Garamond", 8.5, bold=False)

        tbl = self.doc.add_table(rows=1, cols=2)
        tbl_el = tbl._tbl
        self.anchor_el.addprevious(tbl_el)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        w_eq_dxa = cm_to_dxa(16.82)
        w_num_dxa = cm_to_dxa(1.60)
        tblPr = tbl_el.tblPr
        for tag in ("w:tblW", "w:tblLayout", "w:tblBorders", "w:tblCellMar"):
            for old in tblPr.findall(qn(tag)):
                tblPr.remove(old)
        tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{w_eq_dxa + w_num_dxa}" w:type="dxa"/>'))
        tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
        tblPr.append(parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
            '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>'
            '</w:tblBorders>'
        ))
        tblPr.append(parse_xml(
            f'<w:tblCellMar {nsdecls("w")}>'
            '<w:top w:w="45" w:type="dxa"/><w:left w:w="40" w:type="dxa"/>'
            '<w:bottom w:w="45" w:type="dxa"/><w:right w:w="40" w:type="dxa"/>'
            '</w:tblCellMar>'
        ))

        tblGrid = tbl_el.tblGrid
        if tblGrid is not None:
            for gc in list(tblGrid):
                tblGrid.remove(gc)
            for wd in (w_eq_dxa, w_num_dxa):
                gc = OxmlElement("w:gridCol")
                gc.set(qn("w:w"), str(wd))
                tblGrid.append(gc)

        row = tbl.rows[0]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))

        c_eq = row.cells[0]
        c_eq.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_width(c_eq, w_eq_dxa)
        p_eq = c_eq.paragraphs[0]
        if "inf_equation" in self.doc.styles:
            p_eq.style = self.doc.styles["inf_equation"]
        set_paragraph_spacing(p_eq, before_pt=1.5, after_pt=1.5, line_spacing=1.0,
                              align=WD_ALIGN_PARAGRAPH.CENTER)
        omp = etree.Element(f"{{{M_NS}}}oMathPara")
        omp_pr = etree.SubElement(omp, f"{{{M_NS}}}oMathParaPr")
        jc = etree.SubElement(omp_pr, f"{{{M_NS}}}jc")
        jc.set(f"{{{M_NS}}}val", "center")
        omp.append(omath_el)
        p_eq._p.append(omp)

        c_num = row.cells[1]
        c_num.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_width(c_num, w_num_dxa)
        p_num = c_num.paragraphs[0]
        if "inf_equation" in self.doc.styles:
            p_num.style = self.doc.styles["inf_equation"]
        set_paragraph_spacing(p_num, before_pt=1.5, after_pt=1.5, line_spacing=1.0,
                              align=WD_ALIGN_PARAGRAPH.RIGHT)
        r_num = p_num.add_run(f"({eq_num})")
        set_run_font(r_num, "Garamond", 10.0)

        if var_note:
            p_var = self._new_p("Body Text")
            set_paragraph_spacing(p_var, before_pt=1.0, after_pt=4.0, line_spacing=1.04,
                                  align=WD_ALIGN_PARAGRAPH.JUSTIFY)
            add_rich_runs(p_var, var_note, "Garamond", 8.8, color_rgb=(35, 35, 35))
        return tbl

    def add_formal_table(self, headers: list[str], rows: list[list[str]],
                         col_widths_cm: list[float], alignments: list,
                         font_pt: float = 7.8, header_font_pt: float | None = None,
                         cell_pad_tb_dxa: int = 44, cell_pad_lr_dxa: int = 48,
                         bold_rows: set[int] | None = None, shade_rows: dict[int, str] | None = None,
                         code_scale: float = 0.88):
        """Three-line formal academic table: horizontal top/header-bottom/bottom borders ONLY."""
        if header_font_pt is None:
            header_font_pt = font_pt
        ncols = len(headers)
        assert len(col_widths_cm) == ncols and len(alignments) == ncols
        tbl = self.doc.add_table(rows=1 + len(rows), cols=ncols)
        tbl_el = tbl._tbl
        self.anchor_el.addprevious(tbl_el)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        widths_dxa = [cm_to_dxa(w) for w in col_widths_cm]
        total_dxa = sum(widths_dxa)

        tblPr = tbl_el.tblPr
        for tag in ("w:tblW", "w:tblLayout", "w:tblBorders", "w:tblCellMar"):
            for old in tblPr.findall(qn(tag)):
                tblPr.remove(old)
        tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_dxa}" w:type="dxa"/>'))
        tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
        tblPr.append(parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
            '<w:left w:val="none"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
            '<w:right w:val="none"/>'
            '<w:insideH w:val="none"/>'
            '<w:insideV w:val="none"/>'
            '</w:tblBorders>'
        ))
        tblPr.append(parse_xml(
            f'<w:tblCellMar {nsdecls("w")}>'
            f'<w:top w:w="{cell_pad_tb_dxa}" w:type="dxa"/>'
            f'<w:left w:w="{cell_pad_lr_dxa}" w:type="dxa"/>'
            f'<w:bottom w:w="{cell_pad_tb_dxa}" w:type="dxa"/>'
            f'<w:right w:w="{cell_pad_lr_dxa}" w:type="dxa"/>'
            '</w:tblCellMar>'
        ))

        tblGrid = tbl_el.tblGrid
        if tblGrid is not None:
            for gc in list(tblGrid):
                tblGrid.remove(gc)
            for wd in widths_dxa:
                gc = OxmlElement("w:gridCol")
                gc.set(qn("w:w"), str(wd))
                tblGrid.append(gc)

        h_row = tbl.rows[0]
        h_trPr = h_row._tr.get_or_add_trPr()
        h_trPr.append(OxmlElement("w:tblHeader"))
        h_trPr.append(OxmlElement("w:cantSplit"))
        for c_idx, h_text in enumerate(headers):
            cell = h_row.cells[c_idx]
            _set_cell_width(cell, widths_dxa[c_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            tcPr = cell._tc.get_or_add_tcPr()
            for old in tcPr.findall(qn("w:tcBorders")):
                tcPr.remove(old)
            tcPr.append(parse_xml(
                f'<w:tcBorders {nsdecls("w")}>'
                '<w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
                '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
                '<w:left w:val="none"/><w:right w:val="none"/>'
                '</w:tcBorders>'
            ))
            tcPr.append(parse_xml(
                f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="F2F2F2"/>'
            ))
            p = cell.paragraphs[0]
            set_paragraph_spacing(p, before_pt=0.5, after_pt=0.5, line_spacing=1.04,
                                  align=alignments[c_idx])
            parts = h_text.split("\n")
            for pi, part in enumerate(parts):
                if pi > 0:
                    p.add_run().add_break()
                add_rich_runs(p, part, "Garamond", header_font_pt, base_bold=True, code_scale=code_scale)

        bold_rows = bold_rows or set()
        shade_rows = shade_rows or {}
        last_idx = len(rows) - 1
        for r_idx, row_data in enumerate(rows):
            row = tbl.rows[r_idx + 1]
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            is_bold = r_idx in bold_rows
            fill = shade_rows.get(r_idx)
            for c_idx, val in enumerate(row_data):
                cell = row.cells[c_idx]
                _set_cell_width(cell, widths_dxa[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP if len(val) > 95 else WD_ALIGN_VERTICAL.CENTER
                tcPr = cell._tc.get_or_add_tcPr()
                if fill:
                    tcPr.append(parse_xml(
                        f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill}"/>'
                    ))
                borders = []
                if is_bold and r_idx > 0:
                    borders.append('<w:top w:val="single" w:sz="4" w:space="0" w:color="808080"/>')
                if r_idx == last_idx:
                    borders.append('<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>')
                if borders:
                    for old in tcPr.findall(qn("w:tcBorders")):
                        tcPr.remove(old)
                    tcPr.append(parse_xml(
                        f'<w:tcBorders {nsdecls("w")}>'
                        + "".join(borders)
                        + '<w:left w:val="none"/><w:right w:val="none"/></w:tcBorders>'
                    ))
                p = cell.paragraphs[0]
                set_paragraph_spacing(p, before_pt=0.4, after_pt=0.4, line_spacing=1.04,
                                      align=alignments[c_idx])
                parts = val.split("\n")
                for pi, part in enumerate(parts):
                    if pi > 0:
                        p.add_run().add_break()
                    add_rich_runs(p, part, "Garamond", font_pt, base_bold=is_bold, code_scale=code_scale)
        return tbl

    def add_reference(self, num: int, ieee_text: str):
        """IEEE reference in inf_bibliography style with numId=0 and hanging indent."""
        p = self._new_p("inf_bibliography")
        set_paragraph_num_id(p, 0)
        pPr = p._p.get_or_add_pPr()
        ind = pPr.find(qn("w:ind"))
        if ind is None:
            ind = OxmlElement("w:ind")
            pPr.append(ind)
        ind.set(qn("w:left"), "480")
        ind.set(qn("w:hanging"), "480")
        tabs = pPr.find(qn("w:tabs"))
        if tabs is None:
            tabs = OxmlElement("w:tabs")
            pPr.append(tabs)
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "left")
        tab.set(qn("w:pos"), "480")
        tabs.append(tab)
        set_paragraph_spacing(p, before_pt=0, after_pt=2.5, line_spacing=1.06,
                              align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        r_num = p.add_run(f"[{num}]\t")
        set_run_font(r_num, "Garamond", 9.0)
        r_txt = p.add_run(ieee_text)
        set_run_font(r_txt, "Garamond", 9.0)
        return p


# ---------------------------------------------------------------------------
# True Editable OMML (Office Math ML) Builders
# ---------------------------------------------------------------------------
def _m(tag: str) -> etree._Element:
    return etree.Element(f"{{{M_NS}}}{tag}")


def m_run(text: str, normal: bool = False) -> etree._Element:
    r = _m("r")
    rPr = _m("rPr")
    if normal:
        rPr.append(_m("nor"))
    r.append(rPr)
    w_rPr = etree.SubElement(r, f"{{{W_NS}}}rPr")
    rf = etree.SubElement(w_rPr, f"{{{W_NS}}}rFonts")
    rf.set(f"{{{W_NS}}}ascii", "Cambria Math")
    rf.set(f"{{{W_NS}}}hAnsi", "Cambria Math")
    sz = etree.SubElement(w_rPr, f"{{{W_NS}}}sz")
    sz.set(f"{{{W_NS}}}val", "20")
    t = _m("t")
    if text.startswith(" ") or text.endswith(" "):
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    r.append(t)
    return r


def m_frac(num_els: list, den_els: list) -> etree._Element:
    f = _m("f")
    num = _m("num")
    for e in num_els:
        num.append(e)
    den = _m("den")
    for e in den_els:
        den.append(e)
    f.append(num)
    f.append(den)
    return f


def m_sub(base_els: list, sub_els: list) -> etree._Element:
    s = _m("sSub")
    e_el = _m("e")
    for x in base_els:
        e_el.append(x)
    sub_el = _m("sub")
    for x in sub_els:
        sub_el.append(x)
    s.append(e_el)
    s.append(sub_el)
    return s


def m_sup(base_els: list, sup_els: list) -> etree._Element:
    s = _m("sSup")
    e_el = _m("e")
    for x in base_els:
        e_el.append(x)
    sup_el = _m("sup")
    for x in sup_els:
        sup_el.append(x)
    s.append(e_el)
    s.append(sup_el)
    return s


def m_nary(symbol: str, sub_els: list | None, sup_els: list | None, body_els: list) -> etree._Element:
    n = _m("nary")
    pr = _m("naryPr")
    ch = _m("chr")
    ch.set(f"{{{M_NS}}}val", symbol)
    pr.append(ch)
    if sub_els is None:
        sh = _m("subHide")
        sh.set(f"{{{M_NS}}}val", "1")
        pr.append(sh)
    if sup_els is None:
        sh = _m("supHide")
        sh.set(f"{{{M_NS}}}val", "1")
        pr.append(sh)
    n.append(pr)
    sub_el = _m("sub")
    if sub_els:
        for x in sub_els:
            sub_el.append(x)
    sup_el = _m("sup")
    if sup_els:
        for x in sup_els:
            sup_el.append(x)
    e_el = _m("e")
    for x in body_els:
        e_el.append(x)
    n.append(sub_el)
    n.append(sup_el)
    n.append(e_el)
    return n


def m_delim(body_els: list, beg: str = "(", end: str = ")") -> etree._Element:
    d = _m("d")
    pr = _m("dPr")
    b = _m("begChr")
    b.set(f"{{{M_NS}}}val", beg)
    en = _m("endChr")
    en.set(f"{{{M_NS}}}val", end)
    pr.append(b)
    pr.append(en)
    d.append(pr)
    e_el = _m("e")
    for x in body_els:
        e_el.append(x)
    d.append(e_el)
    return d


def m_acc(body_els: list, accent_chr: str = "\u0302") -> etree._Element:
    acc = _m("acc")
    pr = _m("accPr")
    ch = _m("chr")
    ch.set(f"{{{M_NS}}}val", accent_chr)
    pr.append(ch)
    acc.append(pr)
    e_el = _m("e")
    for x in body_els:
        e_el.append(x)
    acc.append(e_el)
    return acc


def m_eq_arr(rows_els: list[list]) -> etree._Element:
    arr = _m("eqArr")
    for row in rows_els:
        e_el = _m("e")
        for x in row:
            e_el.append(x)
        arr.append(e_el)
    return arr


def m_omath(children: list) -> etree._Element:
    om = _m("oMath")
    for c in children:
        om.append(c)
    return om


def build_equation_1_ttpr():
    # TTPR = (1/|S|) sum_{i in S} r_i,  where r_i = { |T(x_i) cap T(y_hat_i)| / |T(x_i)| if T(x_i) != empty; 1 if T(x_i) = empty }
    inner_num = [
        m_run("T"),
        m_delim([m_sub([m_run("x")], [m_run("i")])]),
        m_run(" \u2229 ", normal=True),
        m_run("T"),
        m_delim([m_sub([m_acc([m_run("y")], "\u0302")], [m_run("i")])]),
    ]
    inner_den = [m_run("T"), m_delim([m_sub([m_run("x")], [m_run("i")])])]
    piecewise = m_delim([
        m_eq_arr([
            [
                m_frac([m_delim(inner_num, "|", "|")], [m_delim(inner_den, "|", "|")]),
                m_run(",   if ", normal=True),
                m_run("T"),
                m_delim([m_sub([m_run("x")], [m_run("i")])]),
                m_run(" \u2260 \u2205", normal=True),
            ],
            [
                m_run("1", normal=True),
                m_run(",   if ", normal=True),
                m_run("T"),
                m_delim([m_sub([m_run("x")], [m_run("i")])]),
                m_run(" = \u2205", normal=True),
            ],
        ])
    ], beg="{", end="")
    return m_omath([
        m_run("TTPR", normal=True),
        m_run(" = ", normal=True),
        m_frac([m_run("1", normal=True)], [m_delim([m_run("S")], "|", "|")]),
        m_nary(
            "\u2211",
            [m_run("i"), m_run("\u2208", normal=True), m_run("S")],
            None,
            [m_sub([m_run("r")], [m_run("i")])],
        ),
        m_run(",    ", normal=True),
        m_sub([m_run("r")], [m_run("i")]),
        m_run(" = ", normal=True),
        piecewise,
    ])


def build_equation_2_token_f1():
    # Token F1 = { 0 if P + R = 0; 100 * (2PR)/(P+R) otherwise },  P = |H cap G|/|H| (0 if |H|=0),  R = |H cap G|/|G| (0 if |G|=0)
    h_cap_g = [m_delim([m_run("H"), m_run(" \u2229 ", normal=True), m_run("G")], "|", "|")]
    f1_piece = m_delim([
        m_eq_arr([
            [
                m_run("100 \u00d7 ", normal=True),
                m_frac(
                    [m_run("2 \u00b7 ", normal=True), m_run("P"), m_run(" \u00b7 ", normal=True), m_run("R")],
                    [m_run("P"), m_run(" + ", normal=True), m_run("R")],
                ),
                m_run(",   if ", normal=True),
                m_run("P"), m_run(" + ", normal=True), m_run("R"), m_run(" > 0", normal=True),
            ],
            [
                m_run("0", normal=True),
                m_run(",   if ", normal=True),
                m_run("P"), m_run(" + ", normal=True), m_run("R"), m_run(" = 0", normal=True),
            ],
        ])
    ], beg="{", end="")
    return m_omath([
        m_run("Token F1", normal=True),
        m_run(" = ", normal=True),
        f1_piece,
        m_run(",   ", normal=True),
        m_run("P"), m_run(" = ", normal=True),
        m_frac(h_cap_g, [m_delim([m_run("H")], "|", "|")]),
        m_run(" (", normal=True), m_run("0", normal=True), m_run(" if |", normal=True), m_run("H"), m_run("|=0),   ", normal=True),
        m_run("R"), m_run(" = ", normal=True),
        m_frac(
            [m_delim([m_run("H"), m_run(" \u2229 ", normal=True), m_run("G")], "|", "|")],
            [m_delim([m_run("G")], "|", "|")],
        ),
        m_run(" (", normal=True), m_run("0", normal=True), m_run(" if |", normal=True), m_run("G"), m_run("|=0)", normal=True),
    ])


def build_equation_3_chrf():
    return m_omath([
        m_run("chrF", normal=True),
        m_run(" = 100 \u00d7 ", normal=True),
        m_delim([m_run("1 + ", normal=True), m_sup([m_run("\u03b2")], [m_run("2", normal=True)])]),
        m_frac(
            [m_run("chrP", normal=True), m_run(" \u00b7 ", normal=True), m_run("chrR", normal=True)],
            [
                m_sup([m_run("\u03b2")], [m_run("2", normal=True)]),
                m_run(" \u00b7 ", normal=True),
                m_run("chrP", normal=True),
                m_run(" + ", normal=True),
                m_run("chrR", normal=True),
            ],
        ),
        m_run(",   ", normal=True),
        m_run("chrP", normal=True),
        m_run(" = ", normal=True),
        m_frac([m_run("1", normal=True)], [m_run("N")]),
        m_nary("\u2211", [m_run("n=1")], [m_run("N")], [m_sub([m_run("P")], [m_run("n")])]),
        m_run(",   ", normal=True),
        m_run("chrR", normal=True),
        m_run(" = ", normal=True),
        m_frac([m_run("1", normal=True)], [m_run("N")]),
        m_nary("\u2211", [m_run("n=1")], [m_run("N")], [m_sub([m_run("R")], [m_run("n")])]),
    ])


def build_equation_4_speedup():
    return m_omath([
        m_run("Speedup", normal=True),
        m_run(" = ", normal=True),
        m_frac(
            [m_sub([m_run("T")], [m_run("baseline", normal=True)])],
            [m_sub([m_run("T")], [m_run("optimized", normal=True)])],
        ),
    ])


def build_equation_5_rtf():
    return m_omath([
        m_run("RTF", normal=True),
        m_run(" = ", normal=True),
        m_frac(
            [m_sub([m_run("T")], [m_run("translate", normal=True)])],
            [m_sub([m_run("D")], [m_run("video", normal=True)])],
        ),
    ])


# ---------------------------------------------------------------------------
# Verified Table Data (8 Slim Tables, 100% English, Dot Decimals, No Local Paths)
# ---------------------------------------------------------------------------
def get_table_1():
    caption = (
        "Automated functional verification summary across backend (`pytest`) "
        "and browser extension (`vitest`) test suites."
    )
    headers = ["System Layer", "Test Suite Module", "Cases", "Passed", "Pass Rate (%)", "Verified Functional Contract"]
    rows = [
        ["Backend (`pytest`)", "QA Pipeline & Glossary", "41", "41", "100.00", "Selective XML unescaping, operator whitespace restoration, 6 QA gates"],
        ["Backend (`pytest`)", "Glossary v3.0 Rules", "24", "24", "100.00", "215-rule schema, idempotency, protected spans, context and negative guards"],
        ["Backend (`pytest`)", "Translation & Masking Retry", "41", "41", "100.00", "Cache hit/miss, deduplication, chunking, `{{CODE_n}}` masking retry, modes"],
        ["Backend (`pytest`)", "Security, Profiles & GPU Gate", "38", "38", "100.00", "HTTP 422 validation, SHA-256 profile isolation, WAL schema, GPU gate & rollback"],
        ["Backend (`pytest`)", "Native Messaging Host", "26", "26", "100.00", "4-byte framing, action allowlist, stale PID recovery, VRAM unload on stop"],
        ["Backend (`pytest`)", "Evaluation Runner Metrics", "33", "33", "100.00", "chrF, Token F1, 6-class TTPR, p50/p95, live/offline modes, warm-up, repeats"],
        ["Backend (`pytest`)", "QA Defect Audit Comparator", "10", "10", "100.00", "7-category XML vs LLM defect classification including unchanged pass-through"],
        ["Backend (`pytest`)", "WebSocket Streaming & Auth", "16", "16", "100.00", "Stream translate, unauthorized token (4401) and foreign Origin (4403) rejection"],
        ["Backend (`pytest`)", "Live End-to-End Suite", "8", "8", "100.00", "WebVTT 45-cue parser validation, TTFW/RTF metrics, controlled audit export"],
        ["Backend (`pytest`)", "Locked Experiment Scripts", "39", "39", "100.00", "15 experiment runners (1-to-1 parameter verification, dry-run checks)"],
        ["Backend Subtotal", "10 `pytest` suites", "276", "276", "100.00", "All FastAPI, QA/masking, Native Host, and evaluation runner contracts passed"],
        ["Extension (`vitest`)", "UI Components & Auth Bridge", "17", "17", "100.00", "WebVTT/YouTube interception, `postMessage` session auth, Shadow DOM XSS safety"],
        ["Extension (`vitest`)", "Service Worker Gateway", "22", "22", "100.00", "Single localhost gateway, token injection, WS/HTTP cancel, L2 session cache"],
        ["Extension (`vitest`)", "DOM Scanner & Performance", "14", "14", "100.00", "`TreeWalker` + `WeakMap` scanning, code exclusion, deduplication, anti-reflow"],
        ["Extension (`vitest`)", "Client Cache Isolation (L1)", "12", "12", "100.00", "Persistent L1 cache, profile/model isolation, whitespace normalization"],
        ["Extension (`vitest`)", "Shared API Client", "10", "10", "100.00", "Unified client, `AbortSignal` propagation, reconnect resilience, REST contracts"],
        ["Extension (`vitest`)", "YouTube Subtitle Parser", "13", "13", "100.00", "MAIN-world interception, json3/XML/VTT parsers, per-tab opt-in, seek handling"],
        ["Extension (`vitest`)", "Zero-Refresh Video Activation", "6", "6", "100.00", "Passive replay, `video.textTracks`/HLS hooks, CORS, generic DOM observer"],
        ["Extension (`vitest`)", "Timed Caption Overlay", "5", "5", "100.00", "`video.currentTime`-synced overlay, anti-flicker hiding, CC sync, restore"],
        ["Extension Subtotal", "8 `vitest` suites", "99", "99", "100.00", "All MV3 client modules (DOM, subtitles, L1/L2 cache, gateway, UI) passed"],
        ["Combined Total", "18 test suites", "375", "375", "100.00", "Complete automated regression verification prior to empirical evaluation"],
    ]
    widths = [2.45, 4.35, 0.95, 1.00, 1.45, 8.22]
    aligns = [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT,
              WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.LEFT]
    note = (
        "*Notes:* Backend suite size reflects `276` collected tests (`pytest`, exit code 0), including updated "
        "unit tests covering `unchanged` silent pass-through detection. Extension suite size reflects `99` passing "
        "tests across `8` modules (`vitest`, exit code 0). Full test source modules are available in the public repository."
    )
    return caption, headers, rows, widths, aligns, note, {10, 19, 20}, {10: "F7F7F7", 19: "F7F7F7", 20: "EAEAEA"}


def get_table_2():
    caption = (
        "Translation quality and paired statistical tests for QA ablation (`S1-A` vs `S1-B`) and local LLM "
        "comparison including stock E4B baseline (`S2-A0`) on RTX 4060 8 GB (`N=500`, `340` tokenized, `BS=10`, "
        "`T=0.0`, `n=3`)."
    )
    headers = [
        "Config",
        "Model / Variant",
        "chrF\n(n=3 Mean ± SD)",
        "chrF Run #3\n[95% CI]",
        "Token F1\n(n=3 Mean ± SD)",
        "Token F1 Run #3\n[95% CI]",
        "TTPR_tok\n(n=3 Mean ± SD)",
        "Paired p vs Ref\n(Boot / Wilcox)",
    ]
    rows = [
        ["`S1-A`", "`mars-translator-gemma4` (QA-Off)", "80.77 ± 0.11", "80.84 [79.77, 81.88]", "82.99 ± 0.12", "83.10 [82.04, 84.12]", "0.9564 ± 0.0080", "Reference (`S1-A`)"],
        ["`S1-B`", "`mars-translator-gemma4` (QA-On)ᵃ", "81.00 ± 0.17", "81.18 [80.12, 82.23]", "83.25 ± 0.19", "83.45 [82.42, 84.46]", "1.0000 ± 0.0000", "7.00e-4 / 6.95e-5"],
        ["`S2-A`", "`mars-translator-gemma4` (E4B QAT)ᵃᶜ", "81.00 ± 0.17", "81.18 [80.12, 82.23]", "83.25 ± 0.19", "83.45 [82.42, 84.46]", "1.0000 ± 0.0000", "Reference (`S2-A`)"],
        ["`S2-A0`", "`gemma4:e4b-it-qat` (Stock E4B)ᵇᶜ", "81.17 ± 0.17", "81.32 [80.31, 82.33]", "83.16 ± 0.26", "83.42 [82.44, 84.36]", "0.9985 ± 0.0015", "0.5831 / 0.4905"],
        ["`S2-B`", "`gemma4:e2b-it-qat` (E2B QAT)ᵇᶜ", "79.45 ± 0.42", "79.89 [78.83, 80.89]", "81.69 ± 0.65", "82.42 [81.36, 83.43]", "0.9935 ± 0.0051", "0.0026 / 3.49e-5"],
        ["`S2-C`", "`qwen3.5:4b` (4B stock)ᵇ", "77.36 ± 0.15", "77.23 [76.16, 78.27]", "78.92 ± 0.21", "78.72 [77.57, 79.81]", "0.9862 ± 0.0022", "1.00e-4 / 2.76e-21"],
        ["`S2-D`", "`qwen3:8b` (8B stock)ᵇ", "76.89 ± 0.09", "76.99 [75.90, 78.03]", "78.09 ± 0.07", "78.15 [77.04, 79.19]", "0.9932 ± 0.0034", "1.00e-4 / 8.09e-21"],
        ["`S2-E`", "`gemma4:12b-it-qat` (12B QAT)ᵇ", "82.38 ± 0.22", "82.44 [81.38, 83.44]", "83.74 ± 0.16", "83.72 [82.68, 84.74]", "0.9981 ± 0.0017", "2.00e-4 / 1.61e-4"],
    ]
    # Total = 18.42 cm (8 slim columns)
    widths = [1.05, 4.15, 2.00, 2.58, 2.00, 2.58, 1.96, 2.10]
    aligns = [
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER,
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER,
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER,
    ]
    note = (
        "*Notes:* `Mean ± SD` reflects `n=3` repeated runs using sequential `shuffle_seed` values (`42, 43, 44`), "
        "which alter batch composition and yield non-zero SD even at `T=0.0`. Per-item 95% bootstrap confidence "
        "intervals (`B=10,000`, `seed=42`) and two-sided paired tests (bootstrap and zero-excluded tie-corrected "
        "Wilcoxon signed-rank on `chrF`, `N=500`) operate on the canonical saved **Run #3** per-item array because "
        "only Run #3 item vectors are persisted. `TTPR_all` (`n=3`): `S1-A` `0.9703±0.0054`, `S1-B`/`S2-A` `1.0000`, "
        "`S2-A0` `0.9990±0.0010`, `S2-B` `0.9956±0.0034`, `S2-C` `0.9906±0.0015`, `S2-D` `0.9953±0.0023`, `S2-E` "
        "`0.9987±0.0012`. Run #3 `TTPR_tok` 95% CIs (`n=340`): `S1-A` `[0.9344, 0.9753]`, `S1-B`/`S2-A`/`S2-A0`/`S2-E` "
        "`[1.0000, 1.0000]`, `S2-B` `[0.9912, 1.0000]`, `S2-C` `[0.9773, 0.9966]`, `S2-D` `[0.9912, 1.0000]`. "
        "Effect sizes (`d_z`, `chrF`): `S1-B − S1-A = +0.1640` (`Δ=+0.3465`, `TTPR_tok Δ=+0.0444`, `p_boot=3.00e-4`, "
        "`p_wilcox=7.91e-5`); `S2-A − S2-A0 = −0.0248` (`Δ=−0.1409`, non-significant); `S2-A − S2-E = −0.1662` "
        "(`Token F1` non-significant: `p_boot=0.4178`, `p_wilcox=0.4589`). Paired `chrF` vs stock **`S2-A0`** (`N=500`): "
        "`S2-A0 − S2-B = +1.4367` (`p_wilcox=1.00e-5`, `d_z=+0.159`), `− S2-C = +4.0940` (`2.17e-23`, `+0.433`), "
        "`− S2-D = +4.3354` (`6.67e-21`, `+0.423`), `− S2-E = −1.1206` (`0.0025`, `−0.137`). "
        "ᵃ Tuned custom Modelfile (`mars-translator-gemma4:latest`). ᵇ Stock Ollama model using default base prompts. "
        "ᶜ Per [9], `E4B` has `4.5B` effective (`8B` total) and `E2B` has `2.3B` effective (`5B` total) parameters."
    )
    return caption, headers, rows, widths, aligns, note, set(), {1: "F7F7F7", 2: "F7F7F7", 3: "FBFBFB"}


def get_table_3():
    caption = (
        "Inference efficiency, batch fallback stability, and GPU memory profile on NVIDIA GeForce RTX 4060 "
        "Laptop GPU (`8,188 MiB` VRAM, `N=500`, `BS=10`, `T=0.0`, `n=3` repeated runs)."
    )
    headers = [
        "Config",
        "Seg/s\n(n=3)",
        "Tok/s\n(n=3)",
        "Batch p50\n(ms)",
        "Batch p95\n(ms)",
        "Fallback\n(%, n=3)",
        "Failsafe\n(%, n=3)",
        "Peak VRAM\n(MiB, n=3)",
        "GPU\n(%)",
    ]
    rows = [
        ["`S1-A` (QA-Off)ᵃ", "1.16 ± 0.20", "62.07 ± 3.97", "8,678.5 ± 1,495.3", "11,887.6 ± 2,320.9", "0.00 ± 0.00", "0.00 ± 0.00", "3,254.0 ± 368.9", "100"],
        ["`S1-B` (QA-On)ᵃ", "1.40 ± 0.01", "66.59 ± 0.13", "6,852.8 ± 123.7", "9,676.3 ± 197.8", "4.00 ± 0.00", "0.00 ± 0.00", "3,041.0 ± 0.0", "100"],
        ["`S2-A` (Tuned E4B)", "1.40 ± 0.01", "66.59 ± 0.13", "6,852.8 ± 123.7", "9,676.3 ± 197.8", "4.00 ± 0.00", "0.00 ± 0.00", "3,041.0 ± 0.0", "100"],
        ["`S2-A0` (Stock E4B)", "0.99 ± 0.15", "52.27 ± 4.92", "9,665.9 ± 2,466.5", "16,343.0 ± 1,462.6", "14.67 ± 2.31", "0.13 ± 0.12", "2,993.0 ± 0.0", "100"],
        ["`S2-B` (Stock E2B)", "1.40 ± 0.02", "112.12 ± 0.48", "7,223.9 ± 63.6", "8,941.6 ± 127.6", "80.67 ± 5.77", "0.20 ± 0.20", "1,625.0 ± 0.0", "100"],
        ["`S2-C` (`qwen3.5:4b`)", "1.10 ± 0.04", "65.34 ± 0.50", "7,651.8 ± 468.5", "16,261.3 ± 534.1", "33.33 ± 4.62", "0.20 ± 0.20", "2,879.0 ± 0.0", "100"],
        ["`S2-D` (`qwen3:8b`)", "0.76 ± 0.01", "43.24 ± 0.80", "12,720.6 ± 383.3", "17,709.3 ± 742.1", "9.33 ± 4.16", "0.13 ± 0.12", "5,575.0 ± 51.5", "100"],
        ["`S2-E` (`gemma4:12b`)ᵇ", "0.22 ± 0.02", "10.07 ± 0.69", "43,550.3 ± 3,541.6", "68,409.0 ± 6,528.4", "3.33 ± 2.31", "0.00 ± 0.00", "5,874.7 ± 67.0", "70"],
    ]
    # Total = 18.42 cm (9 slim columns)
    widths = [2.98, 1.68, 1.88, 2.52, 2.56, 1.80, 1.72, 2.28, 1.00]
    aligns = [
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER,
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER,
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER,
    ]
    note = (
        "*Notes:* `Peak VRAM` reports total device `nvidia-smi` peak (`MiB`); Ollama process allocations are "
        "`2,842.1` (`S1-A`/`S1-B`/`S2-A`), `2,824.6` (`S2-A0`), `1,472.3` (`S2-B`), `2,761.7` (`S2-C`), "
        "`5,319.8` (`S2-D`), and `5,658.3 MiB` (`S2-E`). Mean total elapsed time per run (`s`, `n=3`): "
        "`S1-A` `438.65±74.07`, `S1-B`/`S2-A` `358.43±2.24`, `S2-A0` `515.82±85.38`, `S2-B` `356.62±6.31`, "
        "`S2-C` `453.60±18.35`, `S2-D` `654.86±11.84`, and `S2-E` `2,311.62±176.71`. "
        "ᵃ `S1-A` elapsed times varied across runs (`509.67 → 444.41 → 361.87 s`; `58.19 → 61.91 → 66.12 tok/s`; "
        "`0` fallback calls) due to Windows host/thermal throughput fluctuation, whereas `S1-B` remained stable "
        "(`356.86–361.00 s`, `2` fallback calls). "
        "ᵇ `S2-E` executes under partial GPU offload (`70%` GPU / `30%` host RAM), producing a `6.45×` slowdown "
        "relative to `S2-A`."
    )
    return caption, headers, rows, widths, aligns, note, set(), {1: "F7F7F7", 2: "F7F7F7", 3: "FBFBFB"}


def get_table_4():
    caption = (
        "Deterministic defect audit comparing `QA-Off` (`S1-A`) and `QA-On` (`S1-B`) on the "
        "main evaluation corpus (`N=500`, `680` total technical tokens, Run #3)."
    )
    headers = ["Metric / Defect Category", "`QA-Off` (`S1-A`)", "`QA-On` (`S1-B`)", "Exact McNemar / Delta"]
    rows = [
        ["Total Evaluated Segments", "500", "500", "—"],
        ["Clean & Intact Segments (defect-free)", "475 (95.00%)", "498 (99.60%)", "+23 (+4.60 pp), **`p = 2.38e-7`**"],
        ["Defective Segments (≥ 1 Real Defect)", "25 (5.00%)", "2 (0.40%)", "−23 (−4.60 pp; **92.0% eliminated**)"],
        ["Origin: XML Protocol Isolation Defectsᵃ", "17 (3.40%)", "0 (0.00%)", "−17 (−3.40 pp)"],
        ["Origin: Pure LLM Generative Defectsᵇ", "8 (1.60%)", "2 (0.40%)", "−6 (−1.20 pp; 2 silent remain)"],
        ["Final Fail-Safe Reversions (Source Returned)", "0 (0.00%)", "0 (0.00%)", "0 (0.00 pp)"],
        ["Total Technical Tokens in Corpus", "680", "680", "—"],
        ["Corrupted / Drifted Technical Tokens", "25", "0", "−25 (22 corr. + 3 ws.; 100.0% cleared)"],
        ["Perfect TTPR on Tokenized Subset (`n=340`)", "321 (94.41%)", "340 (100.00%)", "+19 discordant, **`p = 3.81e-6`**"],
        ["Sub-category: XML Entity / `<item>` Tag Leak", "17", "0", "−17"],
        ["Sub-category: Corrupted / Missing Tech Tokenᶜ", "16", "0", "−16"],
        ["Sub-category: Operator Whitespace Drift", "3", "0", "−3"],
        ["Sub-category: Internal Prompt Leakage", "0", "0", "0"],
        ["Sub-category: CJK Character Contamination", "0", "0", "0"],
        ["Sub-category: Empty Output", "0", "0", "0"],
        ["Sub-category: Silent Untranslated Outputᵈ", "2", "2", "0 (`eval-395`, `eval-396`)"],
        ["Batch Fallback Retry Calls (out of 50 batches)", "0 (0.00%)", "2 (4.00%)", "+2 (+4.00 pp)"],
    ]
    widths = [7.62, 2.90, 2.90, 5.00]
    aligns = [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT,
              WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.LEFT]
    note = (
        "*Notes:* Exact two-sided McNemar p-values use binomial tail sums on discordant pairs (`23` pairs for "
        "defect-free rate, `498/500` vs `475/500`, `p = 2.3842e-07`; `19` pairs for perfect TTPR on tokenized "
        "items, `p = 3.8147e-06`). ᵃ XML protocol isolation defects (`17` items): `eval-54`, `eval-76`, `eval-179`, "
        "`eval-190`, `eval-214`, `eval-222`, `eval-225`, `eval-275`, `eval-320`, `eval-323`, `eval-324`, `eval-325`, "
        "`eval-346`, `eval-418`, `eval-441`, `eval-442`, `eval-494`. ᵇ Pure LLM generative defects (`8` in `S1-A`): "
        "`eval-55`, `eval-168`, `eval-202`, `eval-203`, `eval-221`, `eval-271`, `eval-395`, `eval-396`; `2` persist "
        "in `S1-B` (`eval-395`, `eval-396`). ᶜ *Category Overlap:* `13` items simultaneously trigger XML leak and "
        "corrupted technical token counts under `QA-Off`, so sub-category totals exceed `25` unique segments. "
        "ᵈ Both `eval-395` and `eval-396` are short UI phrases lacking technical tokens returned verbatim in English."
    )
    return caption, headers, rows, widths, aligns, note, {1, 8}, {1: "F7F7F7", 8: "F7F7F7"}


def get_table_5():
    caption = (
        "Post-translation glossary v3.0 evaluation (`215` enabled rules): controlled replay (`N=215`), "
        "live end-to-end ablation (`N=215`), and negative-guard safety audit (`N=200`)."
    )
    headers = [
        "Evaluation Block / Condition", "N", "Rules\nFired", "Target Term\nAcc. (%)",
        "chrF\n(0–100)", "Token F1\n(0–100)", "TTPR\n(0–1)",
        "Regressions /\nFalse Positives", "Significance / Latency Summary",
    ]
    rows = [
        ["**Block A — Replay** (`G-Off`, no glossary)", "215", "0 / 215", "0.00", "80.28", "82.90", "0.9953", "1 token regr.", "Offline deterministic error replay"],
        ["**Block A — Replay** (`G-On`, 215 rules)", "215", "215 / 215", "100.00", "100.00", "100.00", "1.0000", "0 regressions", "`ΔchrF = +19.72`, `ΔF1 = +17.10`"],
        ["**Block B — Live E2E** (`G-Off`, `T=0.0`)ᵃ", "215", "0 / 215", "92.56\n(199/215)", "63.19\n[61.09, 65.32]", "67.02\n[64.78, 69.25]", "1.0000", "0 regressions", "Elapsed `102.13 s` (`22` calls, `4,335` tok)"],
        ["**Block B — Live E2E** (`G-On`, `T=0.0`)ᵃ", "215", "2 / 215", "93.49\n(201/215)", "63.25\n[61.16, 65.38]", "67.10\n[64.90, 69.34]", "1.0000", "0 regressions", "Elapsed `77.53 s` (`22` calls, `4,335` tok)"],
        ["**Block B — Live Delta** (`G-On − G-Off`)ᵇ", "215", "+2", "+0.93 pp\n(+2 items)", "+0.0616", "+0.0837", "0.0000", "0", "McNemar `p=0.500`; boot `p=0.251` (chrF), `p=0.253` (F1); Wilcox `p=0.180`"],
        ["**Block C — Negative Guards** (11 cat.)", "200", "0 / 200", "—", "—", "—", "—", "**0 / 200 FP**", "**FPR = 0.00%**, **Spec. = 100.00%**; mean `0.0171 ms`, p50 `0.0151 ms`, p95 `0.0227 ms`, max `0.0958 ms`"],
    ]
    widths = [3.62, 0.72, 1.30, 1.60, 1.85, 1.85, 1.05, 1.85, 4.58]
    aligns = [
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER,
        WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
        WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT,
    ]
    note = (
        "*Notes:* ᵃ Identical LLM call counts (`22`) and decode tokens (`4,335`) between `G-Off` and `G-On` confirm "
        "that the wall-clock gap (`102.13` vs `77.53 s`) reflects host/GPU run-to-run throughput variance rather than "
        "glossary processing (`3.54 ms` total across `200` negative-guard items). Lower `chrF` on the glossary stress "
        "corpus (`63.25`) relative to the main evaluation corpus (`81.18`) stems from synthetic template targets "
        "(`expected_glossary_target`) averaging longer than hypotheses (`88.45` vs `79.04` chars; `Δ=+9.41` vs "
        "`−0.83` chars on the main corpus). "
        "ᵇ Only `glossary-135` (`N+1 Query`) and `glossary-196` (`Backbone`) changed under `G-On`. Of the **14 remaining "
        "exact-match misses** (`201/215`), `6` are case-only differences (`207/215 = 96.28%` case-insensitive), "
        "`2` are word-order inversions (`Discord Server`, `Headless Mode`), `1` is a KBBI orthographic variant "
        "(`Otentikasi` vs `Autentikasi`), and `5` are valid Indonesian paraphrases/affixations. Block C spans `11` "
        "categories (`everyday_ambiguous` `67`, `context_none_veto` `50`, `valid_indonesian_tech` `27`, "
        "`protected_span_idempotency` `15`, and `41` other protected spans), all at `0%` FPR."
    )
    return caption, headers, rows, widths, aligns, note, set(), {5: "F7F7F7"}


def get_table_6():
    caption = (
        "Batch size scaling (`S3`: `BS=1, 5, 10, 20`) and matched SQLite WAL cache efficiency (`S4`: Cold vs Warm "
        "at `BS=10`) on `mars-translator-gemma4:latest` (`N=500`, `T=0.0`)."
    )
    headers = [
        "Scenario /\nConfiguration", "Total Time (s)", "Batch p50\n(ms)", "Batch p95\n(ms)",
        "Item p50\n(ms)", "Item p95\n(ms)", "Throughput\n(seg/s)", "Speed\n(tok/s)",
        "Fallback\n(%)", "chrF", "Comparison /\nLookup Note",
    ]
    rows = [
        ["`S3-BS1` (`BS=1`, `n=3`)ᵃ", "1,424.04 ± 171.97", "2,908.3", "4,129.7", "2,908.3", "4,129.7", "0.35 ± 0.05", "54.27 ± 2.27", "0.40 ± 0.00", "81.33 ± 0.11", "1.00× (ref)"],
        ["`S3-BS5` (`BS=5`, `n=3`)", "411.87 ± 73.90", "3,950.9", "6,151.3", "790.2", "1,230.2", "1.24 ± 0.20", "65.94 ± 3.69", "3.00 ± 1.00", "81.30 ± 0.32", "3.46× vs BS-1"],
        ["`S3-BS10` / `S1-B` (`BS=10`, `n=3`)", "358.43 ± 2.24", "6,852.8", "9,676.3", "685.3", "985.3", "1.40 ± 0.01", "66.59 ± 0.13", "4.00 ± 0.00", "81.00 ± 0.17", "**3.97×** vs BS-1"],
        ["`S3-BS20` (`BS=20`, `n=3`)", "423.06 ± 66.99", "16,099.7", "22,587.5", "805.0", "1,143.5", "1.20 ± 0.21", "62.35 ± 4.45", "8.00 ± 0.00", "80.65 ± 0.16", "3.37× vs BS-1"],
        ["`S4-Cold-Matched` (`n=1`, empty DB)ᵇ", "432.96", "8,176.2", "13,201.2", "817.6", "1,344.6", "1.16", "59.73", "4.00", "80.92", "52 Ollama calls"],
        ["`S4-Warm` (`n=3`, 500/500 hit)ᵇᶜ", "0.0180 ± 0.0017", "0.31", "0.49", "0.03", "0.05", "28,419 ± 3,058", "0 calls", "0.00 ± 0.00", "80.96 ± 0.00", "**0.36 ms/batch**"],
    ]
    widths = [3.12, 2.02, 1.24, 1.32, 1.08, 1.12, 2.02, 1.50, 1.28, 1.48, 2.24]
    aligns = [
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
        WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
        WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT,
        WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.CENTER,
    ]
    note = (
        "*Notes:* `S3-BS10` delivers peak throughput (`1.40 seg/s`), lowest per-item latency, and tightest variance "
        "(`SD = 2.24 s`), whereas `BS=20` doubles fallback rate (`8.00%`). ᵃ `S3-BS1` executed under an identical-weight "
        "text Modelfile alias (`mars-translator-gemma4-text:latest`). ᵇ Matched cold-to-warm pair executed sequentially "
        "on the same empty-to-populated SQLite WAL database (`50` batches, `BS=10`, `eval-395` returned `unchanged` in "
        "cold and was intentionally not cached; on the first warm pass it triggered 1 retry call, `10` tokens / `0.919 s`, "
        "producing `\"Squash dan gabungkan pull request\"`, `chrF 22.78→40.86`, lifting overall `chrF 80.92→80.96` and "
        "`F1 82.99→83.07`; `499/500` outputs are byte-identical). ᶜ Subsequent clean `S4-Warm` (`n=3`) recorded "
        "`500/500` hits, `0` Ollama calls/tokens, `ΔchrF=0.0000`, `ΔF1=0.0000`, and `18.0 ms` mean total (`0.36 ms/batch`; "
        "last run `16.0 ms` / `0.32 ms/batch`). For technical reference only, the cold-to-warm wall-clock ratio is "
        "`432.956 s / 0.018 s` (`~24,053×` mean; `~27,060×` last run), though sub-millisecond lookup latency (`0.36 ms/batch`, "
        "`0` GPU calls) is the primary operational metric. `TTPR_tok` is `1.0000` for `BS=5/10/20`, `S4-Cold-Matched`, "
        "and `S4-Warm`, and `0.9990±0.0017` for `BS=1`."
    )
    return caption, headers, rows, widths, aligns, note, set(), {2: "F7F7F7", 5: "F7F7F7"}


def get_table_7():
    caption = (
        "Live end-to-end verification: API/WebSocket streaming (`E2E-1`–`E2E-8`), WebVTT subtitle translation "
        "(`45` cues / `180.0 s`), controlled Session-1 documentation audit (`6` sites, `1,699` DOM nodes), "
        "and 3-site cold viewport latency."
    )
    headers = ["Block / Code", "Target / Protocol / Scope", "Measured Outcome", "Latency / Timing Metric", "Quality / Safety Integrity", "Status"]
    rows = [
        ["**A: `E2E-1`–`E2E-3`**", "Auth & Origin guards (HTTP REST)", "Missing/bad token `401`; foreign Origin `403`", "`35.7` / `11.3` / `1.5 ms`", "Strict loopback security enforced", "PASS"],
        ["**A: `E2E-4`**", "Health endpoint (GPU gate)", "HTTP `200`, `status=ok`, `gpu=True`", "`290.8 ms`", "`size_vram = 2,868.6 MiB` (`100%` GPU)", "PASS"],
        ["**A: `E2E-5`**", "REST batch (`BS=20`, single cold call)ᵃ", "`20 / 20` tokenized segments", "Total **`30,950.2 ms`**", "All items intact", "PASS"],
        ["**A: `E2E-6`**", "WebSocket stream (`micro_batch=5`, 4 waves)ᵃ", "`20 / 20` items streamed progressively", "TTFW **`3,110.4 ms`** (`9.95×` vs REST); total `12,560.2 ms` (`2.46×`)", "Zero dropped segments", "PASS"],
        ["**A: `E2E-7`**", "Invalid model switch guard", "HTTP `404` rejected cleanly", "`15.2 ms`", "Active model preserved (rollback safe)", "PASS"],
        ["**A: `E2E-8`**", "Cache hit & SHA-256 profile invalidation", "Repeat hit (`5` entries); `T: 0.0→0.1` miss (`10` entries)", "Warm hit **`3.6 ms`**", "Zero cross-profile contamination", "PASS"],
        ["**B: `SUB-1`**", "WebVTT (`45` cues, `180.0 s`, cold, chunk `15`)", "Full subtitle translation", "**`22.96 s`**, **`RTF = 0.1276`**", "Timestamp `100.00%`, `TTPR = 1.0000`", "PASS"],
        ["**B: `SUB-2`**", "WebVTT (`45` cues, `180.0 s`, warm)", "Cached subtitle replay", "**`0.01 s`**, **`RTF = 0.0000`**", "Timestamp `100.00%`, `TTPR = 1.0000`", "PASS"],
        ["**C: Session 1**", "6 official documentation sites (cached)ᵇ", "`1,699` nodes (`74,740` EN → `83,299` ID chars, ratio `1.1145`)", "Mean `7.5` words/node (med. `5`, max `61`)", "`0` XML / `0` CJK / `0` fail-safe; `14/14` tokens (`TTPR=1.0000`)", "PASS"],
        ["**C: Wave Log**", "Live Ollama wave inference (Session 1)", "`673 / 701` HTTP `200` (`28` cancelled on nav)", "Mean `1,528.1 ms`, **`p50=1,078.1 ms`**, **`p95=4,000.5 ms`**", "Min `57.7 ms`, Max `16,291.9 ms`", "PASS"],
        ["**D: `WEB-1`–`WEB-3`**", "3-site cold viewport latency (live DOM)ᶜ", "Python (`244`/`263`), FastAPI (`190`/`82`), Docker (`178`/`241`)", "`22.86 s` / `15.96 s` / `8.07 s`", "`0%` code corruption; SPA UI intact", "PASS"],
    ]
    widths = [2.35, 3.60, 3.70, 3.85, 3.92, 1.00]
    aligns = [
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT,
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER,
    ]
    note = (
        "*Notes:* ᵃ `E2E-6` progressive streaming lowers TTFW by `9.95×`, whereas the `2.46×` total-time difference "
        "vs `E2E-5` reflects batch decomposition (`4` waves of `micro_batch=5` avoiding the long `BS=20` prompt/decode "
        "tail). ᵇ Controlled Session-1 breakdown (single SHA-256 profile): Python Docs `asyncio` (`26` nodes), "
        "FastAPI Docs `path-params` (`591`), Docker Docs `best-practices` (`306`), MDN Web Docs `Using Fetch` (`230`), "
        "TypeScript Docs `Narrowing` (`88`), and Ollama Docs (`458`; `10` tokenized). Length buckets: `1–2` words "
        "(`403`), `3–5` (`554`), `6–15` (`552`), `16–30` (`147`), `>30` (`43`). ᶜ Columns show `(translated nodes / "
        "protected code blocks)` across three live documentation sites (Python `asyncio-task`, FastAPI `path-params`, "
        "Docker `best-practices`). Uncontrolled personal browsing sessions are excluded from all aggregations."
    )
    return caption, headers, rows, widths, aligns, note, set(), {3: "F7F7F7", 6: "F7F7F7", 8: "F7F7F7", 10: "FBFBFB"}


def get_table_8():
    caption = (
        "Qualitative before-and-after comparison (`QA-Off` vs `QA-On`) across six representative segments "
        "(five resolved cases and one persistent silent untranslated limitation; truncated with `[...]`)."
    )
    headers = [
        "ID", "Source (EN) & Key Token(s)", "`S1-A` (`QA-Off`)", "`S1-B` (`QA-On`)",
        "TTPR / chrF\nOff → On", "Audit Note",
    ]
    rows = [
        [
            "`eval-76`",
            "[...] written as `Array<number>`, [...]. [...] syntax `T<U>` [...].",
            "[...] ditulis sebagai `Array&lt;number&gt;`, [...]. [...] sintaks `T&lt;U&gt;` [...].",
            "[...] ditulis sebagai `Array<number>`, [...]. [...] sintaks `T<U>` [...].",
            "0.60→1.00\n82.44→86.64",
            "XML entity leak corrupted generic types; selective unescaping restored `<...>`.",
        ],
        [
            "`eval-55`",
            "A `Future-like` object that runs a Python coroutine. Not thread-safe.",
            "Objek yang mirip `Future` yang menjalankan coroutine Python. Tidak aman untuk thread.",
            "Objek `Future-like` yang menjalankan coroutine Python. Tidak aman untuk thread.",
            "0.00→1.00\n69.62→80.09",
            "Pure LLM dropped `-like`; `{{CODE_n}}` masking fallback rescued exact token.",
        ],
        [
            "`eval-168`",
            "[...] It is sufficient to check `sys.prefix!= sys.base_prefix` to determine [...].",
            "[...] Cukup periksa `sys.prefix != sys.base_prefix` untuk menentukan [...].",
            "[...] Cukup periksa `sys.prefix!= sys.base_prefix` untuk menentukan [...].",
            "0.80→1.00\n94.64→94.64",
            "Operator spacing drifted before `!=`; restoration recovered exact source spacing.",
        ],
        [
            "`eval-54`",
            "Use reflog to find a better common ancestor between <upstream> and <branch> [...].",
            "Gunakan reflog untuk menemukan leluhur bersama [...] antara `&lt;upstream&gt;` dan `&lt;branch&gt;` [...].",
            "Gunakan reflog untuk menemukan Common Ancestor [...] antara `<upstream>` dan `<branch>` [...].",
            "1.00→1.00\n64.14→75.30",
            "Unbackticked placeholders leaked as `&lt;`/`&gt;`; restored cleanly in `QA-On`.",
        ],
        [
            "`eval-28`",
            "For Windows, [...] `--device` option is in the form of `--device=<IdType>/<Id>`.",
            "Untuk Windows, [...] opsi `--device` adalah dalam bentuk `--device=<IdType>/<Id>`.",
            "Untuk Windows, [...] opsi `--device` adalah dalam bentuk `--device=<IdType>/<Id>`.",
            "1.00→1.00\n91.90→91.90",
            "Control case: CLI flag and placeholder preserved verbatim in both modes.",
        ],
        [
            "`eval-395`",
            "Squash and merge pull request *(no technical tokens)*",
            "Squash and merge pull request",
            "Squash and merge pull request",
            "1.00→1.00\n22.78→22.78",
            "**Remaining defect:** silent untranslated UI phrase bypassed token-based QA gate.",
        ],
    ]
    widths = [1.22, 4.10, 4.05, 4.05, 1.80, 3.20]
    aligns = [
        WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT,
        WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT,
    ]
    note = (
        "*Notes:* Verbatim Indonesian hypothesis excerpts serve solely as raw experimental quotes under English "
        "headers and notes. A second short UI phrase without technical tokens, `eval-396` (`\"Step over next "
        "function call\"`, `chrF=8.64`, `TTPR=1.00`), exhibited the same persistent silent untranslated behavior "
        "under both `QA-Off` and `QA-On` (accounting for the `2` remaining defects in Table 4)."
    )
    return caption, headers, rows, widths, aligns, note, set(), {5: "FFF4F4"}


# ---------------------------------------------------------------------------
# Indonesian Academic Prose — Results, Discussion (mechanism-focused), Conclusion (2 paragraphs)
# ---------------------------------------------------------------------------
RESULTS_3_1_OPEN = (
    "Sebelum eksperimen empiris dijalankan, seluruh kontrak fungsional MarsTranslator diverifikasi melalui "
    "pengujian terotomasi yang dirangkum pada Table 1. Sebanyak 18 modul uji yang mencakup 276 kasus uji backend "
    "(`pytest`) dan 99 kasus uji ekstensi peramban MV3 (`vitest`) lulus 100.00% (375/375 kasus), termasuk uji "
    "regresi klasifikasi status `unchanged` untuk kegagalan terjemah diam-diam."
)

RESULTS_3_1_ABLATION = (
    "Evaluasi ablasi terkunci pada korpus `eval.jsonl` (`N=500`, `340` segmen bertoken teknis, `BS=10`, `T=0.0`, "
    "`n=3` pengulangan dengan `shuffle_seed` `42, 43, 44`) disajikan pada Table 2, Table 3, dan Figure 5. "
    "Pengaktifan pipeline QA deterministik (`S1-B`) meningkatkan rerata `chrF` (Equation (3)) dari `80.77 ± 0.11` "
    "menjadi `81.00 ± 0.17`, `Token F1` (Equation (2)) dari `82.99 ± 0.12` menjadi `83.25 ± 0.19`, serta `TTPR` "
    "(Equation (1)) pada 340 segmen bertoken dari `0.9564 ± 0.0080` menjadi `1.0000 ± 0.0000`. Pada larik item "
    "Run #3, peningkatan `S1-B` atas `S1-A` signifikan secara statistik pada `chrF` (`p_boot = 7.00e-4`, Wilcoxon "
    "`p = 6.95e-5`, `d_z = +0.1640`), `Token F1` (`p_boot = 0.0019`, Wilcoxon `p = 2.83e-4`), dan `TTPR` bertoken "
    "(`p_boot = 3.00e-4`, Wilcoxon `p = 7.91e-5`). Dari sisi waktu eksekusi pada Table 3, pengulangan `S1-A` tanpa "
    "`fallback` justru mengalami fluktuasi tajam (`509.67 → 444.41 → 361.87 s`; `58.19 → 61.91 → 66.12 tok/s`) "
    "akibat *thermal throttling* atau beban host Windows sebelum konvergen mendekati laju stabil `S1-B` "
    "(`356.86–361.00 s`, meskipun `S1-B` memicu `2` *fallback* batch)."
)

RESULTS_3_1_MODELS = (
    "Pembandingan enam konfigurasi model lokal pada RTX 4060 8 GB (Table 2, Table 3, dan Figure 6) memisahkan "
    "secara tegas kontribusi arsitektur Gemma 4 E4B QAT dari rekayasa `Modelfile`. Tanpa `Modelfile` khusus, "
    "baseline *stock* **`S2-A0`** (`gemma4:e4b-it-qat`) sudah mengungguli `S2-B` (`+1.4367` `chrF`, "
    "`p_wilcox = 1.00e-5`), `S2-C` (`+4.0940`, `2.17e-23`), dan `S2-D` (`+4.3354`, `6.67e-21`). Sementara itu, "
    "kualitas terjemahan `S2-A` ber-`Modelfile` tidak berbeda signifikan dari `S2-A0` (`ΔchrF = −0.1409`, "
    "`p_boot = 0.5831`, `p_wilcox = 0.4905`, `d_z = −0.0248`), tetapi `Modelfile` memangkas rasio *fallback* "
    "**`3.67×`** (dari `14.67 ± 2.31%` menjadi `4.00 ± 0.00%`), menurunkan *fail-safe* akhir ke `0.00%`, serta "
    "menekan latensi batch `p50` dan `p95` (`9,665.9 → 6,852.8 ms` dan `16,343.0 → 9,676.3 ms`). Varian terkecil "
    "`S2-B` (`gemma4:e2b-it-qat`) memicu *fallback* `80.67 ± 5.77%`, sedangkan `S2-E` (`gemma4:12b-it-qat`) "
    "mencatat `chrF` tertinggi (`82.38 ± 0.22`) tetapi melambat `6.45×` akibat *partial GPU offload* (`70%` GPU)."
)

RESULTS_3_1_DEFECTS = (
    "Audit cacat deterministik pada Table 4 mengidentifikasi 25 segmen rusak pada `S1-A` (`475/500` bersih, "
    "`95.00%`): 17 cacat protokol isolasi XML (`3.40%`, termasuk 13 segmen bertumpang tindih dengan kerusakan "
    "token teknis) dan 8 cacat generatif murni LLM (`1.60%`). Aktivasi `S1-B` mengeliminasi seluruh 17 cacat XML, "
    "seluruh 25 token teknis rusak dari 680 token korpus, serta 6 dari 8 cacat generatif LLM—menurunkan total "
    "cacat dari 25 menjadi **2 segmen** (**`23/25`** atau **`92.0%`** tereliminasi, **`498/500`** bersih / "
    "`99.60%`). Dua segmen yang tersisa (`eval-395` dan `eval-396`) merupakan frasa UI pendek tanpa token teknis "
    "yang dikembalikan utuh dalam bahasa Inggris (`Silent Untranslated Output: 2 → 2`). Uji McNemar eksak dua sisi "
    "mengonfirmasi signifikansi perbaikan tingkat bebas cacat (`23` pasangan diskordan, **`p = 2.38e-7`**) maupun "
    "`TTPR` sempurna pada subhimpunan bertoken (`321/340` ke `340/340`, **`p = 3.81e-6`**)."
)

RESULTS_3_2_GLOSSARY = (
    "Pada evaluasi glosarium v3.0 (Table 5), *controlled replay* (`N=215`) memulihkan seluruh target dari `0.00%` "
    "ke `100.00%`. Pada uji *live* (`N=215`, `T=0.0`), model dasar sudah menerjemahkan `199/215` istilah (`92.56%`) "
    "dengan tepat sehingga `G-On` hanya mengubah dua item (`glossary-135` dan `glossary-196`) menjadi `201/215` "
    "(`93.49%`; McNemar `p = 0.500`, boot `p = 0.251` pada `chrF`). Kedua kondisi mencatat `22` panggilan Ollama dan "
    "`4,335` token *decode* identik sehingga selisih waktu `102.13 s` berbanding `77.53 s` murni berasal dari "
    "fluktuasi *throughput* host/GPU. Nilai `chrF` korpus stres (`63.25`) lebih rendah daripada `eval.jsonl` "
    "(`81.18`) karena kolom referensi menggunakan kalimat template sintetis yang rata-rata lebih panjang (`88.45` "
    "vs `79.04` karakter). Pemeriksaan atas **14 ketidakcocokan tersisa** pada `G-On` menemukan `6` perbedaan huruf "
    "kapital (`207/215 = 96.28%` *case-insensitive*), `2` inversi urutan kata, `1` variasi ortografi KBBI "
    "(`Otentikasi` vs `Autentikasi`), dan `5` parafrasa atau afiksasi Indonesia yang berterima. Audit 200 kasus "
    "*negative guards* mencatat nol positif palsu (`FPR = 0.00%`, `Specificity = 100.00%`) dengan rerata `0.0171 ms` "
    "per item (`p95 = 0.0227 ms`, total `3.54 ms`)."
)

RESULTS_3_2_SCALING = (
    "Hasil penskalaan ukuran batch (`S3`) dan pengujian cache sinkron (`S4-Cold-Matched` vs `S4-Warm`) dirangkum "
    "pada Table 6 dan Figure 6. Titik `BS=10` memberikan *throughput* puncak (`1.40 ± 0.01 seg/s`, percepatan "
    "`3.97×` terhadap `BS=1` menurut Equation (4)) sekaligus varians paling stabil (`SD = 2.24 s`), sedangkan "
    "`BS=20` menggandakan *fallback* menjadi `8.00%` dan memperpanjang latensi ekor. Pada pasangan cache sinkron, "
    "`S4-Cold-Matched` selesai dalam `432.96 s` (`8,659.1 ms/batch`, `52` panggilan Ollama). Karena `eval-395` "
    "berstatus `unchanged` dan sengaja tidak di-cache pada pass dingin, pass hangat pertama memicu 1 panggilan "
    "*retry* (`10` token, `0.919 s`) yang mengubahnya menjadi `\"Squash dan gabungkan pull request\"` (`chrF` "
    "`22.78 → 40.86`, mengangkat skor korpus `80.92 → 80.96`). Pada pengukuran `S4-Warm` bersih berikutnya "
    "(`n=3`), seluruh `500/500` segmen dilayani langsung oleh cache SQLite WAL dengan **`0` panggilan GPU/Ollama**, "
    "`ΔchrF = 0.0000`, `ΔF1 = 0.0000`, dan latensi lookup sub-milidetik **`0.36 ms/batch`** (**`18.0 ms`** total "
    "untuk 500 segmen)."
)

RESULTS_3_2_LIVE = (
    "Table 7 dan Figure 7 merangkum verifikasi *end-to-end* langsung. Pengujian keamanan loopback (`E2E-1`–`E2E-4`, "
    "`E2E-7`) menegakkan tolakan HTTP `401/403/404` serta gerbang VRAM GPU (`2,868.6 MiB`). Pada uji streaming 20 "
    "segmen, WebSocket (`E2E-6`, `micro_batch=5`) menampilkan gelombang pertama (*time-to-first-wave*, TTFW) "
    "dalam `3,110.4 ms`—**`9.95×`** lebih cepat dibanding total REST `BS=20` (`E2E-5`, `30,950.2 ms`)—dengan "
    "waktu selesai total `12,560.2 ms` (`2.46×`) karena beban terpecah ke empat *micro-batch* kecil tanpa ekor "
    "*prompt* panjang. Invalidasi profil SHA-256 (`E2E-8`) merespons dalam `3.6 ms` saat hangat dan otomatis "
    "*miss* ketika parameter suhu berubah. Uji subtitel WebVTT 45 cue (`180.0 s`) tuntas dalam `22.96 s` "
    "(`RTF = 0.1276`, Equation (5)) pada kondisi dingin dan `0.01 s` saat hangat. Audit terkendali Sesi 1 lintas "
    "enam situs resmi (`1,699` simpul DOM) menjaga keutuhan penuh (`0` kebocoran XML/CJK, `14/14` token terjaga, "
    "latensi gelombang `p50 = 1,078.1 ms`, `p95 = 4,000.5 ms`), sementara tiga pengujian latensi viewport dingin "
    "(`WEB-1`–`WEB-3`: Python, FastAPI, Docker) selesai dalam `8.07–22.86 s` tanpa satu pun kerusakan kode."
)

RESULTS_3_2_QUAL = (
    "Table 8 menyajikan enam contoh kualitatif representatif dengan pemotongan elipsis agar ringkas. Kasus "
    "`eval-76` dan `eval-54` memperlihatkan pemulihan kebocoran entitas XML pada sintaks generik dan *placeholder* "
    "sudut; `eval-55` menunjukkan penyelamatan identifier `Future-like` melalui *fallback* penyamaran `{{CODE_n}}`; "
    "`eval-168` memulihkan spasi operator `!=`; `eval-28` berfungsi sebagai kontrol positif; sedangkan `eval-395` "
    "didokumentasikan secara transparan sebagai contoh kegagalan terjemah diam-diam yang belum tertangkap oleh "
    "gerbang QA berbasis token."
)

# Mechanism-focused Discussion (avoid duplicating number dumps from Results!)
DISCUSSION_4_1 = [
    (
        "Peningkatan mutu struktural pada pipeline QA MarsTranslator memperlihatkan pola kegagalan yang berbeda dari "
        "anggapan umum tentang keterbatasan LLM lokal. Sebagaimana dilaporkan Adejumo et al. [1] pada dokumentasi "
        "README Inggris–Jerman, skor kefasihan generatif yang tinggi tidak menjamin keutuhan URL, kode, atau markup; "
        "kerentanan serupa juga muncul pada dokumen LaTeX [6] dan PDF terstruktur [7]. Pemisahan asal cacat pada "
        "Table 4 mengungkapkan bahwa mayoritas kerusakan awal justru muncul akibat benturan serialisasi XML protokol "
        "batch dengan tanda `<`, `>`, dan `&` dalam sintaks pemrograman, bukan semata halusinasi model. Karena itu, "
        "kombinasi sanitasi entitas selektif, validasi deterministik enam gerbang, dan penyamaran `{{CODE_n}}` "
        "mampu menghilangkan sumber kerusakan struktural tersebut dengan biaya *retry* minimal, sementara dua frasa "
        "UI pendek tanpa token teknis (`eval-395` dan `eval-396`) menggarisbawahi batas alami detektor berbasis "
        "sintaks."
    ),
    (
        "Secara konseptual, temuan ini melengkapi lanskap penelitian NLP Indonesia. Benchmark IndoNLG oleh Cahyawijaya "
        "et al. [2] serta model bahasa daerah bersumber daya rendah NusaMT-7B oleh Tan dan Zhu [3] menargetkan "
        "domain bahasa umum, percakapan, berita, dan teks keagamaan tanpa kendala pelestarian token kode. MarsTranslator "
        "mengisi celah terapan dengan memastikan aturan linguistik dan integritas sintaksis bekerja terpisah secara "
        "deterministik."
    ),
]

DISCUSSION_4_2 = [
    (
        "Pada lapisan arsitektur, pemisahan antara ekstensi Chrome MV3 [13], [14] yang memakai penapisan DOM "
        "`TreeWalker`—berbeda mekanisme dari *downsampling* DOM agen web D2Snap [15]—dan peladen FastAPI lokal "
        "menawarkan jalan tengah praktis antara alur lokal penuh [4], [5] dan inferensi murni di peramban [8]. "
        "Kehadiran baseline *stock* `S2-A0` memberikan klarifikasi ilmiah yang penting: keunggulan kualitas terhadap "
        "model E2B dan kedua varian Qwen terutama disumbang oleh kapasitas arsitektur Gemma 4 E4B QAT sendiri [9] "
        "yang muat penuh di VRAM berkat Flash Attention [10] dan kuantisasi KV cache `q8_0` [11]. Sebaliknya, "
        "kontribusi utama rekayasa `Modelfile` tampak pada kepatuhan format terstruktur, yang secara drastis menekan "
        "rasio *fallback* dan menstabilkan latensi ekor tanpa mengubah mutu linguistik. Ketimpangan tajam lintas "
        "skala model dan penurunan drastis akibat *partial GPU offload* sejalan secara kualitatif dengan temuan "
        "ketidakseragaman dampak kuantisasi pada penerjemahan mesin [12]."
    ),
    (
        "Dari sisi perilaku sistem dan optimasi, dua anomali kecepatan yang teramati—penurunan durasi bertahap pada "
        "`S1-A` tanpa *fallback* serta selisih waktu `G-Off` dan `G-On` meski panggilan model dan token *decode* "
        "identik—menunjukkan dominasi *thermal throttling* serta fluktuasi jadwal proses host Windows pada inferensi "
        "GPU laptop berkepanjangan. Pada penskalaan batch, memuncaknya efisiensi di ukuran menengah diikuti naiknya "
        "*fallback* pada batch lebih besar mencerminkan dinamika *trade-off* yang sejalan dengan literatur *batch "
        "prompting* [20], [21]: pengelompokan menekan *overhead* instruksi hingga titik jenuh kepatuhan indeks "
        "keluaran. Demikian pula, selisih waktu total antara jalur REST `BS=20` dan WebSocket `micro_batch=5` tidak "
        "boleh semata diatribusikan ke protokol jaringan; manfaat utama WebSocket adalah responsivitas progresif "
        "TTFW, sedangkan penghematan waktu total turut dipicu pemecahan *prompt* menjadi empat gelombang kecil."
    ),
    (
        "Untuk konsistensi terminologi dan pengalaman navigasi ulang, kedua komponen deterministik menawarkan "
        "karakteristik komplementer. Glosarium AST pascaterjemahan menjaga presisi penuh tanpa positif palsu—berbeda "
        "dari pendekatan *fine-tuning* atau *prompting* istilah pada Kim et al. [19]—namun analisis 14 ketidakcocokan "
        "tersisa menunjukkan bahwa pencocokan *exact string* terlalu kaku terhadap variasi kapitalisasi, ejaan KBBI, "
        "inversi urutan kata, serta afiksasi alami bahasa Indonesia. Sementara itu, cache SHA-256 tiga lapis "
        "(L1/L2/L3) secara struktural menghindari risiko *false hit* kemiripan vektor yang tercatat pada GPTCache "
        "[16] maupun MeanCache [17] serta berbeda tujuan dari *translation memory* adaptif untuk *few-shot prompting* "
        "[18], menghadirkan navigasi ulang berlatensi sub-milidetik tanpa memanggil GPU. Integrasi modul subtitel "
        "langsung juga membuktikan bahwa pemrosesan waktu nyata pada perangkat konsumen layak dicapai di luar "
        "skenario subtitel film luring [22]."
    ),
]

DISCUSSION_4_3 = (
    "Penelitian ini memiliki empat keterbatasan utama. Pertama, meskipun baseline `S2-A0` telah memisahkan efek "
    "`Modelfile` pada keluarga Gemma 4 E4B, model pembanding lintas keluarga (`S2-B`–`S2-E`) masih dijalankan memakai "
    "prompt dasar tanpa penyetelan `Modelfile` khusus. Kedua, seluruh eksperimen berlangsung pada satu profil GPU "
    "laptop kelas 8 GB VRAM sehingga perilaku *partial GPU offload* belum tergeneralisasi ke kelas perangkat keras "
    "lain. Ketiga, referensi emas pada korpus `eval.jsonl` dibuat menggunakan satu LLM awan skala besar (Gemini 4 "
    "Neon) dengan verifikasi satu penulis tanpa evaluasi manusia multi-anotator maupun metrik semantik neural "
    "seperti COMET [24], sehingga potensi bias referensi tunggal tetap ada; di samping itu, dua frasa UI pendek "
    "tanpa token teknis (`eval-395` dan `eval-396`) masih lolos sebagai salinan sumber karena ketiadaan detektor "
    "*source-copy* adaptif. Keempat, audit web langsung dibatasi pada Sesi 1 lintas enam situs dokumentasi resmi "
    "serta tiga pengukuran latensi viewport dingin, sedangkan sesi penelusuran pribadi tidak terkontrol dikeluarkan "
    "dari agregasi. Riset lanjutan difokuskan pada penyetaraan `Modelfile` lintas model, penambahan evaluasi manusia "
    "dan COMET, deteksi gagal terjemah diam-diam berbasis bahasa, serta evaluasi lintas kelas GPU."
)

# Concise 2-paragraph Conclusion (NOT a copy of Abstract, NO laundry list of numbers)
CONCLUSION_PARAGRAPHS = [
    (
        "Penelitian ini membuktikan bahwa MarsTranslator mampu menghadirkan penerjemahan dokumentasi teknis web "
        "Inggris–Indonesia secara *local-first* pada GPU konsumen 8 GB tanpa mengorbankan privasi maupun keutuhan "
        "sintaksis kode. Memisahkan beban kerja ke dalam ekstensi MV3 sadar struktur, peladen orkestrasi berjalur "
        "WebSocket dengan cache SHA-256 tiga lapis, dan runtime model terkuantisasi memungkinkan navigasi ulang "
        "berlatensi sub-milidetik tanpa pemanggilan GPU serta respons streaming progresif yang jauh lebih tanggap "
        "dibandingkan pemrosesan batch REST tunggal. Pengujian *baseline* terisolasi juga menegaskan bahwa kapabilitas "
        "dasar model E4B menjadi penentu utama mutu terjemahan, sedangkan penyetelan `Modelfile` berperan krusial "
        "menstabilkan kepatuhan format keluaran dan menekan rasio *fallback*."
    ),
    (
        "Secara metodologis, penerapan jalur validasi QA deterministik enam gerbang bersama sanitasi entitas XML "
        "selektif dan penyamaran kode `{{CODE_n}}` berhasil mengeliminasi seluruh cacat protokol XML serta kerusakan "
        "token teknis dengan tetap menjaga transparansi atas dua frasa UI pendek tanpa token yang masih lolos tanpa "
        "diterjemahkan. Di sisi terminologi, lapisan glosarium AST menjamin keamanan sempurna tanpa positif palsu "
        "sekaligus mengungkap ruang perbaikan terhadap variasi kapitalisasi dan afiksasi alami. Ke depan, penelitian "
        "ini dapat diperkuat melalui penyetaraan `Modelfile` lintas arsitektur, evaluasi kualitas manusia "
        "multi-anotator yang dipadukan dengan metrik neural, serta pengembangan detektor gagal terjemah diam-diam "
        "berbasis heuristik bahasa."
    ),
]

ACK_TEXT = (
    "Penulis mengucapkan terima kasih kepada Program Studi Teknik Komputer, Jurusan Teknik Informatika "
    "dan Komputer, Universitas Negeri Makassar atas dukungan lingkungan akademik dan fasilitas selama "
    "pelaksanaan penelitian ini."
)

# ---------------------------------------------------------------------------
# Main Build Procedure
# ---------------------------------------------------------------------------
def build_document() -> None:
    with open(EXTRACT_PATH, encoding="utf-8") as f:
        extract = json.load(f)
    with open(STATS_JSON_PATH, encoding="utf-8") as f:
        stats = json.load(f)

    # Cross-check key numbers directly against sinta2_statistical_analysis.json
    mc_df = stats["paired_significance_tests"]["s1_b_vs_s1_a"]["mcnemar_defect_free_run1"]
    assert mc_df["a_true_count"] == 498 and mc_df["b_true_count"] == 475
    assert abs(mc_df["p_value_exact_two_sided"] - 2.3842e-7) < 1e-10
    assert stats["s1_s2_model_summaries"]["S2-A0"]["repeats"] == 3
    assert abs(stats["s4_cold_vs_warm_matched"]["warm_mean_ms_per_batch"] - 0.36) < 0.01

    # Sanity-check abstract length & symbol-free rule
    abs_wc = len(ABSTRACT_EN.split())
    assert 150 <= abs_wc <= 300, f"Abstract word count out of range: {abs_wc}"
    for bad in ("$", "\\", "±", "≥", "≤", "×", "→", "Δ", "α", "β"):
        assert bad not in ABSTRACT_EN and bad not in TITLE_EN, f"Forbidden symbol {bad!r} in title/abstract"

    doc = Document(str(TEMPLATE_PATH))
    body = doc._body._body

    # 1. Capture footerReference from template before removing section breaks
    footer_refs = []
    for sp in body.findall(f".//{{{W_NS}}}sectPr"):
        for fr in sp.findall(f"{{{W_NS}}}footerReference"):
            footer_refs.append(copy.deepcopy(fr))
    assert footer_refs, "Expected footerReference in template!"

    # 2. Preserve template header/abstract/checklist anchors
    paras = doc.paragraphs
    p00 = paras[0]
    p01 = paras[1]
    p04 = paras[4]
    p05, p06, p07, p08 = paras[5], paras[6], paras[7], paras[8]
    p13, p14, p15, p16 = paras[13], paras[14], paras[15], paras[16]

    checklist_heading = paras[86]
    checklist_intro = paras[87]
    checklist_tbl = doc.tables[2]
    cl_el = checklist_heading._p

    keep_header_els = {p00._p, p01._p, p04._p, p05._p, p06._p, p07._p, p08._p,
                       p13._p, p14._p, p15._p, p16._p}
    to_remove = []
    for child in list(body):
        if child is cl_el:
            break
        if child not in keep_header_els:
            to_remove.append(child)
    for child in to_remove:
        body.remove(child)

    after_tbl = False
    for child in list(body):
        if child is checklist_tbl._tbl:
            after_tbl = True
            continue
        if after_tbl and child.tag != qn("w:sectPr"):
            body.remove(child)

    for el in keep_header_els:
        for sp in el.findall(f".//{{{W_NS}}}sectPr"):
            sp.getparent().remove(sp)

    # Update numbering.xml: switch InftableHead abstractNum 8 from 'Tabel %1. ' to 'Table %1. '
    num_part = doc.part.numbering_part
    if num_part is not None:
        num_el = num_part.element
        for an in num_el.findall(f"{{{W_NS}}}abstractNum"):
            if an.get(f"{{{W_NS}}}abstractNumId") == "8":
                for lvl in an.findall(f"{{{W_NS}}}lvl"):
                    if lvl.get(f"{{{W_NS}}}ilvl") == "0":
                        lt = lvl.find(f"{{{W_NS}}}lvlText")
                        if lt is not None:
                            lt.set(f"{{{W_NS}}}val", "Table %1. ")

    # 3. Populate Title (P01)
    clear_paragraph_runs(p01)
    set_paragraph_spacing(p01, before_pt=8, after_pt=6, line_spacing=1.08, align=WD_ALIGN_PARAGRAPH.RIGHT)
    r_title = p01.add_run(TITLE_EN)
    set_run_font(r_title, "Garamond", 19.0, bold=True)

    # 4. Populate Author (P04) & Affiliation (P05..P08)
    auth = extract["author_block"]
    clear_paragraph_runs(p04)
    set_paragraph_spacing(p04, before_pt=4, after_pt=3, line_spacing=1.05, align=WD_ALIGN_PARAGRAPH.CENTER)
    r_an = p04.add_run(auth["author_name"] + " ")
    set_run_font(r_an, "Garamond", 11.0, bold=True)
    r_sup = p04.add_run("1*")
    set_run_font(r_sup, "Garamond", 11.0, bold=True)
    r_sup.font.superscript = True

    aff_lines = [
        ("1", auth["department"]),
        (None, auth["institution"]),
        (None, f'{auth["city"]}, {auth["country"]}'),
        (None, f'*korespondensi: {auth["corresponding_email"]}'),
    ]
    for p_aff, (sup, txt) in zip((p05, p06, p07, p08), aff_lines):
        clear_paragraph_runs(p_aff)
        set_paragraph_spacing(p_aff, before_pt=0, after_pt=0.5, line_spacing=1.05, align=WD_ALIGN_PARAGRAPH.CENTER)
        if sup:
            rs = p_aff.add_run(sup)
            set_run_font(rs, "Garamond", 9.5)
            rs.font.superscript = True
        rt = p_aff.add_run(txt)
        set_run_font(rt, "Garamond", 9.5, italic=(txt.startswith("*korespondensi")))

    set_paragraph_spacing(p13, before_pt=2, after_pt=4, line_spacing=1.0)

    # 5. Populate Abstract (P14), Keywords (P15), keep Article Info (P16)
    clear_paragraph_runs(p14)
    set_paragraph_spacing(p14, before_pt=4, after_pt=3, line_spacing=1.08, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    r_al = p14.add_run("Abstract- ")
    set_run_font(r_al, "Garamond", 9.0, bold=True, italic=True)
    r_at = p14.add_run(ABSTRACT_EN)
    set_run_font(r_at, "Garamond", 9.0)

    clear_paragraph_runs(p15)
    set_paragraph_spacing(p15, before_pt=1, after_pt=2, line_spacing=1.08, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    r_kl = p15.add_run("Keywords: ")
    set_run_font(r_kl, "Garamond", 9.0, bold=True, italic=True)
    r_kt = p15.add_run(KEYWORDS_EN)
    set_run_font(r_kt, "Garamond", 9.0)

    for r_p16 in p16.runs:
        if "Pebruary" in r_p16.text:
            r_p16.text = r_p16.text.replace("Pebruary", "February")
    set_paragraph_spacing(p16, before_pt=0, after_pt=8, line_spacing=1.05, align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    for p_box in (p14, p15, p16):
        pPr = p_box._p.get_or_add_pPr()
        if pPr.find(qn("w:shd")) is None:
            pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="D9D9D9"/>'))

    # 6. Build Main Body before SUBMISSION CHECK-LIST
    ins = DocInserter(doc, cl_el)

    # --- 1. Pendahuluan ---
    ins.add_heading1("Pendahuluan")
    for para_txt in extract["pendahuluan_paragraphs"]:
        ins.add_body(para_txt, after_pt=4.0)

    # --- 2. Metode ---
    ins.add_heading1("Metode")
    metode_subs = extract["metode_subsections"]

    # 2.1 + Figures 1, 2, 3
    ins.add_heading2(metode_subs[0]["heading"])
    for idx_p, para_txt in enumerate(metode_subs[0]["paragraphs"]):
        ins.add_body(para_txt, after_pt=4.0)
        f = FIGURES[idx_p]
        ins.add_figure_block(f[0], f[1], f[2], f[3])

    # 2.2 + Figure 4
    ins.add_heading2(metode_subs[1]["heading"])
    for idx_p, para_txt in enumerate(metode_subs[1]["paragraphs"]):
        ins.add_body(para_txt, after_pt=4.0)
        if idx_p == 2:
            f = FIGURES[3]
            ins.add_figure_block(f[0], f[1], f[2], f[3])

    # 2.3
    ins.add_heading2(metode_subs[2]["heading"])
    for para_txt in metode_subs[2]["paragraphs"]:
        ins.add_body(para_txt, after_pt=4.0)

    # 2.4 + Editable OMML Equations (1)-(5) WITH captions ON TOP
    ins.add_heading2(metode_subs[3]["heading"])
    for idx_p, para_txt in enumerate(metode_subs[3]["paragraphs"]):
        ins.add_body(para_txt, after_pt=4.0)
        if idx_p == 2:
            ins.add_equation(
                1,
                "Technical Token Preservation Rate (TTPR) across evaluated segments.",
                build_equation_1_ttpr(),
                "di mana *S* merupakan himpunan segmen evaluasi (|*S*|=500 untuk seluruh segmen atau |*S*|=340 "
                "untuk subhimpunan bertoken teknis), *r*ᵢ adalah proporsi token teknis segmen ke-*i* yang terlestarikan "
                "persis, *T*(*x*ᵢ) adalah multiset enam kelas token teknis pada teks sumber *x*ᵢ (span kode inline "
                "backtick, URL HTTP/HTTPS, placeholder kurung tunggal/ganda, flag CLI alfanumerik, serta pengenal "
                "`camelCase` dan `snake_case`), dan *T*(ŷᵢ) adalah multiset token teknis pada hipotesis ŷᵢ.",
            )
            ins.add_equation(
                2,
                "Token-level F1 score with explicit empty-set boundary conditions.",
                build_equation_2_token_f1(),
                "di mana *H* dan *G* masing-masing menyatakan multiset token huruf kecil dari hipotesis model ŷ "
                "dan terjemahan referensi emas *y*, *P* adalah presisi (bernilai `0` jika |*H*|=0), dan *R* adalah "
                "recall (bernilai `0` jika |*G*|=0). Apabila *P* + *R* = 0, skor Token F1 ditetapkan `0`.",
            )
            ins.add_equation(
                3,
                "Character n-gram F-score (chrF) following Popović [23].",
                build_equation_3_chrf(),
                "di mana *P*ₙ dan *R*ₙ adalah presisi serta recall n-gram karakter untuk orde *n* = 1, …, *N* "
                "(*N*=6), dan *β*=2 membobot recall dua kali lebih besar daripada presisi (formulasi `chrF` murni "
                "tanpa *word n-gram* sesuai [23]).",
            )
            ins.add_equation(
                4,
                "Execution speedup ratio relative to baseline configuration.",
                build_equation_4_speedup(),
                "di mana *T* (baseline) adalah waktu eksekusi acuan (misalnya `BS=1`, cache dingin, atau respons "
                "REST penuh) dan *T* (optimized) adalah waktu konfigurasi teroptimasi (`BS=10`, cache hangat SQLite "
                "WAL, atau TTFW WebSocket).",
            )
            ins.add_equation(
                5,
                "Subtitle Real-Time Factor (RTF) relative to video duration.",
                build_equation_5_rtf(),
                "di mana *T* (translate) adalah total waktu penerjemahan seluruh cue WebVTT (detik) dan *D* (video) "
                "adalah durasi pemutaran trek video (detik). Nilai `RTF < 1.0` menandakan penerjemahan lebih cepat "
                "dari waktu nyata.",
            )

    # --- 3. Hasil ---
    ins.add_heading1("Hasil")
    ins.add_heading2("3.1 Verifikasi Fungsional, Ablasi QA, dan Perbandingan Model Lokal")
    ins.add_body(RESULTS_3_1_OPEN, after_pt=3.5)

    cap, hdr, rws, wds, alns, nt, br, sr = get_table_1()
    ins.add_table_caption("Table 1.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.4, header_font_pt=7.6,
                         cell_pad_tb_dxa=36, cell_pad_lr_dxa=42, bold_rows=br, shade_rows=sr)
    ins.add_note(nt)

    ins.add_body(RESULTS_3_1_ABLATION, after_pt=3.5)
    ins.add_body(RESULTS_3_1_MODELS, after_pt=3.5)

    cap, hdr, rws, wds, alns, nt, br, sr = get_table_2()
    ins.add_table_caption("Table 2.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.2, header_font_pt=7.2,
                         cell_pad_tb_dxa=38, cell_pad_lr_dxa=36, bold_rows=br, shade_rows=sr, code_scale=0.88)
    ins.add_note(nt, size_pt=7.5)

    cap, hdr, rws, wds, alns, nt, br, sr = get_table_3()
    ins.add_table_caption("Table 3.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.1, header_font_pt=7.1,
                         cell_pad_tb_dxa=38, cell_pad_lr_dxa=34, bold_rows=br, shade_rows=sr, code_scale=0.88)
    ins.add_note(nt, size_pt=7.5)

    f = FIGURES[4]  # Figure 5
    ins.add_figure_block(f[0], f[1], f[2], f[3])

    ins.add_body(RESULTS_3_1_DEFECTS, after_pt=3.5)
    cap, hdr, rws, wds, alns, nt, br, sr = get_table_4()
    ins.add_table_caption("Table 4.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.7, header_font_pt=7.7,
                         cell_pad_tb_dxa=34, cell_pad_lr_dxa=44, bold_rows=br, shade_rows=sr)
    ins.add_note(nt, size_pt=7.5)

    ins.add_heading2("3.2 Evaluasi Glosarium, Penskalaan Batch, Cache, dan Verifikasi Sistem Nyata")
    ins.add_body(RESULTS_3_2_GLOSSARY, after_pt=3.5)
    cap, hdr, rws, wds, alns, nt, br, sr = get_table_5()
    ins.add_table_caption("Table 5.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.1, header_font_pt=7.1,
                         cell_pad_tb_dxa=34, cell_pad_lr_dxa=34, bold_rows=br, shade_rows=sr)
    ins.add_note(nt, size_pt=7.5)

    ins.add_body(RESULTS_3_2_SCALING, after_pt=3.5)
    cap, hdr, rws, wds, alns, nt, br, sr = get_table_6()
    ins.add_table_caption("Table 6.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=6.8, header_font_pt=6.8,
                         cell_pad_tb_dxa=34, cell_pad_lr_dxa=30, bold_rows=br, shade_rows=sr)
    ins.add_note(nt, size_pt=7.4)

    f = FIGURES[5]  # Figure 6
    ins.add_figure_block(f[0], f[1], f[2], f[3])

    ins.add_body(RESULTS_3_2_LIVE, after_pt=3.5)
    cap, hdr, rws, wds, alns, nt, br, sr = get_table_7()
    ins.add_table_caption("Table 7.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.2, header_font_pt=7.2,
                         cell_pad_tb_dxa=34, cell_pad_lr_dxa=34, bold_rows=br, shade_rows=sr)
    ins.add_note(nt, size_pt=7.5)

    f = FIGURES[6]  # Figure 7
    ins.add_figure_block(f[0], f[1], f[2], f[3])

    ins.add_body(RESULTS_3_2_QUAL, after_pt=3.5)
    cap, hdr, rws, wds, alns, nt, br, sr = get_table_8()
    ins.add_table_caption("Table 8.", cap)
    ins.add_formal_table(hdr, rws, wds, alns, font_pt=7.1, header_font_pt=7.2,
                         cell_pad_tb_dxa=36, cell_pad_lr_dxa=36, bold_rows=br, shade_rows=sr, code_scale=0.88)
    ins.add_note(nt, size_pt=7.5)

    # --- 4. Diskusi ---
    ins.add_heading1("Diskusi")
    ins.add_heading2("4.1 Mekanisme Pertahanan Deterministik dan Konteks Literatur")
    for txt in DISCUSSION_4_1:
        ins.add_body(txt, after_pt=4.0)

    ins.add_heading2("4.2 Arsitektur, Pemisahan Kontribusi Model, Anomali Kinerja, dan Terminologi")
    for txt in DISCUSSION_4_2:
        ins.add_body(txt, after_pt=4.0)

    ins.add_heading2("4.3 Keterbatasan Penelitian")
    ins.add_body(DISCUSSION_4_3, after_pt=4.0)

    # --- Persantunan (Heading 5, unnumbered, BEFORE Kesimpulan per Khazanah guidelines) ---
    ins.add_heading5("Persantunan")
    ins.add_body(ACK_TEXT, after_pt=4.0)

    # --- 5. Kesimpulan (Heading 1, auto-numbered 5., 2 concise paragraphs) ---
    ins.add_heading1("Kesimpulan")
    for txt in CONCLUSION_PARAGRAPHS:
        ins.add_body(txt, after_pt=4.5)

    # --- Daftar Pustaka (Heading 5) ---
    ins.add_heading5("Daftar Pustaka")
    for ref in extract["references_ieee"]:
        ins.add_reference(ref["number"], ref["ieee_text"])

    # 7. Preserve & polish SUBMISSION CHECK-LIST on a fresh final page
    set_paragraph_page_break_before(checklist_heading)
    set_paragraph_spacing(checklist_heading, before_pt=0, after_pt=4, line_spacing=1.05, keep_with_next=True)
    set_paragraph_spacing(checklist_intro, before_pt=0, after_pt=6, line_spacing=1.05, keep_with_next=True)

    # Clear existing marks first, then set verified "X" marks honestly
    for r_idx in range(len(checklist_tbl.rows)):
        cell_yes = checklist_tbl.rows[r_idx].cells[2]
        if cell_yes.text.strip() in ("X", "x"):
            clear_paragraph_runs(cell_yes.paragraphs[0])

    checked_rows = (
        list(range(2, 5)) + list(range(6, 12))     # General Format: 1, 2, 3, 4a, 4b, 4c, 5, 6, 7
        + list(range(15, 21))                       # Abstract: 1..6
        + list(range(24, 30))                       # Figures: 1..6
        + list(range(32, 38))                       # Tables: 1..6
        + list(range(40, 44))                       # Equations: 1..4 (captions now ON TOP!)
        + list(range(46, 54))                       # References: 1..8 (24 IEEE, >7 truncated, 0 books, 0 self)
    )
    for r_idx in checked_rows:
        cell_yes = checklist_tbl.rows[r_idx].cells[2]
        p_y = cell_yes.paragraphs[0]
        clear_paragraph_runs(p_y)
        p_y.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cell_yes.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        r_x = p_y.add_run("X")
        set_run_font(r_x, "Garamond", 9.0, bold=True)

    # 8. Configure ONE clean single-column A4 body sectPr carrying template's footer1.xml
    body_sectPr = body.find(qn("w:sectPr"))
    if body_sectPr is None:
        body_sectPr = OxmlElement("w:sectPr")
        body.append(body_sectPr)
    for old_fr in body_sectPr.findall(qn("w:footerReference")):
        body_sectPr.remove(old_fr)
    for fr in footer_refs:
        body_sectPr.insert(0, fr)
    for tag in ("w:pgSz", "w:pgMar", "w:cols", "w:type"):
        for old in body_sectPr.findall(qn(tag)):
            body_sectPr.remove(old)
    pgSz = OxmlElement("w:pgSz")
    pgSz.set(qn("w:w"), str(PAGE_WIDTH_DXA))
    pgSz.set(qn("w:h"), str(PAGE_HEIGHT_DXA))
    body_sectPr.append(pgSz)
    pgMar = OxmlElement("w:pgMar")
    pgMar.set(qn("w:top"), str(MARGIN_TOP_DXA))
    pgMar.set(qn("w:right"), str(MARGIN_RIGHT_DXA))
    pgMar.set(qn("w:bottom"), str(MARGIN_BOTTOM_DXA))
    pgMar.set(qn("w:left"), str(MARGIN_LEFT_DXA))
    pgMar.set(qn("w:header"), str(HEADER_DXA))
    pgMar.set(qn("w:footer"), str(FOOTER_DXA))
    pgMar.set(qn("w:gutter"), "0")
    body_sectPr.append(pgMar)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), "1")
    cols.set(qn("w:space"), "720")
    body_sectPr.append(cols)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUTPUT_PATH))
    h1 = hashlib.sha256(OUTPUT_PATH.read_bytes()).hexdigest()
    print(f"Saved: {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size:,} bytes, SHA256={h1[:16]}...)")
    shutil.copy2(str(OUTPUT_PATH), str(LEGACY_OUTPUT_PATH))
    h2 = hashlib.sha256(LEGACY_OUTPUT_PATH.read_bytes()).hexdigest()
    assert h1 == h2, "Legacy copy SHA-256 mismatch!"
    print(f"Copied byte-identical: {LEGACY_OUTPUT_PATH} ({LEGACY_OUTPUT_PATH.stat().st_size:,} bytes, SHA256={h2[:16]}...)")

    run_self_check(OUTPUT_PATH, checked_rows)


def run_self_check(docx_path: Path, checked_rows: list[int]) -> None:
    d = Document(str(docx_path))
    W = W_NS
    M = M_NS

    # Full searchable text across all paragraphs and table cells
    all_chunks = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                all_chunks.append(c.text)
    full_doc_text = "\n".join(all_chunks)

    in_body = False
    body_words = 0
    body_texts = []
    headings = []
    omath_count = len(d._body._body.findall(f".//{{{M}}}oMath"))
    omath_para_count = len(d._body._body.findall(f".//{{{M}}}oMathPara"))
    eq1_hat_ok = False
    for ssub in d._body._body.findall(f".//{{{M}}}sSub"):
        acc = ssub.find(f"{{{M}}}e/{{{M}}}acc")
        if acc is not None:
            chr_el = acc.find(f"{{{M}}}accPr/{{{M}}}chr")
            base_t = "".join(t.text or "" for t in acc.findall(f".//{{{M}}}t"))
            sub_t = "".join(t.text or "" for t in ssub.findall(f"{{{M}}}sub/{{{M}}}r/{{{M}}}t"))
            if chr_el is not None and chr_el.get(f"{{{M}}}val") == "\u0302" and base_t == "y" and sub_t == "i":
                eq1_hat_ok = True
                break
    eq_arr_count = len(d._body._body.findall(f".//{{{M}}}eqArr"))
    eq_top_captions = [p.text.strip() for p in d.paragraphs if re.match(r"^Equation\s+\d+\.", p.text.strip())]

    has_pebruary = any("Pebruary" in p.text for p in d.paragraphs)
    blip_count = len(d._body._body.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip"))
    has_vml_logo = bool(d.paragraphs[0]._p.findall(".//{urn:schemas-microsoft-com:vml}imagedata"))
    footer_refs = d._body._body.findall(f".//{{{W}}}footerReference")

    abstract_wc = 0
    ref_count = 0
    in_refs = False
    for p in d.paragraphs:
        st = p.style.name
        txt = p.text.strip()
        if st == "inf_Abstract":
            abstract_wc = len(re.sub(r"^Abstract-\s*", "", txt).split())
        if st == "Heading 1":
            in_body = True
            in_refs = False
            headings.append(("H1", txt))
        elif st == "Heading 2":
            headings.append(("H2", txt))
        elif st == "Heading 3":
            headings.append(("H3", txt))
        elif st == "Heading 5":
            in_body = False
            in_refs = ("Daftar Pustaka" in txt)
            headings.append(("H5", txt))
        elif in_body and st == "Body Text" and txt and not txt.startswith("Notes:") and not re.match(r"^Equation\s+\d+\.", txt):
            body_words += len(txt.split())
            body_texts.append(txt)
        elif in_refs and st == "inf_bibliography" and txt:
            ref_count += 1

    full_body = " ".join(body_texts)
    tbl_cites = sorted({int(x) for x in re.findall(r"\bTable\s+(\d+)\b", full_body)})
    fig_cites = sorted({int(x) for x in re.findall(r"\bFigure\s+(\d+)\b", full_body)})
    eq_cites = sorted({int(x) for x in re.findall(r"\bEquation\s*\((\d+)\)", full_body)})
    forbidden_pos = re.findall(r"\b(below|above|di bawah|di atas)\b", full_body, flags=re.IGNORECASE)
    mixed_id_refs = re.findall(r"\b(Tabel|Gambar|Persamaan)\s*\(?\d+\b", full_body)

    # First-appearance citation order check [1]..[24]
    first_order = []
    seen = set()
    for m in re.finditer(r"\[(\d+)\]", full_body):
        num = int(m.group(1))
        if num not in seen:
            seen.add(num)
            first_order.append(num)
    order_ok = (first_order == list(range(1, 25)))

    # Banned legacy/contradictory/path strings
    banned_patterns = [
        "Mars Web Translator AI",
        "L1.5",
        "Pratama",
        "analisis sentimen",
        "WEB-4",
        "WEB-5",
        "WEB-6",
        "WEB-7",
        "null metrics",
        "0 defects",
        "eliminating all 25",
        "500 (100.00%)",
        "Artikel/eval_results",
        "Ringkasan_Uji_Unit_3_1",
        "scripts/run_eval.py",
        "translation_cache.db",
        "server.log",
        "marsTranslationCacheV2",
        "marsSessionTranslationCacheV1",
        "com.mars.translator",
        "temp_store=MEMORY",
        "20,250",
        "5.96e-8",
        "5.9605e-8",
        "0.0156 ms",
        "0.0197 ms",
    ]
    found_banned = [pat for pat in banned_patterns if pat.lower() in full_doc_text.lower()]
    if re.search(r"\.json\b", full_doc_text, flags=re.IGNORECASE):
        found_banned.append("regex:.json")

    # Check repo URL present
    repo_url_ok = "https://github.com/Marshel2727/mars-web-translator-ai" in full_doc_text

    # Check Persantunan precedes Kesimpulan
    h_names = [txt for _, txt in headings]
    ack_before_conc = h_names.index("Persantunan") < h_names.index("Kesimpulan")

    content_tbl_captions = [p.text.strip() for p in d.paragraphs if p.style.name == "Inf_tableHead"]
    fig_captions = [p.text.strip() for p in d.paragraphs if p.style.name == "inf_figureCaption"]
    checklist_t = d.tables[-1]
    yes_marks = sum(1 for r in checked_rows if checklist_t.rows[r].cells[2].text.strip() == "X")

    print("\n=== SELF-CHECK SUMMARY (v4 MajorRev) ===")
    print(f"Logo preserved (P00 VML): {has_vml_logo} | Footer refs: {len(footer_refs)}")
    print(f"Sections count: {len(d.sections)} (single-column A4)")
    print(f"Abstract word count (excl. 'Abstract-'): {abstract_wc} (target 150-300)")
    print(f"Body prose word count (excl. abstract/authors/notes/refs/checklist): {body_words} (target >=2500)")
    print(f"Total tables in docx (8 content + 5 eq layout + 1 checklist = 14): {len(d.tables)}")
    print(f"Content table captions: {len(content_tbl_captions)} | Figure captions: {len(fig_captions)} | Eq top captions: {len(eq_top_captions)}")
    print(f"Embedded PNG blips: {blip_count} | Editable <m:oMath>: {omath_count} (<m:oMathPara>: {omath_para_count})")
    print(f"Eq (1) y-hat_i (<m:acc>): {eq1_hat_ok} | Piecewise <m:eqArr> count (Eq 1 & Eq 2): {eq_arr_count} | 'Pebruary' remaining: {has_pebruary}")
    print(f"Bibliography entries: {ref_count} | First-appearance [1..24] exact order: {order_ok} ({first_order})")
    print(f"Table citations: {tbl_cites} | Figure citations: {fig_cites} | Equation citations: {eq_cites}")
    print(f"Forbidden positional words: {len(forbidden_pos)} {forbidden_pos}")
    print(f"Mixed Indonesian Table/Fig/Eq refs: {len(mixed_id_refs)} {mixed_id_refs}")
    print(f"Banned patterns found: {len(found_banned)} {found_banned}")
    print(f"Public repo URL present: {repo_url_ok} | Persantunan before Kesimpulan: {ack_before_conc}")
    print(f"Heading 3 count: {sum(1 for h in headings if h[0] == 'H3')} (must be 0)")
    print(f"Checklist 'X' marks in Yes col: {yes_marks}/{len(checked_rows)}")
    print("Headings:")
    for lvl, txt in headings:
        print(f"  {lvl}: {txt}")


if __name__ == "__main__":
    build_document()
