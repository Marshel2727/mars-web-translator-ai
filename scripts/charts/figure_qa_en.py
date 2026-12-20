"""English QA ablation chart builder (S1-A QA-Off vs. S1-B QA-On)."""

from __future__ import annotations

import math
from typing import Any

from charts.renderer import FONT_FAMILY, REPO_ROOT, esc, fmt_en, load_json, rep_stat
from eval_core.defects import summarize_report_defects


def _count_negative_guards() -> int:
    path = REPO_ROOT / "dataset" / "eval" / "glossary_negative_guards.jsonl"
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _exact_mcnemar_two_sided(off_def: dict[str, Any], on_def: dict[str, Any]) -> tuple[int, int, float]:
    """Compute exact two-sided McNemar test on paired item defect indicators."""
    off_map = {it["id"]: it for it in off_def["classified_items"]}
    on_map = {it["id"]: it for it in on_def["classified_items"]}
    b = 0  # defective in QA-Off, clean in QA-On
    c = 0  # clean in QA-Off, defective in QA-On
    for item_id, off_it in off_map.items():
        on_it = on_map.get(item_id)
        if on_it is None:
            continue
        d_off = bool(off_it["is_defective"])
        d_on = bool(on_it["is_defective"])
        if d_off and not d_on:
            b += 1
        elif not d_off and d_on:
            c += 1
    n = b + c
    if n == 0:
        return b, c, 1.0
    k = min(b, c)
    p = min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2.0**n))
    return b, c, p


def _fmt_sci(p: float) -> str:
    if p >= 0.001:
        return f"{p:.4f}"
    exp = int(math.floor(math.log10(p)))
    mant = p / (10.0**exp)
    return f"{mant:.2f}e{exp}"


def build_figure_qa_en_svg() -> tuple[str, dict[str, Any]]:
    """Build English SINTA 2 two-panel QA ablation chart (dot plot + defect audit)."""
    off_rpt = load_json("s1_off_t0.json")
    on_rpt = load_json("s1_mask_t0.json")

    off_def = summarize_report_defects("S1-A", off_rpt)
    on_def = summarize_report_defects("S1-B", on_rpt)
    n_items = int(on_rpt.get("total_items", 500))
    n_tech = int(on_rpt.get("technical_token_items", 340))
    n_repeats = int(on_rpt.get("repeats", 3))
    n_source_tokens = int(off_def["total_source_tech_tokens"])
    n_neg_guards = _count_negative_guards()

    mc_b, mc_c, mc_p = _exact_mcnemar_two_sided(off_def, on_def)
    mc_p_str = _fmt_sci(mc_p)

    # Panel (a) metrics: mean ± SD across repeats (TTPR scaled 0–100%)
    metrics = [
        ("chrF", "", *rep_stat(off_rpt, "mean_chrf"), *rep_stat(on_rpt, "mean_chrf"), ""),
        ("Token F1", "", *rep_stat(off_rpt, "mean_token_f1"), *rep_stat(on_rpt, "mean_token_f1"), ""),
        (
            "TTPR",
            "all",
            rep_stat(off_rpt, "mean_technical_preservation")[0] * 100.0,
            rep_stat(off_rpt, "mean_technical_preservation")[1] * 100.0,
            rep_stat(on_rpt, "mean_technical_preservation")[0] * 100.0,
            rep_stat(on_rpt, "mean_technical_preservation")[1] * 100.0,
            "%",
        ),
        (
            "TTPR",
            "tok",
            rep_stat(off_rpt, "mean_technical_preservation_with_tokens")[0] * 100.0,
            rep_stat(off_rpt, "mean_technical_preservation_with_tokens")[1] * 100.0,
            rep_stat(on_rpt, "mean_technical_preservation_with_tokens")[0] * 100.0,
            rep_stat(on_rpt, "mean_technical_preservation_with_tokens")[1] * 100.0,
            "%",
        ),
    ]

    # Panel (b) defect counts (post-fix deterministic audit)
    xml_off = int(off_def["xml_protocol_only_defect_count"])
    xml_on = int(on_def["xml_protocol_only_defect_count"])
    gen_off = int(off_def["pure_llm_generative_defect_count"])
    gen_on = int(on_def["pure_llm_generative_defect_count"])
    tok_off = int(off_def["broken_tech_tokens_count"])
    tok_on = int(on_def["broken_tech_tokens_count"])
    tok_corr = int(off_def["corrupted_tech_tokens_count"])
    tok_ws = int(off_def["whitespace_drift_tokens_count"])
    def_items_off = int(off_def["defective_items_count"])
    def_items_on = int(on_def["defective_items_count"])
    clean_items_on = int(on_def["clean_translated_intact_count"])
    clean_pct_on = float(on_def["clean_translated_intact_pct"])
    def_pct_off = float(off_def["defective_items_pct"])
    def_pct_on = float(on_def["defective_items_pct"])
    eliminated = def_items_off - def_items_on
    elim_pct = (eliminated / def_items_off * 100.0) if def_items_off > 0 else 0.0

    def _pct_drop(before: int, after: int) -> str:
        if before <= 0:
            return "0%"
        drop = (before - after) / before * 100.0
        return f"−{drop:.0f}%" if abs(drop - round(drop)) < 0.05 else f"−{drop:.1f}%"

    defects = [
        ("XML Isolation", "(segments)", xml_off, xml_on, f"{xml_off} → {xml_on} ({_pct_drop(xml_off, xml_on)})"),
        ("LLM Generative", "(segments)", gen_off, gen_on, f"{gen_off} → {gen_on} ({_pct_drop(gen_off, gen_on)})"),
        ("Corrupted Tokens*", "(tokens)", tok_off, tok_on, f"{tok_off} → {tok_on} ({_pct_drop(tok_off, tok_on)})"),
    ]

    W, H = 1600, 580
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        '<rect x="18" y="14" width="774" height="552" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="808" y="14" width="774" height="552" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): Dot / Point-Range Plot (No Truncated Bars!) ----------------
    out.append(
        f'<text x="40" y="46" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(a) Translation Quality &amp; Token Preservation (Point-Range Plot)</text>'
    )
    out.extend(
        [
            '<line x1="42" y1="68" x2="64" y2="68" stroke="#475569" stroke-width="2"/>',
            '<circle cx="53" cy="68" r="5.5" fill="#FFFFFF" stroke="#475569" stroke-width="2.4"/>',
            f'<text x="72" y="72.5" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">QA-Off (S1-A)</text>',
            '<line x1="176" y1="68" x2="198" y2="68" stroke="#047857" stroke-width="2"/>',
            '<circle cx="187" cy="68" r="5.5" fill="#10B981" stroke="#047857" stroke-width="2"/>',
            f'<text x="206" y="72.5" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">QA-On (S1-B)</text>',
            f'<text x="768" y="72.5" text-anchor="end" font-family="{FONT_FAMILY}" font-size="11.5" font-style="italic" fill="#64748B">Mean ± SD (n = {n_repeats}), position-encoded dot plot</text>',
        ]
    )

    ax0, ax1 = 94, 768
    ay0, ay1 = 96, 466
    out.append(f'<rect x="{ax0}" y="{ay0}" width="{ax1-ax0}" height="{ay1-ay0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_min_a, y_max_a = 75.0, 104.5

    def sy_a(val: float) -> float:
        return ay1 - (val - y_min_a) / (y_max_a - y_min_a) * (ay1 - ay0)

    for yt in (80, 85, 90, 95, 100):
        yp = sy_a(float(yt))
        stroke_c = "#94A3B8" if yt == 100 else "#E2E8F0"
        dash = ' stroke-dasharray="5,4"' if yt == 100 else ""
        out.append(f'<line x1="{ax0}" y1="{yp:.1f}" x2="{ax1}" y2="{yp:.1f}" stroke="{stroke_c}" stroke-width="1.1"{dash}/>')
        out.append(f'<text x="{ax0-10}" y="{yp+4.5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.5" fill="#334155">{yt}</text>')

    out.append(f'<text x="42" y="{(ay0+ay1)/2:.1f}" text-anchor="middle" transform="rotate(-90 42 {(ay0+ay1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13.2" font-weight="600" fill="#1E293B">Score (0–100 scale, mean ± SD)</text>')
    out.append(f'<text x="{(ax0+ax1)/2:.1f}" y="{ay1+58}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.8" font-weight="600" fill="#1E293B">Evaluation Metric (Gemma 4 E4B Modelfile, BS = 10, T = 0.0)</text>')

    g_w = (ax1 - ax0) / len(metrics)
    offset = 24.0
    for gi, (lbl, sub, off_m, off_sd, on_m, on_sd, unit) in enumerate(metrics):
        gcx = ax0 + g_w * (gi + 0.5)
        # Faint vertical guide lane for each metric
        out.append(f'<line x1="{gcx:.1f}" y1="{ay0}" x2="{gcx:.1f}" y2="{ay1}" stroke="#F1F5F9" stroke-width="1.2"/>')

        x_off = gcx - offset
        x_on = gcx + offset
        y_off = sy_a(off_m)
        y_on = sy_a(on_m)

        # Subtle paired connector arrow/line between QA-Off and QA-On mean dots
        out.append(f'<line x1="{x_off:.1f}" y1="{y_off:.1f}" x2="{x_on:.1f}" y2="{y_on:.1f}" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="3,2"/>')

        # Error bars (mean ± SD)
        for bx_c, val_m, val_sd, stroke_col in (
            (x_off, off_m, off_sd, "#475569"),
            (x_on, on_m, on_sd, "#047857"),
        ):
            if val_sd > 0:
                ehi = sy_a(min(y_max_a, val_m + val_sd))
                elo = sy_a(max(y_min_a, val_m - val_sd))
                out.append(f'<line x1="{bx_c:.1f}" y1="{ehi:.1f}" x2="{bx_c:.1f}" y2="{elo:.1f}" stroke="{stroke_col}" stroke-width="2.4"/>')
                out.append(f'<line x1="{bx_c-7:.1f}" y1="{ehi:.1f}" x2="{bx_c+7:.1f}" y2="{ehi:.1f}" stroke="{stroke_col}" stroke-width="2.2"/>')
                out.append(f'<line x1="{bx_c-7:.1f}" y1="{elo:.1f}" x2="{bx_c+7:.1f}" y2="{elo:.1f}" stroke="{stroke_col}" stroke-width="2.2"/>')

        # Dots (QA-Off hollow circle, QA-On filled emerald circle)
        out.append(f'<circle cx="{x_off:.1f}" cy="{y_off:.1f}" r="7.5" fill="#FFFFFF" stroke="#475569" stroke-width="2.8"/>')
        out.append(f'<circle cx="{x_on:.1f}" cy="{y_on:.1f}" r="7.5" fill="#10B981" stroke="#047857" stroke-width="2.2"/>')

        # Direct numeric labels placed cleanly away from dots/whiskers
        lbl_off_y = sy_a(off_m - off_sd) + 21
        lbl_on_y = sy_a(on_m + on_sd) - 14
        out.append(f'<text x="{x_off:.1f}" y="{lbl_off_y:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.6" font-weight="700" fill="#334155">{fmt_en(off_m, 2)}{unit}</text>')
        out.append(f'<text x="{x_on:.1f}" y="{lbl_on_y:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.6" font-weight="700" fill="#047857">{fmt_en(on_m, 2)}{unit}</text>')

        # Delta pill cleanly centered at the bottom inside the plot (well below 80.77 label)
        delta = on_m - off_m
        delta_txt = f"+{fmt_en(delta, 2)} pp" if unit == "%" else f"+{fmt_en(delta, 2)}"
        pill_y = ay1 - 28
        out.append(f'<rect x="{gcx-44:.1f}" y="{pill_y:.1f}" width="88" height="22" rx="11" fill="#ECFDF5" stroke="#059669" stroke-width="1.2"/>')
        out.append(f'<text x="{gcx:.1f}" y="{pill_y+14.8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#047857">{delta_txt}</text>')

        # X-axis metric label with proper subscript for TTPR_all / TTPR_tok
        if sub:
            out.append(
                f'<text x="{gcx:.1f}" y="{ay1+23}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#0F172A">{esc(lbl)}<tspan dy="3" font-size="10" font-weight="600">{esc(sub)}</tspan></text>'
            )
        else:
            out.append(
                f'<text x="{gcx:.1f}" y="{ay1+23}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#0F172A">{esc(lbl)}</text>'
            )

    # Small note explaining no zero-baseline bars (positioned left of TTPR_all dot)
    out.append(
        f'<text x="{ax0+12}" y="{ay0+20}" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">Note: Position-encoded dot plot (no truncated bar baseline).</text>'
    )
    out.append(
        f'<text x="40" y="550" font-family="{FONT_FAMILY}" font-size="11.5" fill="#475569">Source: Controlled RTX 4060 evaluation (N = {n_items}, {n_tech} tokenized, n = {n_repeats} runs; {n_neg_guards} negative-guard tests).</text>'
    )

    # ---------------- PANEL (b): Defect Elimination Breakdown ----------------
    out.append(
        f'<text x="830" y="46" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(b) Defect Audit Breakdown (QA-Off S1-A vs. QA-On S1-B)</text>'
    )
    out.extend(
        [
            '<rect x="832" y="61" width="14" height="12" rx="2" fill="#DC2626"/>',
            f'<text x="852" y="72.5" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">QA-Off (S1-A) Defects</text>',
            '<rect x="1008" y="61" width="14" height="12" rx="2" fill="#10B981"/>',
            f'<text x="1028" y="72.5" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">QA-On (S1-B) Residual Defects</text>',
        ]
    )

    bx0, bx1 = 886, 1558
    by0, by1 = 96, 466
    out.append(f'<rect x="{bx0}" y="{by0}" width="{bx1-bx0}" height="{by1-by0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_max_b = 30.0

    def sy_b(cnt: float) -> float:
        return by1 - (cnt / y_max_b) * (by1 - by0)

    for yt in (0, 5, 10, 15, 20, 25, 30):
        yp = sy_b(float(yt))
        out.append(f'<line x1="{bx0}" y1="{yp:.1f}" x2="{bx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{bx0-10}" y="{yp+4.5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.5" fill="#334155">{yt}</text>')

    out.append(f'<text x="836" y="{(by0+by1)/2:.1f}" text-anchor="middle" transform="rotate(-90 836 {(by0+by1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13.2" font-weight="600" fill="#1E293B">Observed Defect Count (lower is better)</text>')
    out.append(f'<text x="{(bx0+bx1)/2:.1f}" y="{by1+58}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.8" font-weight="600" fill="#1E293B">Defect Category (Deterministic Audit, N = {n_items} Segments)</text>')

    d_w = (bx1 - bx0) / len(defects)
    dbw = 68.0
    dgap = 18.0
    for di, (d_title, d_unit, c_off, c_on, badge_txt) in enumerate(defects):
        dcx = bx0 + d_w * (di + 0.5)
        x_off = dcx - dgap / 2 - dbw
        x_on = dcx + dgap / 2
        y_off = sy_b(float(c_off))
        y_on = sy_b(float(c_on))

        out.append(f'<rect x="{x_off:.1f}" y="{y_off:.1f}" width="{dbw}" height="{by1-y_off:.1f}" rx="4" fill="#EF4444" fill-opacity="0.88" stroke="#B91C1C" stroke-width="1.5"/>')
        if c_on > 0:
            out.append(f'<rect x="{x_on:.1f}" y="{y_on:.1f}" width="{dbw}" height="{by1-y_on:.1f}" rx="3" fill="#10B981" fill-opacity="0.90" stroke="#047857" stroke-width="1.5"/>')
            out.append(f'<text x="{x_on+dbw/2:.1f}" y="{y_on-10:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="14" font-weight="700" fill="#047857">{c_on}</text>')
            out.append(f'<text x="{x_on+dbw/2:.1f}" y="{y_on-28:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.2" font-weight="600" fill="#92400E">silent†</text>')
        else:
            out.append(f'<rect x="{x_on:.1f}" y="{y_on-3:.1f}" width="{dbw}" height="3" rx="1.5" fill="#10B981" stroke="#047857" stroke-width="1"/>')
            out.append(f'<text x="{x_on+dbw/2:.1f}" y="{y_on-10:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="14" font-weight="700" fill="#047857">{c_on}</text>')

        out.append(f'<text x="{x_off+dbw/2:.1f}" y="{y_off-9:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="14" font-weight="700" fill="#991B1B">{c_off}</text>')

        pill_w = 132
        px_c = dcx - pill_w / 2
        py_c = max(by0 + 14, min(y_off - 54, by1 - 88))
        out.append(f'<rect x="{px_c:.1f}" y="{py_c:.1f}" width="{pill_w}" height="24" rx="12" fill="#ECFDF5" stroke="#059669" stroke-width="1.3"/>')
        out.append(f'<text x="{dcx:.1f}" y="{py_c+15.8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#047857">{esc(badge_txt)}</text>')

        out.append(f'<text x="{dcx:.1f}" y="{by1+21}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.6" font-weight="700" fill="#0F172A">{esc(d_title)}</text>')
        out.append(f'<text x="{dcx:.1f}" y="{by1+36}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" fill="#64748B">{esc(d_unit)}</text>')

    # Summary callout badge inside Panel (b) upper-left white space
    out.append(f'<rect x="{bx0+16}" y="{by0+14}" width="388" height="58" rx="7" fill="#ECFDF5" stroke="#059669" stroke-width="1.4"/>')
    out.append(
        f'<text x="{bx0+28}" y="{by0+36}" font-family="{FONT_FAMILY}" font-size="12.2" font-weight="700" fill="#065F46">'
        f'{eliminated}/{def_items_off} eliminated ({fmt_en(elim_pct, 1)}%); {clean_items_on}/{n_items} clean ({fmt_en(clean_pct_on, 1)}%)</text>'
    )
    out.append(
        f'<text x="{bx0+28}" y="{by0+56}" font-family="{FONT_FAMILY}" font-size="11.4" fill="#047857">'
        f'Defect rate: {fmt_en(def_pct_off, 1)}% → {fmt_en(def_pct_on, 1)}%  |  McNemar p = {mc_p_str} (b = {mc_b}, c = {mc_c})</text>'
    )

    out.append(
        f'<text x="830" y="550" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">*Of {n_source_tokens} tech tokens ({tok_corr} corrupted + {tok_ws} spacing). †2 silent untranslated (eval-395, -396). Fail-safes: {off_def["final_failsafe_count"]} → {on_def["final_failsafe_count"]}.</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {
        "n_items": n_items,
        "n_tech": n_tech,
        "n_source_tokens": n_source_tokens,
        "n_negative_guards": n_neg_guards,
        "xml_off": xml_off,
        "xml_on": xml_on,
        "gen_off": gen_off,
        "gen_on": gen_on,
        "tok_off": tok_off,
        "tok_on": tok_on,
        "tok_corr": tok_corr,
        "tok_ws": tok_ws,
        "defective_items_off": def_items_off,
        "defective_items_on": def_items_on,
        "clean_items_on": clean_items_on,
        "mcnemar_b": mc_b,
        "mcnemar_c": mc_c,
        "mcnemar_p": mc_p,
    }
