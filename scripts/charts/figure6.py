"""Figure 6 SVG builder: WebSocket Streaming E2E, Cache WAL V2, and WebVTT."""

from __future__ import annotations

import math
from typing import Any

from charts.renderer import FONT_FAMILY, esc, fmt_en, fmt_id, load_json, rep_stat


def _build_figure6_en_svg() -> tuple[str, dict[str, Any]]:
    """Build English SINTA 2 two-panel Streaming E2E & Matched SQLite WAL V2 Cache SVG."""
    stats = load_json("sinta2_statistical_analysis.json")
    s4_m = stats["s4_cold_vs_warm_matched"]
    e2e_cmp = stats["speed_anomaly_root_causes"]["e2e5_rest_bs20_vs_e2e6_ws_micro_batch5"]

    api_rpt = load_json("live_api_e2e.json")
    sub_rpt = load_json("live_subtitle_e2e.json")

    rest_ms = float(e2e_cmp["E2E-5"]["latency_ms"])
    ws_ttfw_ms = float(e2e_cmp["E2E-6"]["ws_ttfw_ms"])
    ws_total_ms = float(e2e_cmp["E2E-6"]["ws_total_ms"])
    ws_ttfw_ratio = float(e2e_cmp["E2E-6"]["ttfw_speedup_vs_rest"])
    rest_s = rest_ms / 1000.0
    ws_ttfw_s = ws_ttfw_ms / 1000.0
    ws_total_s = ws_total_ms / 1000.0

    tests_by_code = {t["code"]: t for t in api_rpt["tests"]}
    e1_ms = float(tests_by_code["E2E-1"]["latency_ms"])
    e3_ms = float(tests_by_code["E2E-3"]["latency_ms"])
    e7_ms = float(tests_by_code["E2E-7"]["latency_ms"])
    e8_ms = float(tests_by_code["E2E-8"]["latency_ms"])
    e8_entries = int(tests_by_code["E2E-8"]["details"]["entries_after_t0"])
    n_tests_pass = sum(1 for t in api_rpt["tests"] if t.get("status") == "PASS")
    n_tests_total = len(api_rpt["tests"])

    # Matched S4-Cold-Matched vs S4-Warm (identical model, empty→populated DB)
    s4_n_items = int(s4_m["total_items"])
    s4_repeats = int(s4_m["warm_repeats"])
    s4_cold_s = float(s4_m["cold_total_elapsed_s"])
    s4_cold_calls = int(s4_m["cold_ollama_generate_calls"])
    s4_cold_ms_batch = float(s4_m["cold_ms_per_batch"])
    s4_warm_s = float(s4_m["warm_mean_elapsed_s"])
    s4_warm_sd_s = float(s4_m["warm_sd_elapsed_s"])
    s4_warm_ms = float(s4_m["warm_mean_total_ms"])
    s4_warm_ms_batch = float(s4_m["warm_mean_ms_per_batch"])
    s4_warm_calls = int(s4_m["warm_ollama_generate_calls"])
    s4_identical = int(s4_m["identical_hypotheses_count"])
    s4_chrf_range = float(s4_m["warm_run_mean_chrf_range"])
    s4_speedup_exact = (s4_cold_s / s4_warm_s) if s4_warm_s > 0 else 0.0

    sub_runs = {r["code"]: r for r in sub_rpt["runs"]}
    sub_cold = sub_runs["SUB-1"]
    sub_warm = sub_runs["SUB-2"]
    sub_cold_s = float(sub_cold["elapsed_s"])
    sub_warm_s = float(sub_warm["elapsed_s"])
    sub_warm_ms = sub_warm_s * 1000.0
    sub_dur_s = float(sub_cold["video_duration_s"])
    sub_cues = int(sub_cold["cue_count"])
    sub_warm_ms_cue = (sub_warm_ms / sub_cues) if sub_cues > 0 else 0.0
    sub_rtf = float(sub_cold["rtf"])
    sub_ttpr = float(sub_cold.get("ttpr", 1.0))
    sub_ts_pct = float(sub_cold.get("timestamp_integrity_pct", 100.0))
    sub_warm_denom = round(sub_warm_s, 2) or sub_warm_s
    sub_speedup = (round(sub_cold_s, 2) / sub_warm_denom) if sub_warm_denom > 0 else 0.0

    W, H = 1600, 606
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        '<rect x="18" y="14" width="774" height="578" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="808" y="14" width="774" height="578" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): E2E-5 REST vs E2E-6 WebSocket TTFW ----------------
    out.append(
        f'<text x="40" y="44" font-family="{FONT_FAMILY}" font-size="16.2" font-weight="700" fill="#1E3A5F">(a) Streaming Delivery: E2E-5 (REST) vs. E2E-6 (WebSocket)</text>'
    )
    out.append(
        f'<text x="40" y="66" font-family="{FONT_FAMILY}" font-size="12.2" fill="#475569">20 cold segments: primary WebSocket gain is TTFW 9.95× via progressive micro-batches</text>'
    )

    px0, px1 = 248, 766
    py0, py1 = 92, 344
    out.append(f'<rect x="{px0}" y="{py0}" width="{px1-px0}" height="{py1-py0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    x_max_a = 44.0

    def sx_rest(sec: float) -> float:
        return px0 + (sec / x_max_a) * (px1 - px0)

    for xt in (0, 5, 10, 15, 20, 25, 30, 35, 40):
        xp = sx_rest(float(xt))
        out.append(f'<line x1="{xp:.1f}" y1="{py0}" x2="{xp:.1f}" y2="{py1}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{xp:.1f}" y="{py1+20}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">{xt} s</text>')

    out.append(f'<text x="{(px0+px1)/2:.1f}" y="{py1+44}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.8" font-weight="600" fill="#1E293B">Delivery Latency to Client (s) — lower is more responsive</text>')

    bars_a = [
        ("E2E-5: REST, BS = 20", "(Single batch; wait for all 20)", rest_s, f"{fmt_en(rest_s, 2)} s (1.00×)", "#64748B", "#475569"),
        ("E2E-6: WS, micro_batch = 5", "(4 waves; total completion)*", ws_total_s, f"{fmt_en(ws_total_s, 2)} s (smaller tail*)", "#3B82F6", "#1D4ED8"),
        ("E2E-6: WS Wave #1 (TTFW)", "(First wave rendered to user)", ws_ttfw_s, f"{fmt_en(ws_ttfw_s, 2)} s ({fmt_en(ws_ttfw_ratio, 2)}× TTFW)", "#10B981", "#047857"),
    ]
    row_h = (py1 - py0) / len(bars_a)
    for i, (lbl1, lbl2, sec, val_lbl, fill_c, stroke_c) in enumerate(bars_a):
        cy = py0 + row_h * (i + 0.5)
        bh = 44.0
        bw = sx_rest(sec) - px0
        out.append(f'<rect x="{px0}" y="{cy-bh/2:.1f}" width="{bw:.1f}" height="{bh}" rx="5" fill="{fill_c}" fill-opacity="0.9" stroke="{stroke_c}" stroke-width="1.6"/>')
        out.append(f'<text x="{px0-10}" y="{cy-3:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" font-weight="700" fill="#0F172A">{esc(lbl1)}</text>')
        out.append(f'<text x="{px0-10}" y="{cy+13:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="10.8" fill="#64748B">{esc(lbl2)}</text>')
        out.append(f'<text x="{px0+bw+10:.1f}" y="{cy+5:.1f}" text-anchor="start" font-family="{FONT_FAMILY}" font-size="12" font-weight="700" fill="{stroke_c}">{esc(val_lbl)}</text>')

    out.append(
        f'<text x="40" y="414" font-family="{FONT_FAMILY}" font-size="10.9" font-style="italic" fill="#475569">*Shorter E2E-6 total reflects 4 × micro_batch = 5 avoiding the BS = 20 tail, not a pure WebSocket GPU speedup.</text>'
    )

    cards = [
        ("HTTP Auth & Origin Guard", f"Unauth / foreign Origin: {fmt_en(e3_ms, 1)}–{fmt_en(e1_ms, 1)} ms", "HTTP 401 & 403 verified (PASS)"),
        ("Safe Model Rollback", f"Missing model: HTTP 404 ({fmt_en(e7_ms, 1)} ms)", "Active GPU model preserved (PASS)"),
        ("SHA-256 Profile Invalidation", f"Warm hit {fmt_en(e8_ms, 1)} ms ({e8_entries} entries)", "T = 0.0→0.1 triggers cache miss"),
    ]
    cw = 236
    for idx_c, (c_title, c_val, c_sub) in enumerate(cards):
        cx0 = 36 + idx_c * (cw + 16)
        cy0 = 434
        out.append(f'<rect x="{cx0}" y="{cy0}" width="{cw}" height="100" rx="8" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.2"/>')
        out.append(f'<rect x="{cx0}" y="{cy0}" width="{cw}" height="29" rx="8" fill="#1E3A5F"/>')
        out.append(f'<rect x="{cx0}" y="{cy0+19}" width="{cw}" height="10" fill="#1E3A5F"/>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+19.5}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#FFFFFF">{esc(c_title)}</text>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+54}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#0F172A">{esc(c_val)}</text>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+78}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.8" fill="#059669">{esc(c_sub)}</text>')

    out.append(
        f'<text x="40" y="570" font-family="{FONT_FAMILY}" font-size="11.2" fill="#475569">Source: Live black-box E2E tests ({n_tests_pass}/{n_tests_total} PASS, MarsTranslator on 127.0.0.1:8000, T = 0.0).</text>'
    )

    # ---------------- PANEL (b): Matched Cold vs Warm Cache (S4 + Subtitles) ----------------
    out.append(
        f'<text x="830" y="44" font-family="{FONT_FAMILY}" font-size="16.2" font-weight="700" fill="#1E3A5F">(b) Matched SQLite WAL V2 Cache: Cold vs. Warm (Log Scale)</text>'
    )
    out.extend(
        [
            '<rect x="838" y="59" width="14" height="12" rx="2" fill="#3B82F6"/>',
            f'<text x="858" y="70.5" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Cold Cache (Ollama GPU Inference)</text>',
            '<rect x="1086" y="59" width="14" height="12" rx="2" fill="#10B981"/>',
            f'<text x="1106" y="70.5" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Warm Cache (SQLite WAL V2, 0 GPU Calls)</text>',
        ]
    )

    qx0, qx1 = 912, 1558
    qy0, qy1 = 92, 464
    out.append(f'<rect x="{qx0}" y="{qy0}" width="{qx1-qx0}" height="{qy1-qy0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_min_log, y_max_log = 0.004, 1000.0

    def sy_log(sec: float) -> float:
        lo, hi = math.log10(y_min_log), math.log10(y_max_log)
        return qy1 - (math.log10(max(sec, y_min_log)) - lo) / (hi - lo) * (qy1 - qy0)

    for yt, lbl in ((0.01, "0.01"), (0.1, "0.1"), (1.0, "1"), (10.0, "10"), (100.0, "100"), (1000.0, "1,000")):
        yp = sy_log(yt)
        out.append(f'<line x1="{qx0}" y1="{yp:.1f}" x2="{qx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{qx0-10}" y="{yp+4.5:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.2" fill="#334155">{lbl}</text>')

    y_vid = sy_log(sub_dur_s)
    out.append(f'<line x1="{qx0}" y1="{y_vid:.1f}" x2="{qx1}" y2="{y_vid:.1f}" stroke="#D97706" stroke-width="1.8" stroke-dasharray="6,4"/>')
    out.append(f'<rect x="1282" y="{y_vid-23:.1f}" width="266" height="19" rx="4" fill="#FFFBEB"/>')
    out.append(f'<text x="1415" y="{y_vid-9:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="700" fill="#B45309">WebVTT Video Duration = {fmt_en(sub_dur_s, 0)} s (RTF = 1.0)</text>')

    out.append(f'<text x="846" y="{(qy0+qy1)/2:.1f}" text-anchor="middle" transform="rotate(-90 846 {(qy0+qy1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Execution Time, Log Scale (s)</text>')
    out.append(f'<text x="{(qx0+qx1)/2:.1f}" y="{qy1+62}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.8" font-weight="600" fill="#1E293B">Matched End-to-End Workload (L3 Cache, BS = 10, T = 0.0)</text>')

    groups = [
        (
            "S4-Cold-Matched vs. S4-Warm",
            f"N = {s4_n_items} (50 batches; {s4_cold_calls} vs. {s4_warm_calls} GPU calls)",
            s4_cold_s,
            f"{fmt_en(s4_cold_s, 2)} s",
            s4_warm_s,
            f"{fmt_en(s4_warm_ms, 1)} ms",
            f"{fmt_en(s4_warm_ms_batch, 2)} ms/batch (~{fmt_en(s4_warm_ms, 0)} ms total)",
            f"{s4_warm_calls} GPU calls · Δ = {fmt_en(s4_chrf_range, 2)} (n = {s4_repeats})",
        ),
        (
            "WebVTT Subtitles (Block B)",
            f"{sub_cues} cues (cold RTF {fmt_en(sub_rtf, 4)}, TS {fmt_en(sub_ts_pct, 0)}%)",
            sub_cold_s,
            f"{fmt_en(sub_cold_s, 2)} s",
            sub_warm_s,
            f"{fmt_en(sub_warm_ms, 0)} ms",
            f"{fmt_en(sub_warm_ms_cue, 2)} ms/cue (~{fmt_en(sub_warm_ms, 0)} ms total)",
            f"0 GPU calls · {fmt_en(sub_ts_pct, 0)}% TS intact",
        ),
    ]
    g_w = (qx1 - qx0) / len(groups)
    bw = 88.0
    gap = 32.0
    for gi, (g_title, g_sub, v_cold, l_cold, v_warm, l_warm, badge_l1, badge_l2) in enumerate(groups):
        gcx = qx0 + g_w * (gi + 0.5)
        x_cold = gcx - gap / 2 - bw
        x_warm = gcx + gap / 2

        yc = sy_log(v_cold)
        yw = sy_log(v_warm)
        out.append(f'<rect x="{x_cold:.1f}" y="{yc:.1f}" width="{bw}" height="{qy1-yc:.1f}" rx="4" fill="#3B82F6" fill-opacity="0.88" stroke="#1D4ED8" stroke-width="1.6"/>')
        out.append(f'<rect x="{x_warm:.1f}" y="{yw:.1f}" width="{bw}" height="{qy1-yw:.1f}" rx="4" fill="#10B981" fill-opacity="0.9" stroke="#047857" stroke-width="1.6"/>')

        out.append(f'<text x="{x_cold+bw/2:.1f}" y="{yc-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.6" font-weight="700" fill="#1E3A8A">{esc(l_cold)}</text>')
        out.append(f'<text x="{x_cold+bw/2:.1f}" y="{yc+19:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="600" fill="#FFFFFF">Cold</text>')
        if gi == 0:
            out.append(f'<text x="{x_cold+bw/2:.1f}" y="{yc+35:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="9.8" fill="#DBEAFE">{fmt_en(s4_cold_ms_batch, 0)} ms/b</text>')

        out.append(f'<text x="{x_warm+bw/2:.1f}" y="{yw-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.2" font-weight="700" fill="#065F46">{esc(l_warm)}</text>')
        out.append(f'<text x="{x_warm+bw/2:.1f}" y="{qy1-9:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="600" fill="#FFFFFF">Warm</text>')

        pill_w, pill_h = 204, 42
        px_b = x_warm + bw / 2 - pill_w / 2
        if px_b + pill_w > qx1 - 8:
            px_b = qx1 - pill_w - 8
        py_b = sy_log(6.2) if gi == 0 else sy_log(2.4)
        out.append(f'<rect x="{px_b:.1f}" y="{py_b:.1f}" width="{pill_w}" height="{pill_h}" rx="7" fill="#ECFDF5" stroke="#059669" stroke-width="1.4"/>')
        out.append(f'<text x="{px_b+pill_w/2:.1f}" y="{py_b+16.5:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.8" font-weight="700" fill="#065F46">{esc(badge_l1)}</text>')
        out.append(f'<text x="{px_b+pill_w/2:.1f}" y="{py_b+32.5:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.2" font-weight="600" fill="#047857">{esc(badge_l2)}</text>')
        out.append(f'<line x1="{x_warm+bw/2:.1f}" y1="{py_b+pill_h:.1f}" x2="{x_warm+bw/2:.1f}" y2="{yw-24:.1f}" stroke="#059669" stroke-width="1.4" stroke-dasharray="3,2"/>')

        out.append(f'<text x="{gcx:.1f}" y="{qy1+21}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.6" font-weight="700" fill="#0F172A">{esc(g_title)}</text>')
        out.append(f'<text x="{gcx:.1f}" y="{qy1+37}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.9" fill="#475569">{esc(g_sub)}</text>')

    out.append(
        f'<text x="830" y="553" font-family="{FONT_FAMILY}" font-size="10.8" fill="#475569">Source: Controlled RTX 4060 matched run ({s4_identical}/{s4_n_items} identical; eval-395 retried once &amp; cached) &amp; WebVTT E2E.</text>'
    )
    out.append(
        f'<text x="830" y="570" font-family="{FONT_FAMILY}" font-size="10.8" fill="#475569">Warm DB stats: {fmt_en(s4_warm_s, 3)} ± {fmt_en(s4_warm_sd_s, 4)} s (n = {s4_repeats}); 0 Ollama calls; WebVTT TTPR = {fmt_en(sub_ttpr, 4)}.</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {
        "rest_s": rest_s,
        "ws_total_s": ws_total_s,
        "ws_ttfw_s": ws_ttfw_s,
        "s4_cold_s": s4_cold_s,
        "s4_warm_s": s4_warm_s,
        "s4_speedup": s4_speedup_exact,
        "sub_cold_s": sub_cold_s,
        "sub_warm_s": sub_warm_s,
        "sub_rtf": sub_rtf,
        "sub_speedup": sub_speedup,
    }


def build_figure6_svg(lang: str = "id") -> tuple[str, dict[str, Any]]:
    """Build Figure 6 (WebSocket Streaming E2E + Cache WAL V2 + WebVTT) SVG string."""
    if lang == "en":
        return _build_figure6_en_svg()
    api_rpt = load_json("live_api_e2e.json")
    sub_rpt = load_json("live_subtitle_e2e.json")
    s4_cold_rpt = load_json("s1_mask_t0.json")
    s4_warm_rpt = load_json("s4_warm_bs10.json")

    rest_ms = float(api_rpt["rest_total_ms"])
    ws_ttfw_ms = float(api_rpt["ws_ttfw_ms"])
    ws_total_ms = float(api_rpt["ws_total_ms"])
    rest_s = rest_ms / 1000.0
    ws_ttfw_s = ws_ttfw_ms / 1000.0
    ws_total_s = ws_total_ms / 1000.0

    tests_by_code = {t["code"]: t for t in api_rpt["tests"]}
    e1_ms = float(tests_by_code["E2E-1"]["latency_ms"])
    e3_ms = float(tests_by_code["E2E-3"]["latency_ms"])
    e7_ms = float(tests_by_code["E2E-7"]["latency_ms"])
    e8_ms = float(tests_by_code["E2E-8"]["latency_ms"])

    s4_n_items = int(s4_warm_rpt.get("total_items", 300))
    s4_cold_m, _ = rep_stat(s4_cold_rpt, "total_elapsed_s")
    s4_warm_m, s4_warm_sd = rep_stat(s4_warm_rpt, "total_elapsed_s")
    s4_warm_segs, _ = rep_stat(s4_warm_rpt, "segments_per_sec")
    s4_warm_denom = round(s4_warm_m, 2) or s4_warm_m
    s4_speedup = (round(s4_cold_m, 2) / s4_warm_denom) if s4_warm_denom > 0 else 0.0

    sub_runs = {r["code"]: r for r in sub_rpt["runs"]}
    sub_cold = sub_runs["SUB-1"]
    sub_warm = sub_runs["SUB-2"]
    sub_cold_s = float(sub_cold["elapsed_s"])
    sub_warm_s = float(sub_warm["elapsed_s"])
    sub_dur_s = float(sub_cold["video_duration_s"])
    sub_cues = int(sub_cold["cue_count"])
    sub_rtf = float(sub_cold["rtf"])
    sub_ttpr = float(sub_cold.get("ttpr", 1.0))
    sub_warm_denom = round(sub_warm_s, 2) or sub_warm_s
    sub_speedup = (round(sub_cold_s, 2) / sub_warm_denom) if sub_warm_denom > 0 else 0.0

    W, H = 1600, 640
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        f'<text x="800" y="34" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="21" font-weight="700" fill="#0F172A">Responsivitas Streaming WebSocket (E2E) dan Efisiensi Cache SQLite WAL V2</text>',
        f'<text x="800" y="57" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13.5" fill="#475569">Pengukuran langsung terhadap peladen FastAPI lokal (127.0.0.1:8000) dan Ollama RTX 4060 pada greedy decoding (T = 0,0)</text>',
        '<rect x="24" y="76" width="762" height="544" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="814" y="76" width="762" height="544" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): REST vs WebSocket TTFW ----------------
    out.append(
        f'<text x="46" y="106" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(a) Uji Langsung REST vs WebSocket Streaming (20 Segmen Cold)</text>'
    )
    out.append(
        f'<text x="46" y="127" font-family="{FONT_FAMILY}" font-size="12.5" fill="#475569">Perbandingan waktu tunggu hingga pengguna melihat hasil pertama di layar (micro_batch_size = 5)</text>'
    )

    px0, px1 = 232, 748
    py0, py1 = 152, 412
    out.append(f'<rect x="{px0}" y="{py0}" width="{px1-px0}" height="{py1-py0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    x_max_a = 40.0

    def sx_rest(sec: float) -> float:
        return px0 + (sec / x_max_a) * (px1 - px0)

    for xt in (0, 5, 10, 15, 20, 25, 30, 35, 40):
        xp = sx_rest(float(xt))
        out.append(f'<line x1="{xp:.1f}" y1="{py0}" x2="{xp:.1f}" y2="{py1}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{xp:.1f}" y="{py1+19}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{xt} s</text>')

    out.append(f'<text x="{(px0+px1)/2:.1f}" y="{py1+42}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Latensi Pengiriman ke Klien (detik) — lebih pendek lebih responsif</text>')

    ws_total_ratio = (rest_s / ws_total_s) if ws_total_s > 0 else 0.0
    ws_ttfw_ratio = (rest_s / ws_ttfw_s) if ws_ttfw_s > 0 else 0.0
    bars_a = [
        ("REST /translate/batch", "(Tunggu seluruh 20 segmen)", rest_s, f"{fmt_id(rest_s, 2)} s (1,00×)", "#64748B", "#475569"),
        ("WS /ws/translate (Total)", "(Seluruh 20 segmen selesai)", ws_total_s, f"{fmt_id(ws_total_s, 2)} s ({fmt_id(ws_total_ratio, 2)}×)", "#3B82F6", "#1D4ED8"),
        ("WS Gelombang #1 (TTFW)", "(Tampil pertama di layar)", ws_ttfw_s, f"{fmt_id(ws_ttfw_s, 2)} s ({fmt_id(ws_ttfw_ratio, 2)}× lebih cepat)", "#10B981", "#047857"),
    ]
    row_h = (py1 - py0) / len(bars_a)
    for i, (lbl1, lbl2, sec, val_lbl, fill_c, stroke_c) in enumerate(bars_a):
        cy = py0 + row_h * (i + 0.5)
        bh = 44.0
        bw = sx_rest(sec) - px0
        out.append(f'<rect x="{px0}" y="{cy-bh/2:.1f}" width="{bw:.1f}" height="{bh}" rx="5" fill="{fill_c}" fill-opacity="0.9" stroke="{stroke_c}" stroke-width="1.6"/>')
        out.append(f'<text x="{px0-10}" y="{cy-3:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="#0F172A">{esc(lbl1)}</text>')
        out.append(f'<text x="{px0-10}" y="{cy+13:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">{esc(lbl2)}</text>')
        out.append(f'<text x="{px0+bw+10:.1f}" y="{cy+5:.1f}" text-anchor="start" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="{stroke_c}">{esc(val_lbl)}</text>')

    cards = [
        ("Keamanan HTTP & Origin", f"Tolak tanpa token / Origin luar: {fmt_id(e3_ms, 1)}–{fmt_id(e1_ms, 1)} ms", "HTTP 401 & 403 terverifikasi (PASS)"),
        ("Rollback Model Aman", f"Tolak model tak ada: HTTP 404 ({fmt_id(e7_ms, 1)} ms)", "Model aktif GPU tetap aman (PASS)"),
        ("Invalidasi Profil SHA-256", f"Warm hit {fmt_id(e8_ms, 1)} ms (5 entri)", "Ubah T=0,0→0,1 otomatis cache-miss"),
    ]
    cw = 230
    for idx_c, (c_title, c_val, c_sub) in enumerate(cards):
        cx0 = 42 + idx_c * (cw + 16)
        cy0 = 478
        out.append(f'<rect x="{cx0}" y="{cy0}" width="{cw}" height="96" rx="8" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.2"/>')
        out.append(f'<rect x="{cx0}" y="{cy0}" width="{cw}" height="28" rx="8" fill="#1E3A5F"/>')
        out.append(f'<rect x="{cx0}" y="{cy0+18}" width="{cw}" height="10" fill="#1E3A5F"/>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+19}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#FFFFFF">{esc(c_title)}</text>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+52}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#0F172A">{esc(c_val)}</text>')
        out.append(f'<text x="{cx0+cw/2}" y="{cy0+74}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.8" fill="#059669">{esc(c_sub)}</text>')

    out.append(
        f'<text x="46" y="604" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">Sumber: live_api_e2e.json (8/8 skenario black-box PASS langsung pada FastAPI 127.0.0.1:8000).</text>'
    )

    # ---------------- PANEL (b): Cache Log Scale (S4 + Subtitel) ----------------
    out.append(
        f'<text x="836" y="106" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(b) Efisiensi Cache SQLite WAL V2: S4 (N = {s4_n_items}) &amp; Subtitel WebVTT</text>'
    )
    out.extend(
        [
            '<rect x="844" y="120" width="14" height="12" rx="2" fill="#3B82F6"/>',
            f'<text x="864" y="131" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Cold Cache (Inferensi GPU Ollama)</text>',
            '<rect x="1088" y="120" width="14" height="12" rx="2" fill="#10B981"/>',
            f'<text x="1108" y="131" font-family="{FONT_FAMILY}" font-size="12" fill="#334155">Warm Cache (SQLite WAL V2, 100% Hit)</text>',
        ]
    )

    qx0, qx1 = 918, 1545
    qy0, qy1 = 152, 520
    out.append(f'<rect x="{qx0}" y="{qy0}" width="{qx1-qx0}" height="{qy1-qy0}" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.2"/>')

    y_min_log, y_max_log = 0.004, 1000.0

    def sy_log(sec: float) -> float:
        lo, hi = math.log10(y_min_log), math.log10(y_max_log)
        return qy1 - (math.log10(max(sec, y_min_log)) - lo) / (hi - lo) * (qy1 - qy0)

    for yt, lbl in ((0.01, "0,01"), (0.1, "0,1"), (1.0, "1"), (10.0, "10"), (100.0, "100"), (1000.0, "1.000")):
        yp = sy_log(yt)
        out.append(f'<line x1="{qx0}" y1="{yp:.1f}" x2="{qx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{qx0-10}" y="{yp+4:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{lbl}</text>')

    y_vid = sy_log(sub_dur_s)
    out.append(f'<line x1="{qx0}" y1="{y_vid:.1f}" x2="{qx1}" y2="{y_vid:.1f}" stroke="#D97706" stroke-width="1.8" stroke-dasharray="6,4"/>')
    out.append(f'<rect x="1290" y="{y_vid-22:.1f}" width="246" height="19" rx="4" fill="#FFFBEB"/>')
    out.append(f'<text x="1413" y="{y_vid-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="700" fill="#B45309">Durasi Video WebVTT = {fmt_id(sub_dur_s, 0)} s (RTF = 1,0)</text>')

    out.append(f'<text x="854" y="{(qy0+qy1)/2:.1f}" text-anchor="middle" transform="rotate(-90 854 {(qy0+qy1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Waktu Eksekusi, Skala Logaritmik (s)</text>')
    out.append(f'<text x="{(qx0+qx1)/2:.1f}" y="{qy1+48}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Beban Uji End-to-End (BS = 10, greedy decoding)</text>')

    groups = [
        (
            "Korpus Utama (S4)",
            f"N = {s4_n_items} segmen ({fmt_id(s4_warm_segs, 0)} seg/s warm)",
            s4_cold_m,
            f"{fmt_id(s4_cold_m, 2)} s",
            s4_warm_m,
            f"{fmt_id(s4_warm_m, 2)} s",
            f"Percepatan {fmt_id(s4_speedup, 0)}×",
        ),
        (
            "Subtitel WebVTT (Blok B)",
            f"{sub_cues} cue (RTF cold {fmt_id(sub_rtf, 4)}, TS 100%)",
            sub_cold_s,
            f"{fmt_id(sub_cold_s, 2)} s",
            sub_warm_s,
            f"{fmt_id(sub_warm_s, 2)} s",
            f"Percepatan {fmt_id(sub_speedup, 0)}×",
        ),
    ]
    g_w = (qx1 - qx0) / len(groups)
    bw = 86.0
    gap = 28.0
    for gi, (g_title, g_sub, v_cold, l_cold, v_warm, l_warm, sp_lbl) in enumerate(groups):
        gcx = qx0 + g_w * (gi + 0.5)
        x_cold = gcx - gap / 2 - bw
        x_warm = gcx + gap / 2

        yc = sy_log(v_cold)
        yw = sy_log(v_warm)
        out.append(f'<rect x="{x_cold:.1f}" y="{yc:.1f}" width="{bw}" height="{qy1-yc:.1f}" rx="4" fill="#3B82F6" fill-opacity="0.88" stroke="#1D4ED8" stroke-width="1.6"/>')
        out.append(f'<rect x="{x_warm:.1f}" y="{yw:.1f}" width="{bw}" height="{qy1-yw:.1f}" rx="4" fill="#10B981" fill-opacity="0.9" stroke="#047857" stroke-width="1.6"/>')

        out.append(f'<text x="{x_cold+bw/2:.1f}" y="{yc-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#1E3A8A">{esc(l_cold)}</text>')
        out.append(f'<text x="{x_cold+bw/2:.1f}" y="{yc+18:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="600" fill="#FFFFFF">Cold</text>')

        out.append(f'<text x="{x_warm+bw/2:.1f}" y="{yw-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#065F46">{esc(l_warm)}</text>')
        out.append(f'<text x="{x_warm+bw/2:.1f}" y="{qy1-8:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="600" fill="#FFFFFF">Warm</text>')

        pill_w, pill_h = 148, 28
        px_b = x_warm + bw / 2 - pill_w / 2
        if gi == 0:
            py_b = sy_log(4.5)
        else:
            py_b = sy_log(1.8)
        out.append(f'<rect x="{px_b:.1f}" y="{py_b:.1f}" width="{pill_w}" height="{pill_h}" rx="14" fill="#ECFDF5" stroke="#059669" stroke-width="1.5"/>')
        out.append(f'<text x="{px_b+pill_w/2:.1f}" y="{py_b+18:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12" font-weight="700" fill="#047857">{esc(sp_lbl)}</text>')
        out.append(f'<line x1="{x_warm+bw/2:.1f}" y1="{py_b+pill_h:.1f}" x2="{x_warm+bw/2:.1f}" y2="{yw-24:.1f}" stroke="#059669" stroke-width="1.4" stroke-dasharray="3,2"/>')

        out.append(f'<text x="{gcx:.1f}" y="{qy1+20}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="700" fill="#0F172A">{esc(g_title)}</text>')
        out.append(f'<text x="{gcx:.1f}" y="{qy1+35}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" fill="#475569">{esc(g_sub)}</text>')

    out.append(
        f'<text x="836" y="604" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">Sumber: s1_mask_t0.json, s4_warm_bs10.json (n = {int(s4_warm_rpt.get("repeats", 3))}; SD warm ±{fmt_id(s4_warm_sd, 2)} s), dan live_subtitle_e2e.json (TTPR = {fmt_id(sub_ttpr, 4)}).</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {
        "rest_s": rest_s,
        "ws_total_s": ws_total_s,
        "ws_ttfw_s": ws_ttfw_s,
        "s4_cold_s": s4_cold_m,
        "s4_warm_s": s4_warm_m,
        "s4_speedup": s4_speedup,
        "sub_cold_s": sub_cold_s,
        "sub_warm_s": sub_warm_s,
        "sub_rtf": sub_rtf,
        "sub_speedup": sub_speedup,
    }
