"""Figure 5 SVG builder: Skenario 2 Pareto & Skenario 3 Batch Size."""

from __future__ import annotations

import math
from typing import Any

from charts.renderer import FONT_FAMILY, esc, fmt_en, fmt_id, load_json, rep_stat


def _build_figure5_en_svg() -> tuple[str, dict[str, Any]]:
    """Build English SINTA 2 two-panel Pareto (S2 incl. S2-A0) & Batch Size (S3) SVG."""
    stats = load_json("sinta2_statistical_analysis.json")
    s1_s2_summaries = stats["s1_s2_model_summaries"]

    s2_specs = [
        ("S2-A", "Gemma 4 E4B (Modelfile)*", "pareto"),
        ("S2-A0", "Gemma 4 E4B (stock)", "stock"),
        ("S2-B", "Gemma 4 E2B (stock)", "gpu100"),
        ("S2-C", "Qwen 3.5 4B", "gpu100"),
        ("S2-D", "Qwen 3 8B", "gpu100"),
        ("S2-E", "Gemma 4 12B (stock)", "partial"),
    ]
    s2_points: list[dict[str, Any]] = []
    for code, label, kind in s2_specs:
        entry = s1_s2_summaries[code]
        rs = entry["repeated_stats"]
        s2_points.append(
            {
                "code": code,
                "label": label,
                "model": str(entry.get("model", "")),
                "file": str(entry.get("file", "")),
                "kind": kind,
                "chrf_mean": float(rs["mean_chrf"]["mean"]),
                "chrf_sd": float(rs["mean_chrf"]["sd"] or 0.0),
                "time_mean": float(rs["total_elapsed_s"]["mean"]),
                "time_sd": float(rs["total_elapsed_s"]["sd"] or 0.0),
                "tok_s": float(rs["tokens_per_sec"]["mean"]),
                "fb": float(rs["fallback_rate"]["mean"]),
                "fb_sd": float(rs["fallback_rate"]["sd"] or 0.0),
                "fs": float(rs["final_failsafe_rate"]["mean"]),
                "vram_mb": float(rs["gpu_vram_mb"]["mean"]),
                "gpu_pct": int(round(float(rs["gpu_percent"]["mean"]))),
                "ttpr": float(rs["mean_technical_preservation"]["mean"]),
            }
        )

    s3_specs = [
        ("BS-1", 1, "s3_bs1.json", False),
        ("BS-5", 5, "s3_bs5.json", False),
        ("BS-10", 10, "s1_mask_t0.json", True),
        ("BS-20", 20, "s3_bs20.json", False),
    ]
    s3_rows: list[dict[str, Any]] = []
    for bs_label, bs_num, fn, is_opt in s3_specs:
        rpt = load_json(fn)
        n_items = int(rpt.get("total_items", 500))
        n_batches = math.ceil(n_items / bs_num)
        sub_lbl = f"{n_batches} batches (Optimal)" if is_opt else f"{n_batches} batches"
        t_m, t_sd = rep_stat(rpt, "total_elapsed_s")
        chrf_m, _ = rep_stat(rpt, "mean_chrf")
        fb_m, fb_sd = rep_stat(rpt, "fallback_rate")
        s3_rows.append(
            {
                "bs": bs_label,
                "sub": sub_lbl,
                "file": fn,
                "model": str(rpt.get("model", "")),
                "vram_mb": float(rpt.get("gpu_vram_mb", 0.0)),
                "is_opt": is_opt,
                "n_items": n_items,
                "time_mean": t_m,
                "time_sd": t_sd,
                "chrf": chrf_m,
                "fb": fb_m,
                "fb_sd": fb_sd,
                "reg": int(rpt.get("token_regression_count", 0)),
                "ttpr": rep_stat(rpt, "mean_technical_preservation")[0],
            }
        )
    bs1_ref = round(s3_rows[0]["time_mean"], 2)
    for row in s3_rows:
        denom = round(row["time_mean"], 2)
        row["speedup"] = (bs1_ref / denom) if denom > 0 else 0.0

    s1_mask_rpt = load_json("s1_mask_t0.json")
    s2_n_items = int(s1_mask_rpt.get("total_items", 500))
    s2_tech_items = int(s1_mask_rpt.get("technical_token_items", 340))
    s2_repeats = int(s1_mask_rpt.get("repeats", 3))
    s3_n_items = int(s3_rows[0].get("n_items", s2_n_items))

    # Extract paired S2-A vs S2-A0 chrF test for honest annotation
    s2_a_vs_a0 = stats["paired_significance_tests"]["s2_a_vs_baselines"]["S2-A_vs_S2-A0"]["all_items"]["metrics"]["chrf"]
    p_a_vs_a0 = float(s2_a_vs_a0["wilcoxon"]["p_value"])
    a_fb = next(p for p in s2_points if p["code"] == "S2-A")["fb"]
    a0_fb = next(p for p in s2_points if p["code"] == "S2-A0")["fb"]
    fb_ratio = (a0_fb / a_fb) if a_fb > 0 else 0.0

    W, H = 1600, 640
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        '<rect x="18" y="14" width="774" height="612" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="808" y="14" width="774" height="612" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): S2 Pareto (incl. S2-A0 stock) ----------------
    out.append(
        f'<text x="40" y="44" font-family="{FONT_FAMILY}" font-size="16.2" font-weight="700" fill="#1E3A5F">(a) Scenario 2 Pareto: Quality (chrF) vs. Total Time (Log Scale)</text>'
    )
    out.extend(
        [
            '<circle cx="48" cy="67" r="6" fill="#10B981" stroke="#065F46" stroke-width="1.5"/>',
            f'<text x="59" y="71.5" font-family="{FONT_FAMILY}" font-size="11.4" fill="#334155">Modelfile (Pareto)</text>',
            '<polygon points="175,60 182,67 175,74 168,67" fill="#F59E0B" stroke="#92400E" stroke-width="1.4"/>',
            f'<text x="187" y="71.5" font-family="{FONT_FAMILY}" font-size="11.4" fill="#334155">Stock E4B (S2-A0)</text>',
            '<circle cx="305" cy="67" r="6" fill="#3B82F6" stroke="#1E40AF" stroke-width="1.5"/>',
            f'<text x="316" y="71.5" font-family="{FONT_FAMILY}" font-size="11.4" fill="#334155">100% GPU Baseline</text>',
            '<circle cx="439" cy="67" r="6" fill="#EF4444" stroke="#991B1B" stroke-width="1.5"/>',
            f'<text x="450" y="71.5" font-family="{FONT_FAMILY}" font-size="11.4" fill="#334155">Partial Offload (70% GPU)</text>',
            '<line x1="604" y1="67" x2="634" y2="67" stroke="#059669" stroke-width="2" stroke-dasharray="5,4"/>',
            f'<text x="641" y="71.5" font-family="{FONT_FAMILY}" font-size="11.4" fill="#334155">Pareto Frontier</text>',
        ]
    )

    ax0, ax1 = 98, 770
    ay0, ay1 = 92, 514
    out.append(f'<rect x="{ax0}" y="{ay0}" width="{ax1-ax0}" height="{ay1-ay0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_min_a, y_max_a = 74.6, 85.0
    x_min_a, x_max_a = 175.0, 3400.0

    def sx_a(sec: float) -> float:
        lo, hi = math.log10(x_min_a), math.log10(x_max_a)
        return ax0 + (math.log10(max(sec, 1e-6)) - lo) / (hi - lo) * (ax1 - ax0)

    def sy_a(chrf: float) -> float:
        return ay1 - (chrf - y_min_a) / (y_max_a - y_min_a) * (ay1 - ay0)

    for yt in (76.0, 78.0, 80.0, 82.0, 84.0):
        yp = sy_a(yt)
        out.append(f'<line x1="{ax0}" y1="{yp:.1f}" x2="{ax1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{ax0-10}" y="{yp+4.5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">{fmt_en(yt, 0)}</text>')

    for xt in (200, 300, 500, 1000, 2000, 3000):
        xp = sx_a(float(xt))
        out.append(f'<line x1="{xp:.1f}" y1="{ay0}" x2="{xp:.1f}" y2="{ay1}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{xp:.1f}" y="{ay1+21}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">{fmt_en(float(xt), 0)}</text>')

    out.append(f'<text x="{(ax0+ax1)/2:.1f}" y="{ay1+50}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Inference Time per Run, Log Scale (s) — lower is faster</text>')
    out.append(f'<text x="42" y="{(ay0+ay1)/2:.1f}" text-anchor="middle" transform="rotate(-90 42 {(ay0+ay1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Mean chrF (0–100) — higher is better</text>')

    p_by_code = {p["code"]: p for p in s2_points}
    p_s2a = p_by_code["S2-A"]
    p_s2e = p_by_code["S2-E"]
    out.append(
        f'<line x1="{sx_a(p_s2a["time_mean"]):.1f}" y1="{sy_a(p_s2a["chrf_mean"]):.1f}" '
        f'x2="{sx_a(p_s2e["time_mean"]):.1f}" y2="{sy_a(p_s2e["chrf_mean"]):.1f}" '
        'stroke="#059669" stroke-width="2.2" stroke-dasharray="6,4" opacity="0.85"/>'
    )

    # Carefully placed non-overlapping callouts for all 6 models
    callout_boxes = {
        "S2-A": {"bx": 110, "by": 106, "w": 272, "h": 62, "fill": "#ECFDF5", "stroke": "#059669"},
        "S2-A0": {"bx": 424, "by": 106, "w": 332, "h": 62, "fill": "#FFFBEB", "stroke": "#D97706"},
        "S2-E": {"bx": 484, "by": 234, "w": 272, "h": 62, "fill": "#FEF2F2", "stroke": "#DC2626"},
        "S2-B": {"bx": 300, "by": 314, "w": 262, "h": 62, "fill": "#EFF6FF", "stroke": "#2563EB"},
        "S2-C": {"bx": 110, "by": 440, "w": 256, "h": 62, "fill": "#EFF6FF", "stroke": "#2563EB"},
        "S2-D": {"bx": 484, "by": 440, "w": 272, "h": 62, "fill": "#EFF6FF", "stroke": "#2563EB"},
    }
    colors_map = {
        "pareto": ("#10B981", "#065F46"),
        "stock": ("#F59E0B", "#92400E"),
        "gpu100": ("#3B82F6", "#1E40AF"),
        "partial": ("#EF4444", "#991B1B"),
    }

    # Draw callout connectors and boxes first? No: draw error bars + markers first, or connectors under markers
    for pt in s2_points:
        cx = sx_a(pt["time_mean"])
        cy = sy_a(pt["chrf_mean"])
        cfg = callout_boxes[pt["code"]]
        bx, by, bw, bh = cfg["bx"], cfg["by"], cfg["w"], cfg["h"]
        near_x = max(bx, min(cx, bx + bw))
        near_y = max(by, min(cy, by + bh))
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{near_x:.1f}" y2="{near_y:.1f}" stroke="{cfg["stroke"]}" stroke-width="1.3" opacity="0.85"/>')

    for pt in s2_points:
        cx = sx_a(pt["time_mean"])
        cy = sy_a(pt["chrf_mean"])
        if pt["time_sd"] > 0:
            x_lo = sx_a(max(x_min_a, pt["time_mean"] - pt["time_sd"]))
            x_hi = sx_a(min(x_max_a, pt["time_mean"] + pt["time_sd"]))
            out.append(f'<line x1="{x_lo:.1f}" y1="{cy:.1f}" x2="{x_hi:.1f}" y2="{cy:.1f}" stroke="#475569" stroke-width="1.6"/>')
            out.append(f'<line x1="{x_lo:.1f}" y1="{cy-4:.1f}" x2="{x_lo:.1f}" y2="{cy+4:.1f}" stroke="#475569" stroke-width="1.6"/>')
            out.append(f'<line x1="{x_hi:.1f}" y1="{cy-4:.1f}" x2="{x_hi:.1f}" y2="{cy+4:.1f}" stroke="#475569" stroke-width="1.6"/>')
        if pt["chrf_sd"] > 0:
            y_lo = sy_a(pt["chrf_mean"] - pt["chrf_sd"])
            y_hi = sy_a(pt["chrf_mean"] + pt["chrf_sd"])
            out.append(f'<line x1="{cx:.1f}" y1="{y_lo:.1f}" x2="{cx:.1f}" y2="{y_hi:.1f}" stroke="#475569" stroke-width="1.6"/>')

        r = 7.0 + 10.5 * math.sqrt(pt["vram_mb"] / 6000.0)
        fill_c, stroke_c = colors_map[pt["kind"]]
        if pt["kind"] == "stock":
            out.append(
                f'<polygon points="{cx:.1f},{cy-r:.1f} {cx+r:.1f},{cy:.1f} {cx:.1f},{cy+r:.1f} {cx-r:.1f},{cy:.1f}" '
                f'fill="{fill_c}" fill-opacity="0.88" stroke="{stroke_c}" stroke-width="2.2"/>'
            )
        else:
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill_c}" fill-opacity="0.84" stroke="{stroke_c}" stroke-width="2.2"/>')

    for pt in s2_points:
        cfg = callout_boxes[pt["code"]]
        bx, by, bw, bh = cfg["bx"], cfg["by"], cfg["w"], cfg["h"]
        out.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh}" rx="6" fill="{cfg["fill"]}" stroke="{cfg["stroke"]}" stroke-width="1.2"/>')
        line1 = f"{pt['code']}: {pt['label']}"
        line2 = f"chrF {fmt_en(pt['chrf_mean'], 2)} | {fmt_en(pt['time_mean'], 1)} s"
        if pt["code"] == "S2-A0":
            line3 = f"VRAM {fmt_en(pt['vram_mb'], 0)} MiB ({pt['gpu_pct']}% GPU) | FB {fmt_en(pt['fb'], 1)}% ({fmt_en(fb_ratio, 2)}× S2-A)"
        else:
            line3 = f"VRAM {fmt_en(pt['vram_mb'], 0)} MiB ({pt['gpu_pct']}% GPU) | FB {fmt_en(pt['fb'], 1)}%"
        out.append(f'<text x="{bx+9:.1f}" y="{by+18.5:.1f}" font-family="{FONT_FAMILY}" font-size="11.8" font-weight="700" fill="#0F172A">{esc(line1)}</text>')
        out.append(f'<text x="{bx+9:.1f}" y="{by+36:.1f}" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="600" fill="#1E293B">{esc(line2)}</text>')
        out.append(f'<text x="{bx+9:.1f}" y="{by+52.5:.1f}" font-family="{FONT_FAMILY}" font-size="10.6" fill="#334155">{esc(line3)}</text>')

    out.append(
        f'<text x="40" y="592" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">N = {s2_n_items} ({s2_tech_items} tokenized), T = 0.0, mean ± SD (n = {s2_repeats}), RTX 4060 8 GB. Marker size ∝ VRAM.</text>'
    )
    out.append(
        f'<text x="40" y="610" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">*S2-A (Modelfile) vs. S2-A0 (stock): chrF Wilcoxon p = {fmt_en(p_a_vs_a0, 2)} (n.s.), FB {fmt_en(fb_ratio, 2)}× lower.</text>'
    )

    # ---------------- PANEL (b): S3 Batch Size ----------------
    out.append(
        f'<text x="830" y="44" font-family="{FONT_FAMILY}" font-size="16.2" font-weight="700" fill="#1E3A5F">(b) Scenario 3 Batch Size: Time, Speedup &amp; Fallback Rate</text>'
    )
    out.extend(
        [
            '<rect x="838" y="61" width="14" height="12" rx="2" fill="#3B82F6"/>',
            f'<text x="858" y="71.5" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Total Time (s)</text>',
            '<rect x="960" y="61" width="14" height="12" rx="2" fill="#10B981"/>',
            f'<text x="980" y="71.5" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Optimal Point (BS-10)</text>',
            '<line x1="1128" y1="67" x2="1158" y2="67" stroke="#DC2626" stroke-width="2.5"/>',
            '<circle cx="1143" cy="67" r="4.5" fill="#DC2626"/>',
            f'<text x="1166" y="71.5" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Batch Fallback Rate (%) [Right Axis]</text>',
        ]
    )

    bx0, bx1 = 898, 1496
    by0, by1 = 92, 514
    out.append(f'<rect x="{bx0}" y="{by0}" width="{bx1-bx0}" height="{by1-by0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    t_max_b = 1800.0
    fb_max_b = 10.0

    def sy_time(sec: float) -> float:
        return by1 - (sec / t_max_b) * (by1 - by0)

    def sy_fb(pct: float) -> float:
        return by1 - (pct / fb_max_b) * (by1 - by0)

    for yt in (0, 300, 600, 900, 1200, 1500, 1800):
        yp = sy_time(float(yt))
        out.append(f'<line x1="{bx0}" y1="{yp:.1f}" x2="{bx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{bx0-10}" y="{yp+4.5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">{fmt_en(float(yt), 0)}</text>')

    for yf in (0, 2, 4, 6, 8, 10):
        yp = sy_fb(float(yf))
        out.append(f'<text x="{bx1+10}" y="{yp+4.5:.1f}" text-anchor="start" font-family="{FONT_FAMILY}" font-size="12.2" fill="#DC2626">{yf}%</text>')

    out.append(f'<text x="836" y="{(by0+by1)/2:.1f}" text-anchor="middle" transform="rotate(-90 836 {(by0+by1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Inference Time, mean ± SD (s)</text>')
    out.append(f'<text x="1556" y="{(by0+by1)/2:.1f}" text-anchor="middle" transform="rotate(90 1556 {(by0+by1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#DC2626">Batch Fallback Rate (%)</text>')
    out.append(f'<text x="{(bx0+bx1)/2:.1f}" y="{by1+50}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Batch Size Configuration (N = {s3_n_items} segments, Gemma 4 E4B QAT)</text>')

    slot_w = (bx1 - bx0) / len(s3_rows)
    bar_w = 88.0
    fb_points: list[tuple[float, float, dict[str, Any]]] = []

    for i, row in enumerate(s3_rows):
        cx = bx0 + slot_w * (i + 0.5)
        bar_x = cx - bar_w / 2
        bar_y = sy_time(row["time_mean"])
        bar_h = by1 - bar_y
        fill_b = "#10B981" if row["is_opt"] else "#3B82F6"
        stroke_b = "#047857" if row["is_opt"] else "#1D4ED8"
        out.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w}" height="{bar_h:.1f}" rx="4" fill="{fill_b}" fill-opacity="0.88" stroke="{stroke_b}" stroke-width="1.6"/>')

        if row["time_sd"] > 0:
            y_hi = sy_time(row["time_mean"] + row["time_sd"])
            y_lo = sy_time(max(0.0, row["time_mean"] - row["time_sd"]))
            out.append(f'<line x1="{cx:.1f}" y1="{y_hi:.1f}" x2="{cx:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_hi:.1f}" x2="{cx+7:.1f}" y2="{y_hi:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_lo:.1f}" x2="{cx+7:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            top_label_y = y_hi - 8
        else:
            top_label_y = bar_y - 8

        if i == 0:
            out.append(f'<text x="{cx:.1f}" y="{top_label_y - 15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.2" font-weight="700" fill="#0F172A">{fmt_en(row["time_mean"], 2)} s</text>')
            out.append(f'<text x="{cx:.1f}" y="{top_label_y:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#1D4ED8">({fmt_en(row["speedup"], 2)}×)</text>')
        else:
            lbl_mid = bar_y + bar_h * 0.56
            out.append(f'<text x="{cx:.1f}" y="{lbl_mid - 4:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12" font-weight="700" fill="#FFFFFF">{fmt_en(row["time_mean"], 2)} s</text>')
            out.append(f'<text x="{cx:.1f}" y="{lbl_mid + 12:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#FFFFFF">({fmt_en(row["speedup"], 2)}×)</text>')

        out.append(f'<text x="{cx:.1f}" y="{by1+20}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.6" font-weight="700" fill="#0F172A">{esc(row["bs"])}</text>')
        out.append(f'<text x="{cx:.1f}" y="{by1+35}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">{esc(row["sub"])}</text>')

        fb_points.append((cx, sy_fb(row["fb"]), row))

    poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in fb_points)
    out.append(f'<polyline points="{poly_pts}" fill="none" stroke="#DC2626" stroke-width="2.8"/>')

    for idx, (fx, fy, row) in enumerate(fb_points):
        out.append(f'<circle cx="{fx:.1f}" cy="{fy:.1f}" r="5.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="2"/>')
        badge_txt = f"FB {fmt_en(row['fb'], 2)}%"
        if idx == 3:
            badge_w, badge_h = 160, 42
            bx_p = fx - badge_w / 2 - 4
            by_p = fy - 56
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#FEF2F2" stroke="#DC2626" stroke-width="1.2"/>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+17:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#B91C1C">{badge_txt}</text>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+33:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.4" fill="#991B1B">{row["reg"]} token reg. (TTPR {fmt_en(row["ttpr"], 4)})</text>')
        elif idx == 2:
            badge_w, badge_h = 156, 42
            bx_p = fx - badge_w / 2
            by_p = fy - 102
            out.append(f'<line x1="{fx:.1f}" y1="{fy:.1f}" x2="{fx:.1f}" y2="{by_p+badge_h:.1f}" stroke="#059669" stroke-width="1.3" stroke-dasharray="3,2"/>')
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#ECFDF5" stroke="#059669" stroke-width="1.3"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+17:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#DC2626">{badge_txt}</text>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+33:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.4" font-weight="600" fill="#047857">{row["reg"]} token reg. (TTPR {fmt_en(row["ttpr"], 4)})</text>')
        else:
            badge_w, badge_h = 84, 22
            bx_p = fx - badge_w / 2
            by_p = fy - 32 if idx == 0 else fy - 34
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="4" fill="#FFFFFF" fill-opacity="0.96" stroke="#DC2626" stroke-width="1"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="700" fill="#DC2626">{badge_txt}</text>')

    bs1_row = s3_rows[0]
    bs10_row = s3_rows[2]
    out.append(
        f'<text x="830" y="592" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">Speedup vs. BS-1 ({fmt_en(bs1_ref, 2)} s; Gemma 4 E4B QAT Modelfile, {fmt_en(bs1_row["vram_mb"], 0)} MiB VRAM).</text>'
    )
    out.append(
        f'<text x="830" y="610" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">Source: Controlled RTX 4060 evaluation (BS-10: TTPR {fmt_en(bs10_row["ttpr"], 4)}, chrF {fmt_en(bs10_row["chrf"], 2)}, n = {s2_repeats}).</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {"s2": s2_points, "s3": s3_rows}


def build_figure5_svg(lang: str = "id") -> tuple[str, dict[str, Any]]:
    """Build Figure 5 (Scenario 2 Pareto + Scenario 3 Batch Size) SVG string."""
    if lang == "en":
        return _build_figure5_en_svg()
    s2_specs = [
        ("S2-A", "mars-translator-gemma4 (4B)*", "s1_mask_t0.json", "pareto"),
        ("S2-B", "gemma4:e2b-it-qat (2B)", "s2_e2b.json", "gpu100"),
        ("S2-C", "qwen3.5:4b (4B)", "s2_qwen35_4b.json", "gpu100"),
        ("S2-D", "qwen3:8b (8B)", "s2_qwen3_8b.json", "gpu100"),
        ("S2-E", "gemma4:12b-it-qat (12B)", "s2_12b.json", "partial"),
    ]
    s2_points: list[dict[str, Any]] = []
    for code, label, fn, kind in s2_specs:
        rpt = load_json(fn)
        chrf_m, chrf_sd = rep_stat(rpt, "mean_chrf")
        t_m, t_sd = rep_stat(rpt, "total_elapsed_s")
        tok_m, _ = rep_stat(rpt, "tokens_per_sec")
        s2_points.append(
            {
                "code": code,
                "label": label,
                "file": fn,
                "kind": kind,
                "chrf_mean": chrf_m,
                "chrf_sd": chrf_sd,
                "time_mean": t_m,
                "time_sd": t_sd,
                "tok_s": tok_m,
                "fb": float(rpt.get("fallback_rate", 0.0)),
                "vram_mb": float(rpt.get("gpu_vram_mb", 0.0)),
                "gpu_pct": int(rpt.get("gpu_percent", 0)),
                "ttpr": float(rpt.get("mean_technical_preservation", 1.0)),
            }
        )

    s3_specs = [
        ("BS-1", 1, "s3_bs1.json", False),
        ("BS-5", 5, "s3_bs5.json", False),
        ("BS-10", 10, "s1_mask_t0.json", True),
        ("BS-20", 20, "s3_bs20.json", False),
    ]
    s3_rows: list[dict[str, Any]] = []
    for bs_label, bs_num, fn, is_opt in s3_specs:
        rpt = load_json(fn)
        n_items = int(rpt.get("total_items", 300))
        n_batches = math.ceil(n_items / bs_num)
        sub_lbl = f"{n_batches} batch (Optimal)" if is_opt else f"{n_batches} batch"
        t_m, t_sd = rep_stat(rpt, "total_elapsed_s")
        chrf_m, _ = rep_stat(rpt, "mean_chrf")
        s3_rows.append(
            {
                "bs": bs_label,
                "sub": sub_lbl,
                "file": fn,
                "is_opt": is_opt,
                "n_items": n_items,
                "time_mean": t_m,
                "time_sd": t_sd,
                "chrf": chrf_m,
                "fb": float(rpt.get("fallback_rate", 0.0)),
                "reg": int(rpt.get("token_regression_count", 0)),
                "ttpr": float(rpt.get("mean_technical_preservation", 1.0)),
            }
        )
    bs1_ref = round(s3_rows[0]["time_mean"], 2)
    for row in s3_rows:
        denom = round(row["time_mean"], 2)
        row["speedup"] = (bs1_ref / denom) if denom > 0 else 0.0

    s1_mask_rpt = load_json("s1_mask_t0.json")
    s2_n_items = int(s1_mask_rpt.get("total_items", 300))
    s2_tech_items = int(s1_mask_rpt.get("technical_token_items", 208))
    s3_n_items = int(s3_rows[0].get("n_items", s2_n_items))

    W, H = 1600, 680
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        f'<text x="800" y="34" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="21" font-weight="700" fill="#0F172A">Evaluasi Komparatif Model Lokal (Skenario 2) dan Variasi Ukuran Batch (Skenario 3)</text>',
        f'<text x="800" y="57" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13.5" fill="#475569">Korpus uji N = {s2_n_items} segmen ({s2_tech_items} bertoken teknis), greedy decoding (T = 0,0, top_p = 1,0), 1 warm-up batch, rata-rata ± SD (n = 3) pada RTX 4060 8 GB</text>',
        '<rect x="24" y="76" width="762" height="584" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="814" y="76" width="762" height="584" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): S2 Pareto ----------------
    out.append(
        f'<text x="46" y="106" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(a) Kurva Pareto Skenario 2: Mutu (chrF) vs Total Waktu (Skala Log)</text>'
    )
    out.extend(
        [
            '<circle cx="56" cy="128" r="6" fill="#059669" stroke="#065F46" stroke-width="1.5"/>',
            f'<text x="68" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Pareto Optimal (100% GPU)</text>',
            '<circle cx="242" cy="128" r="6" fill="#2563EB" stroke="#1E40AF" stroke-width="1.5"/>',
            f'<text x="254" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Pembanding 100% GPU</text>',
            '<circle cx="412" cy="128" r="6" fill="#DC2626" stroke="#991B1B" stroke-width="1.5"/>',
            f'<text x="424" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Partial Offload (70% GPU)</text>',
            '<line x1="595" y1="128" x2="625" y2="128" stroke="#059669" stroke-width="2" stroke-dasharray="5,4"/>',
            f'<text x="632" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Frontir Pareto</text>',
        ]
    )

    ax0, ax1 = 104, 760
    ay0, ay1 = 152, 562
    out.append(f'<rect x="{ax0}" y="{ay0}" width="{ax1-ax0}" height="{ay1-ay0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_min_a, y_max_a = 74.6, 84.0
    x_min_a, x_max_a = 180.0, 2200.0

    def sx_a(sec: float) -> float:
        lo, hi = math.log10(x_min_a), math.log10(x_max_a)
        return ax0 + (math.log10(max(sec, 1e-6)) - lo) / (hi - lo) * (ax1 - ax0)

    def sy_a(chrf: float) -> float:
        return ay1 - (chrf - y_min_a) / (y_max_a - y_min_a) * (ay1 - ay0)

    for yt in (76.0, 77.0, 78.0, 79.0, 80.0, 81.0, 82.0, 83.0, 84.0):
        yp = sy_a(yt)
        out.append(f'<line x1="{ax0}" y1="{yp:.1f}" x2="{ax1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        if int(yt) % 2 == 0 or yt == 76.0:
            out.append(f'<text x="{ax0-10}" y="{yp+4:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{fmt_id(yt, 0)}</text>')

    for xt in (200, 300, 500, 1000, 1500, 2000):
        xp = sx_a(float(xt))
        out.append(f'<line x1="{xp:.1f}" y1="{ay0}" x2="{xp:.1f}" y2="{ay1}" stroke="#E2E8F0" stroke-width="1"/>')
        lbl_x = f"{xt:,}".replace(",", ".")
        out.append(f'<text x="{xp:.1f}" y="{ay1+20}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{lbl_x}</text>')

    out.append(f'<text x="{(ax0+ax1)/2:.1f}" y="{ay1+52}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Waktu Eksekusi per Lintasan, Skala Log (s) — lebih kiri lebih cepat</text>')
    out.append(f'<text x="48" y="{(ay0+ay1)/2:.1f}" text-anchor="middle" transform="rotate(-90 48 {(ay0+ay1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Mean chrF (0–100) — lebih atas lebih akurat</text>')

    p_s2a = s2_points[0]
    p_s2e = s2_points[4]
    out.append(
        f'<line x1="{sx_a(p_s2a["time_mean"]):.1f}" y1="{sy_a(p_s2a["chrf_mean"]):.1f}" '
        f'x2="{sx_a(p_s2e["time_mean"]):.1f}" y2="{sy_a(p_s2e["chrf_mean"]):.1f}" '
        'stroke="#059669" stroke-width="2.2" stroke-dasharray="6,4" opacity="0.8"/>'
    )

    callout_cfg = {
        "S2-A": {"dx": -145, "dy": -92, "w": 248, "h": 58, "fill": "#ECFDF5", "stroke": "#059669"},
        "S2-B": {"dx": 24, "dy": -12, "w": 224, "h": 58, "fill": "#EFF6FF", "stroke": "#2563EB"},
        "S2-C": {"dx": -192, "dy": 22, "w": 212, "h": 56, "fill": "#EFF6FF", "stroke": "#2563EB"},
        "S2-D": {"dx": -212, "dy": -88, "w": 212, "h": 56, "fill": "#EFF6FF", "stroke": "#2563EB"},
        "S2-E": {"dx": -248, "dy": 24, "w": 242, "h": 58, "fill": "#FEF2F2", "stroke": "#DC2626"},
    }
    colors_map = {
        "pareto": ("#10B981", "#065F46"),
        "gpu100": ("#3B82F6", "#1E40AF"),
        "partial": ("#EF4444", "#991B1B"),
    }

    for pt in s2_points:
        cx = sx_a(pt["time_mean"])
        cy = sy_a(pt["chrf_mean"])
        if pt["time_sd"] > 0:
            x_lo = sx_a(max(x_min_a, pt["time_mean"] - pt["time_sd"]))
            x_hi = sx_a(min(x_max_a, pt["time_mean"] + pt["time_sd"]))
            out.append(f'<line x1="{x_lo:.1f}" y1="{cy:.1f}" x2="{x_hi:.1f}" y2="{cy:.1f}" stroke="#64748B" stroke-width="1.6"/>')
            out.append(f'<line x1="{x_lo:.1f}" y1="{cy-4:.1f}" x2="{x_lo:.1f}" y2="{cy+4:.1f}" stroke="#64748B" stroke-width="1.6"/>')
            out.append(f'<line x1="{x_hi:.1f}" y1="{cy-4:.1f}" x2="{x_hi:.1f}" y2="{cy+4:.1f}" stroke="#64748B" stroke-width="1.6"/>')
        if pt["chrf_sd"] > 0:
            y_lo = sy_a(pt["chrf_mean"] - pt["chrf_sd"])
            y_hi = sy_a(pt["chrf_mean"] + pt["chrf_sd"])
            out.append(f'<line x1="{cx:.1f}" y1="{y_lo:.1f}" x2="{cx:.1f}" y2="{y_hi:.1f}" stroke="#64748B" stroke-width="1.6"/>')

        r = 7.5 + 11.0 * math.sqrt(pt["vram_mb"] / 6000.0)
        fill_c, stroke_c = colors_map[pt["kind"]]
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill_c}" fill-opacity="0.82" stroke="{stroke_c}" stroke-width="2.2"/>')

        cfg = callout_cfg[pt["code"]]
        bx = max(ax0 + 8, min(ax1 - cfg["w"] - 8, cx + cfg["dx"]))
        by = max(ay0 + 8, min(ay1 - cfg["h"] - 8, cy + cfg["dy"]))
        near_x = max(bx, min(cx, bx + cfg["w"]))
        near_y = max(by, min(cy, by + cfg["h"]))
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{near_x:.1f}" y2="{near_y:.1f}" stroke="{cfg["stroke"]}" stroke-width="1.2" opacity="0.75"/>')
        out.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{cfg["w"]}" height="{cfg["h"]}" rx="6" fill="{cfg["fill"]}" stroke="{cfg["stroke"]}" stroke-width="1.2"/>')
        line1 = f"{pt['code']}: {pt['label']}"
        line2 = f"chrF {fmt_id(pt['chrf_mean'], 2)} | {fmt_id(pt['time_mean'], 1)} s"
        line3 = f"VRAM {fmt_id(pt['vram_mb'], 0)} MiB ({pt['gpu_pct']}% GPU) | FB {fmt_id(pt['fb'], 1)}%"
        out.append(f'<text x="{bx+8:.1f}" y="{by+17:.1f}" font-family="{FONT_FAMILY}" font-size="11.8" font-weight="700" fill="#0F172A">{esc(line1)}</text>')
        out.append(f'<text x="{bx+8:.1f}" y="{by+33:.1f}" font-family="{FONT_FAMILY}" font-size="11" font-weight="600" fill="#1E293B">{esc(line2)}</text>')
        out.append(f'<text x="{bx+8:.1f}" y="{by+48:.1f}" font-family="{FONT_FAMILY}" font-size="10.5" fill="#475569">{esc(line3)}</text>')

    out.append(
        f'<text x="46" y="644" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">*S2-A memakai Modelfile (mars-translator-gemma4:latest); S2-B..S2-E memakai prompt runtime standar (T = 0,0, think = False).</text>'
    )

    # ---------------- PANEL (b): S3 Batch Size ----------------
    out.append(
        f'<text x="836" y="106" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(b) Dampak Ukuran Batch Skenario 3: Waktu, Percepatan &amp; Fallback Rate</text>'
    )
    out.extend(
        [
            '<rect x="844" y="121" width="14" height="12" rx="2" fill="#3B82F6"/>',
            f'<text x="864" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Total Waktu (s)</text>',
            '<rect x="976" y="121" width="14" height="12" rx="2" fill="#059669"/>',
            f'<text x="996" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Titik Optimal (BS-10)</text>',
            '<line x1="1148" y1="127" x2="1176" y2="127" stroke="#DC2626" stroke-width="2.5"/>',
            '<circle cx="1162" cy="127" r="4.5" fill="#DC2626"/>',
            f'<text x="1184" y="132" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Batch Fallback Rate (%) [Sumbu Kanan]</text>',
        ]
    )

    bx0, bx1 = 898, 1488
    by0, by1 = 152, 562
    out.append(f'<rect x="{bx0}" y="{by0}" width="{bx1-bx0}" height="{by1-by0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    t_max_b = 1100.0
    fb_max_b = 16.0

    def sy_time(sec: float) -> float:
        return by1 - (sec / t_max_b) * (by1 - by0)

    def sy_fb(pct: float) -> float:
        return by1 - (pct / fb_max_b) * (by1 - by0)

    for yt in (0, 200, 400, 600, 800, 1000):
        yp = sy_time(float(yt))
        out.append(f'<line x1="{bx0}" y1="{yp:.1f}" x2="{bx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        lbl_t = f"{yt:,}".replace(",", ".")
        out.append(f'<text x="{bx0-10}" y="{yp+4:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{lbl_t}</text>')

    for yf in (0, 4, 8, 12, 16):
        yp = sy_fb(float(yf))
        out.append(f'<text x="{bx1+10}" y="{yp+4:.1f}" text-anchor="start" font-family="{FONT_FAMILY}" font-size="12" fill="#DC2626">{yf}%</text>')

    out.append(f'<text x="840" y="{(by0+by1)/2:.1f}" text-anchor="middle" transform="rotate(-90 840 {(by0+by1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Waktu Eksekusi, rata-rata ± SD (s)</text>')
    out.append(f'<text x="1552" y="{(by0+by1)/2:.1f}" text-anchor="middle" transform="rotate(90 1552 {(by0+by1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#DC2626">Persentase Batch Fallback (%)</text>')
    out.append(f'<text x="{(bx0+bx1)/2:.1f}" y="{by1+52}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Konfigurasi Ukuran Batch (N = {s3_n_items} segmen, mars-translator-gemma4:latest)</text>')

    slot_w = (bx1 - bx0) / len(s3_rows)
    bar_w = 78.0
    fb_points: list[tuple[float, float, dict[str, Any]]] = []

    for i, row in enumerate(s3_rows):
        cx = bx0 + slot_w * (i + 0.5)
        bar_x = cx - bar_w / 2
        bar_y = sy_time(row["time_mean"])
        bar_h = by1 - bar_y
        fill_b = "#10B981" if row["is_opt"] else "#3B82F6"
        stroke_b = "#047857" if row["is_opt"] else "#1D4ED8"
        out.append(f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w}" height="{bar_h:.1f}" rx="4" fill="{fill_b}" fill-opacity="0.88" stroke="{stroke_b}" stroke-width="1.6"/>')

        if row["time_sd"] > 0:
            y_hi = sy_time(row["time_mean"] + row["time_sd"])
            y_lo = sy_time(max(0.0, row["time_mean"] - row["time_sd"]))
            out.append(f'<line x1="{cx:.1f}" y1="{y_hi:.1f}" x2="{cx:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_hi:.1f}" x2="{cx+7:.1f}" y2="{y_hi:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_lo:.1f}" x2="{cx+7:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            top_label_y = y_hi - 8
        else:
            top_label_y = bar_y - 8

        out.append(f'<text x="{cx:.1f}" y="{top_label_y - 15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="#0F172A">{fmt_id(row["time_mean"], 2)} s</text>')
        sp_color = "#047857" if row["is_opt"] else "#1D4ED8"
        out.append(f'<text x="{cx:.1f}" y="{top_label_y:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="{sp_color}">({fmt_id(row["speedup"], 2)}×)</text>')

        out.append(f'<text x="{cx:.1f}" y="{by1+19}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="#0F172A">{esc(row["bs"])}</text>')
        out.append(f'<text x="{cx:.1f}" y="{by1+33}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.8" fill="#64748B">{esc(row["sub"])}</text>')

        fb_points.append((cx, sy_fb(row["fb"]), row))

    poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in fb_points)
    out.append(f'<polyline points="{poly_pts}" fill="none" stroke="#DC2626" stroke-width="2.8"/>')

    for idx, (fx, fy, row) in enumerate(fb_points):
        out.append(f'<circle cx="{fx:.1f}" cy="{fy:.1f}" r="5.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="2"/>')
        badge_txt = f"FB {fmt_id(row['fb'], 2)}%"
        by_off = -24
        if idx == 3:
            badge_w, badge_h = 152, 40
            bx_p = fx - badge_w / 2 - 12
            by_p = fy - 52
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#FEF2F2" stroke="#DC2626" stroke-width="1.2"/>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+16:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#B91C1C">{badge_txt}</text>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+32:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" fill="#991B1B">{row["reg"]} regresi token (TTPR {fmt_id(row["ttpr"], 4)})</text>')
        elif idx == 2:
            badge_w, badge_h = 138, 38
            bx_p = fx - badge_w / 2
            by_p = fy - 90
            out.append(f'<line x1="{fx:.1f}" y1="{fy:.1f}" x2="{fx:.1f}" y2="{by_p+badge_h:.1f}" stroke="#DC2626" stroke-width="1.2" stroke-dasharray="3,2"/>')
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#FFFFFF" stroke="#059669" stroke-width="1.3"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#DC2626">{badge_txt}</text>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+30:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="600" fill="#047857">{row["reg"]} regresi (TTPR {fmt_id(row["ttpr"], 4)})</text>')
        else:
            badge_w, badge_h = 76, 20
            bx_p = fx - badge_w / 2
            by_p = fy + by_off - 4
            if idx == 0:
                by_p = fy - 28
            elif idx == 1:
                by_p = fy - 27
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="4" fill="#FFFFFF" fill-opacity="0.95" stroke="#DC2626" stroke-width="1"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+14:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="700" fill="#DC2626">{badge_txt}</text>')

    bs10_row = s3_rows[2]
    out.append(
        f'<text x="836" y="644" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">Catatan: Percepatan (Speedup) dihitung relatif terhadap BS-1 ({fmt_id(bs1_ref, 2)} s); BS-10 mempertahankan TTPR {fmt_id(bs10_row["ttpr"], 4)} dan chrF {fmt_id(bs10_row["chrf"], 2)}.</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {"s2": s2_points, "s3": s3_rows}
