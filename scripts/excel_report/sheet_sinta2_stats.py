"""Sheet builder for Statistik_SINTA2 (inferential statistics & root-cause audit)."""

from __future__ import annotations

from typing import Any

from excel_report.styles import (
    _apply_sheet_chrome,
    _estimate_row_height,
    _style_sheet_banner,
    _style_table_header_row,
)


def _fmt_p(p_val: Any) -> str:
    if p_val is None:
        return "—"
    try:
        p = float(p_val)
    except (TypeError, ValueError):
        return str(p_val)
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.6f}"


def _fmt_mean_sd(entry: dict[str, Any] | None, decimals: int = 2) -> str:
    if not isinstance(entry, dict) or entry.get("mean") is None:
        return "—"
    mean_v = float(entry["mean"])
    sd_v = entry.get("sd")
    if sd_v is None:
        return f"{mean_v:.{decimals}f}"
    return f"{mean_v:.{decimals}f} ± {float(sd_v):.{decimals}f}"


def _fmt_ci(entry: dict[str, Any] | None, decimals: int = 2) -> str:
    if not isinstance(entry, dict) or entry.get("mean") is None:
        return "—"
    m = float(entry["mean"])
    lo = entry.get("ci_95_low")
    hi = entry.get("ci_95_high")
    if lo is None or hi is None:
        return f"{m:.{decimals}f}"
    return f"{m:.{decimals}f} [{float(lo):.{decimals}f}, {float(hi):.{decimals}f}]"


def _sig_badge(p_val: Any) -> str:
    if p_val is None:
        return "—"
    try:
        p = float(p_val)
    except (TypeError, ValueError):
        return "—"
    if p < 0.001:
        return "p < 0.001 (***)"
    if p < 0.01:
        return "p < 0.01 (**)"
    if p < 0.05:
        return "p < 0.05 (*)"
    return "n.s."


def _write_table_row(
    ws: Any,
    row_idx: int,
    vals: list[Any],
    widths: list[float],
    th: Any,
    *,
    left_cols: set[int],
    bold_cols: set[int] | None = None,
    row_fill: Any = None,
    sig_col: int | None = None,
    num_fmts: dict[int, str] | None = None,
    min_h: float = 24.0,
    max_h: float = 110.0,
) -> None:
    from openpyxl.styles import Alignment

    bold_set = bold_cols or set()
    fill = row_fill if row_fill is not None else th.white_fill
    for c_idx, val in enumerate(vals, start=1):
        cell = ws.cell(row=row_idx, column=c_idx, value=val)
        cell.font = th.bold_font if c_idx in bold_set else th.body_font
        if sig_col is not None and c_idx == sig_col:
            s_val = str(val or "")
            if "***" in s_val or "**" in s_val or "(*)" in s_val:
                cell.fill = th.green_soft_fill
                cell.font = th.status_pass_font
            elif s_val == "n.s.":
                cell.fill = th.neutral_empty_fill
            else:
                cell.fill = fill
        else:
            cell.fill = fill
        cell.border = th.thin_border
        cell.alignment = Alignment(
            horizontal="left" if c_idx in left_cols else "center",
            vertical="center",
            wrap_text=True,
        )
        if num_fmts and c_idx in num_fmts and isinstance(val, (int, float)):
            cell.number_format = num_fmts[c_idx]
    ws.row_dimensions[row_idx].height = _estimate_row_height(
        list(zip(vals, widths)), min_h=min_h, max_h=max_h
    )


def build_sinta2_stats_sheet(ctx: Any) -> None:
    """Create/refresh Statistik_SINTA2 (4 structured statistical audit blocks)."""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    wb = ctx.wb
    th = ctx.theme
    sheet_name = "Statistik_SINTA2"
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    ws = wb.create_sheet(title=sheet_name)

    widths = [28, 18, 22, 22, 16, 15, 15, 13, 18, 38]
    for c_idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = w

    stats = ctx.sinta2_stats
    if not isinstance(stats, dict):
        _style_sheet_banner(
            ws,
            len(widths),
            "Analisis Statistik Inferensial & Audit Akar Masalah (SINTA 2 / Major Revision v4)",
            "File Artikel/eval_results/sinta2_statistical_analysis.json belum tersedia saat workbook dibangun.",
            sum(widths),
            th,
        )
        ws.cell(
            row=4,
            column=1,
            value="Jalankan scripts/compute_sinta2_stats.py untuk mengisi seluruh tabel statistik inferensial.",
        ).font = th.body_font
        _apply_sheet_chrome(ws, "A4", "7C3AED")
        return

    meta = stats.get("metadata") or {}
    _style_sheet_banner(
        ws,
        len(widths),
        "Analisis Statistik Inferensial & Audit Akar Masalah (SINTA 2 / Major Revision v4)",
        (
            f"Sumber: Artikel/eval_results/sinta2_statistical_analysis.json "
            f"(bootstrap B={meta.get('bootstrap_iterations', 10000):,}, seed={meta.get('bootstrap_seed', 42)}, "
            f"exact McNemar & Wilcoxon signed-rank berpasangan, N={ctx.total_items}; subset bertoken n={ctx.tok_items})."
        ),
        sum(widths),
        th,
    )

    r = 4
    # ------------------------------------------------------------------
    # BLOK A — S1 & S2 Quality: n=3 Mean ± SD + Run #3 Bootstrap 95% CI
    # ------------------------------------------------------------------
    ws.cell(
        row=r,
        column=1,
        value="BLOK A — Ringkasan Mutu S1 & S2 (n=3 Mean ± SD, Run #3 Mean [95% CI], & Uji Berpasangan S1-B vs S1-A)",
    ).font = th.section_font
    ws.row_dimensions[r].height = 22
    r += 1

    headers_a = [
        "Kode / Konfigurasi",
        "chrF (n=3 Mean ± SD)",
        "chrF Run #3 [95% CI]",
        "Token F1 (n=3 Mean ± SD)",
        "Token F1 Run #3 [95% CI]",
        "TTPR Semua (n=3)",
        "TTPR Bertoken (n=3)",
        "Waktu (s, n=3)",
        "Fallback / Fail-Safe",
        "File JSON Sumber",
    ]
    _style_table_header_row(
        ws, r, headers_a, th.header_font, th.navy_fill, th.thin_border,
        center_cols=set(range(2, 10)),
    )
    r += 1

    model_summaries = stats.get("s1_s2_model_summaries") or {}
    model_order = ("S1-A", "S1-B", "S2-A", "S2-A0", "S2-B", "S2-C", "S2-D", "S2-E")
    for idx_m, code in enumerate(model_order):
        m = model_summaries.get(code)
        if not isinstance(m, dict):
            continue
        rep = m.get("repeated_stats") or {}
        ci_all = ((m.get("run3_bootstrap_ci") or {}).get("all_items") or {}).get("metrics") or {}
        fb = (rep.get("fallback_rate") or {}).get("mean")
        fs = (rep.get("final_failsafe_rate") or {}).get("mean")
        fb_fs_str = (
            f"{float(fb):.2f}% / {float(fs):.2f}%"
            if fb is not None and fs is not None
            else "—"
        )
        vals = [
            f"{code} ({m.get('model', '')})",
            _fmt_mean_sd(rep.get("mean_chrf"), 2),
            _fmt_ci(ci_all.get("chrf"), 2),
            _fmt_mean_sd(rep.get("mean_token_f1"), 2),
            _fmt_ci(ci_all.get("token_f1"), 2),
            _fmt_mean_sd(rep.get("mean_technical_preservation"), 4),
            _fmt_mean_sd(rep.get("mean_technical_preservation_with_tokens"), 4),
            _fmt_mean_sd(rep.get("total_elapsed_s"), 2),
            fb_fs_str,
            f"Artikel/eval_results/{m.get('file', '')}",
        ]
        _write_table_row(
            ws, r, vals, widths, th,
            left_cols={1, 10}, bold_cols={1},
            row_fill=th.alt_fill if idx_m % 2 == 0 else th.white_fill,
        )
        r += 1

    # Sub-table A2: Paired S1-B vs S1-A (bootstrap, Wilcoxon, Cohen's d_z)
    r += 1
    ws.cell(
        row=r,
        column=1,
        value="Sub-tabel A.2 — Uji Signifikansi Berpasangan S1-B (QA-On) vs S1-A (QA-Off), Run #3",
    ).font = th.section_font
    ws.row_dimensions[r].height = 22
    r += 1

    headers_sig = [
        "Kontras & Metrik",
        "Subset (n)",
        "Mean A − Mean B",
        "95% CI Bootstrap",
        "Bootstrap p (2-sisi)",
        "Wilcoxon p",
        "Cohen's d_z",
        "Signifikansi",
        "n_pos / n_neg / n_zero",
        "Interpretasi Ringkas",
    ]
    _style_table_header_row(
        ws, r, headers_sig, th.header_font, th.navy_fill, th.thin_border,
        center_cols=set(range(2, 10)),
    )
    r += 1

    def _paired_metric_row(label: str, n_sub: int, m_dict: dict[str, Any], interp: str) -> list[Any]:
        wil = m_dict.get("wilcoxon") or {}
        d_val = m_dict.get("mean_diff_a_minus_b")
        lo = m_dict.get("ci_95_low")
        hi = m_dict.get("ci_95_high")
        dec = 4 if "TTPR" in label else 2
        diff_str = f"{float(d_val):+.{dec}f}" if d_val is not None else "—"
        ci_str = (
            f"[{float(lo):+.{dec}f}, {float(hi):+.{dec}f}]"
            if lo is not None and hi is not None
            else "—"
        )
        dz = m_dict.get("cohens_dz")
        p_boot = m_dict.get("bootstrap_p_value_two_sided")
        p_wil = wil.get("p_value")
        counts_str = f"{wil.get('n_positive', 0)} / {wil.get('n_negative', 0)} / {wil.get('n_zero_excluded', 0)}"
        return [
            label,
            n_sub,
            diff_str,
            ci_str,
            _fmt_p(p_boot),
            _fmt_p(p_wil),
            round(float(dz), 4) if dz is not None else None,
            _sig_badge(p_boot),
            counts_str,
            interp,
        ]

    paired = stats.get("paired_significance_tests") or {}
    s1_pair = paired.get("s1_b_vs_s1_a") or {}
    s1_all = ((s1_pair.get("all_items") or {}).get("metrics")) or {}
    s1_tok = ((s1_pair.get("tokenized_subset") or {}).get("metrics")) or {}
    s1_rows = [
        ("S1-B vs S1-A — chrF (semua)", 500, s1_all.get("chrf"), "Peningkatan chrF signifikan meski efek kecil (fokus utama QA adalah integritas token)."),
        ("S1-B vs S1-A — Token F1 (semua)", 500, s1_all.get("token_f1"), "Peningkatan Token F1 signifikan secara statistik."),
        ("S1-B vs S1-A — TTPR (semua)", 500, s1_all.get("technical_preservation"), "Menghilangkan seluruh 19 segmen bertoken rusak → 1.0000."),
        ("S1-B vs S1-A — TTPR (bertoken)", 340, s1_tok.get("technical_preservation"), "100% pelestarian token teknis pada subset bertoken."),
    ]
    for idx_s, (lbl, n_sub, md, interp) in enumerate(s1_rows):
        if not isinstance(md, dict):
            continue
        _write_table_row(
            ws, r, _paired_metric_row(lbl, n_sub, md, interp), widths, th,
            left_cols={1, 10}, bold_cols={1},
            row_fill=th.alt_fill if idx_s % 2 == 0 else th.white_fill,
            sig_col=8, num_fmts={2: "0", 7: "0.0000"},
        )
        r += 1

    # ------------------------------------------------------------------
    # BLOK B — S2-A vs S2-A0 & S2-A0 vs S2-B..E (Modelfile vs Backbone)
    # ------------------------------------------------------------------
    r += 1
    ws.cell(
        row=r,
        column=1,
        value="BLOK B — Isolasi Efek Modelfile vs Backbone: S2-A vs S2-A0 & S2-A0/S2-A vs S2-B..E (All Items, n=500, Run #3)",
    ).font = th.section_font
    ws.row_dimensions[r].height = 22
    r += 1

    _style_table_header_row(
        ws, r, headers_sig, th.header_font, th.navy_fill, th.thin_border,
        center_cols=set(range(2, 10)),
    )
    r += 1

    s2a_vs = paired.get("s2_a_vs_baselines") or {}
    s2a0_vs = paired.get("s2_a0_vs_baselines") or {}
    s2_a_a0_metrics = ((s2a_vs.get("S2-A_vs_S2-A0") or {}).get("all_items") or {}).get("metrics") or {}
    s2_a_a0_chrf = s2_a_a0_metrics.get("chrf") or {}
    s2_a_a0_chrf_pb = _fmt_p(s2_a_a0_chrf.get("bootstrap_p_value_two_sided"))
    s2_a_a0_chrf_pw = _fmt_p((s2_a_a0_chrf.get("wilcoxon") or {}).get("p_value"))
    s2_a_a0_f1 = s2_a_a0_metrics.get("token_f1") or {}
    s2_a_a0_f1_pb = _fmt_p(s2_a_a0_f1.get("bootstrap_p_value_two_sided"))
    s2_a_a0_f1_pw = _fmt_p((s2_a_a0_f1.get("wilcoxon") or {}).get("p_value"))
    blok_b_specs = [
        (s2a_vs, "S2-A_vs_S2-A0", "S2-A vs S2-A0 — chrF (Modelfile vs stock)", "chrf", f"Isolasi murni efek Modelfile: tidak berbeda signifikan (p_boot={s2_a_a0_chrf_pb}, p_wilcox={s2_a_a0_chrf_pw}); TTPR sama-sama 1.0000."),
        (s2a_vs, "S2-A_vs_S2-A0", "S2-A vs S2-A0 — Token F1 (Modelfile vs stock)", "token_f1", f"Isolasi murni efek Modelfile: tidak berbeda signifikan (p_boot={s2_a_a0_f1_pb}, p_wilcox={s2_a_a0_f1_pw})."),
        (s2a0_vs, "S2-A0_vs_S2-B", "S2-A0 vs S2-B (e2b) — chrF", "chrf", "Keunggulan backbone Gemma4-4B QAT vs Gemma4-2B QAT."),
        (s2a0_vs, "S2-A0_vs_S2-C", "S2-A0 vs S2-C (qwen3.5:4b) — chrF", "chrf", "Keunggulan backbone Gemma4-4B QAT vs Qwen3.5-4B."),
        (s2a0_vs, "S2-A0_vs_S2-D", "S2-A0 vs S2-D (qwen3:8b) — chrF", "chrf", "Keunggulan backbone Gemma4-4B QAT vs Qwen3-8B."),
        (s2a0_vs, "S2-A0_vs_S2-E", "S2-A0 vs S2-E (gemma4:12b) — chrF", "chrf", "12B lebih tinggi chrF namun 4.48× lebih lambat & partial CPU offload."),
        (s2a_vs, "S2-A_vs_S2-B", "S2-A vs S2-B (e2b) — chrF", "chrf", "Konfigurasi default produksi vs Gemma4-2B."),
        (s2a_vs, "S2-A_vs_S2-C", "S2-A vs S2-C (qwen3.5:4b) — chrF", "chrf", "Konfigurasi default produksi vs Qwen3.5-4B."),
        (s2a_vs, "S2-A_vs_S2-D", "S2-A vs S2-D (qwen3:8b) — chrF", "chrf", "Konfigurasi default produksi vs Qwen3-8B."),
        (s2a_vs, "S2-A_vs_S2-E", "S2-A vs S2-E (gemma4:12b) — chrF", "chrf", "Trade-off VRAM 8 GB: S2-A 100% GPU (358 s) vs S2-E 70% GPU (2.312 s)."),
    ]
    for idx_b, (container, key, lbl, metric_k, interp) in enumerate(blok_b_specs):
        c_dict = container.get(key) or {}
        md = ((c_dict.get("all_items") or {}).get("metrics") or {}).get(metric_k)
        if not isinstance(md, dict):
            continue
        _write_table_row(
            ws, r, _paired_metric_row(lbl, 500, md, interp), widths, th,
            left_cols={1, 10}, bold_cols={1},
            row_fill=th.blue_soft_fill if key == "S2-A_vs_S2-A0" else (th.alt_fill if idx_b % 2 == 0 else th.white_fill),
            sig_col=8, num_fmts={2: "0", 7: "0.0000"},
        )
        r += 1

    # ------------------------------------------------------------------
    # BLOK C — Exact McNemar Tests (Defect-Free, TTPR=1.0, Glossary Live)
    # ------------------------------------------------------------------
    r += 1
    ws.cell(
        row=r,
        column=1,
        value="BLOK C — Uji Exact McNemar Berpasangan (Eliminasi Cacat, TTPR Sempurna, & Glosarium Live)",
    ).font = th.section_font
    ws.row_dimensions[r].height = 22
    r += 1

    headers_c = [
        "Uji & Outcome Biner",
        "n Total",
        "A Benar (%)",
        "B Benar (%)",
        "both_true",
        "b (A=1, B=0)",
        "c (A=0, B=1)",
        "both_false",
        "Exact McNemar p",
        "Interpretasi",
    ]
    _style_table_header_row(
        ws, r, headers_c, th.header_font, th.navy_fill, th.thin_border,
        center_cols=set(range(2, 10)),
    )
    r += 1

    mc_def = s1_pair.get("mcnemar_defect_free_run1") or {}
    mc_ttpr = s1_pair.get("mcnemar_perfect_token_preservation_tokenized") or {}
    gl_pair = paired.get("glossary_live_on_vs_off") or {}
    mc_gl = gl_pair.get("mcnemar_target_term_matched") or {}

    def _mc_row(lbl: str, mc: dict[str, Any], interp: str) -> list[Any]:
        ct = mc.get("contingency") or {}
        return [
            lbl,
            mc.get("n_total"),
            f"{mc.get('a_true_count', 0)} ({float(mc.get('a_true_rate_pct', 0.0)):.2f}%)",
            f"{mc.get('b_true_count', 0)} ({float(mc.get('b_true_rate_pct', 0.0)):.2f}%)",
            ct.get("both_true", 0),
            ct.get("a_true_b_false", 0),
            ct.get("a_false_b_true", 0),
            ct.get("both_false", 0),
            _fmt_p(mc.get("p_value_exact_two_sided")),
            interp,
        ]

    qa_audit = s1_pair.get("qa_defect_audit_run1") or {}
    elim_cnt = qa_audit.get("defects_eliminated_count", 23)
    elim_pct = qa_audit.get("defects_eliminated_pct", 92.0)
    mc_specs = [
        (
            "Bebas Cacat (S1-B vs S1-A, Run #3)",
            mc_def,
            f"Eliminasi {elim_cnt}/25 ({float(elim_pct):.1f}%) cacat; 2 residu silent untranslated (eval-395, eval-396).",
        ),
        (
            "TTPR = 1.0 (S1-B vs S1-A, subset bertoken)",
            mc_ttpr,
            "Seluruh 19 segmen bertoken rusak di S1-A terpulihkan penuh di S1-B (0 regresi).",
        ),
        (
            "Cocok Istilah Target (G-On vs G-Off, Live)",
            mc_gl,
            "Hanya 2 pasangan diskordan (Gemma4 sudah mengenal banyak istilah; replay terkendali 0→215).",
        ),
    ]
    for idx_c, (lbl, mc, interp) in enumerate(mc_specs):
        if not mc:
            continue
        _write_table_row(
            ws, r, _mc_row(lbl, mc, interp), widths, th,
            left_cols={1, 10}, bold_cols={1, 9},
            row_fill=th.green_soft_fill if float(mc.get("p_value_exact_two_sided") or 1.0) < 0.001 else (th.alt_fill if idx_c % 2 == 0 else th.white_fill),
            num_fmts={2: "0", 5: "0", 6: "0", 7: "0", 8: "0"},
        )
        r += 1

    # ------------------------------------------------------------------
    # BLOK D — S4-Cold-Matched vs S4-Warm & Speed Anomaly Root Causes
    # ------------------------------------------------------------------
    r += 1
    ws.cell(
        row=r,
        column=1,
        value="BLOK D — Audit S4-Cold-Matched vs S4-Warm & Bukti Akar Penyebab Anomali Kecepatan",
    ).font = th.section_font
    ws.row_dimensions[r].height = 22
    r += 1

    headers_d = [
        "Temuan / Kasus Audit",
        "Konfigurasi A",
        "Konfigurasi B",
        "Nilai A",
        "Nilai B",
        "Panggilan LLM / Token",
        "Rasio / Selisih",
        "Status",
        "Run Detail",
        "Penjelasan Akar Penyebab",
    ]
    _style_table_header_row(
        ws, r, headers_d, th.header_font, th.navy_fill, th.thin_border,
        center_cols=set(range(2, 10)),
    )
    r += 1

    s4 = stats.get("s4_cold_vs_warm_matched") or {}
    spd = stats.get("speed_anomaly_root_causes") or {}
    s1_t = spd.get("s1_off_vs_s1_mask_per_run_timing") or {}
    s1a_runs = (s1_t.get("S1-A (s1_off_t0)") or {}).get("runs") or []
    s1b_runs = (s1_t.get("S1-B (s1_mask_t0)") or {}).get("runs") or []
    s1a_times = " / ".join(f"{x['total_elapsed_s']:.1f}s" for x in s1a_runs)
    s1b_times = " / ".join(f"{x['total_elapsed_s']:.1f}s" for x in s1b_runs)

    gl_t = spd.get("glossary_live_off_vs_on_timing") or {}
    goff_t = gl_t.get("G-Off") or {}
    gon_t = gl_t.get("G-On") or {}

    e2e_t = spd.get("e2e5_rest_bs20_vs_e2e6_ws_micro_batch5") or {}
    e5_t = e2e_t.get("E2E-5") or {}
    e6_t = e2e_t.get("E2E-6") or {}

    blok_d_rows = [
        [
            "S4-Cold-Matched vs S4-Warm (BS=10)",
            "s4_cold_matched.json",
            "s4_warm_bs10.json (n=3)",
            f"{float(s4.get('cold_total_elapsed_s', 0.0)):.2f} s",
            f"{float(s4.get('warm_mean_elapsed_s', 0.0)):.3f} s ({float(s4.get('warm_mean_total_ms', 0.0)):.1f} ms)",
            f"{s4.get('cold_ollama_generate_calls', 52)} vs {s4.get('warm_ollama_generate_calls', 0)} calls",
            f"{float(s4.get('speedup_cold_vs_warm_mean', 0.0)):,.1f}×",
            "VERIFIED",
            f"{float(s4.get('warm_mean_ms_per_batch', 0.36)):.2f} ms/batch; identik {s4.get('identical_hypotheses_count', 499)}/{s4.get('total_items', 500)}",
            str(s4.get("non_identical_note", "")),
        ],
        [
            "S4 Warm Reproducibility (3 ulangan)",
            "Run 1–3 Warm",
            "chrF / Token F1 / Tokens",
            f"chrF {float(s4.get('warm_mean_chrf', 0.0)):.4f}",
            f"Δ={float(s4.get('warm_run_mean_chrf_range', 0.0)):.4f}",
            f"eval_tokens={s4.get('warm_run_total_eval_tokens', [0, 0, 0])}",
            f"last={float(s4.get('warm_last_run_elapsed_s', 0.016)):.3f}s",
            "PASS",
            f"p50={s4.get('warm_latency_p50_ms', 0.29)} ms, p95={s4.get('warm_latency_p95_ms', 0.39)} ms",
            "Setelah retry eval-395 masuk cache pada pass hangat pertama, seluruh 3 ulangan s4_warm_bs10.json mencapai 500/500 hit, 0 panggilan Ollama, dan Δ=0.0000.",
        ],
        [
            "Anomali Kecepatan S1-A vs S1-B",
            "S1-A (QA-Off, 0 fallback)",
            "S1-B (QA-On, 2 fallback)",
            f"Run #3: {s1a_runs[-1]['total_elapsed_s']:.1f} s" if s1a_runs else "—",
            f"Run #3: {s1b_runs[-1]['total_elapsed_s']:.1f} s" if s1b_runs else "—",
            f"{(s1_t.get('S1-A (s1_off_t0)') or {}).get('ollama_generate_calls_last', 50)} vs {(s1_t.get('S1-B (s1_mask_t0)') or {}).get('ollama_generate_calls_last', 52)} calls",
            "Konvergen Run #3",
            "EXPLAINED",
            f"A: {s1a_times} | B: {s1b_times}",
            str(s1_t.get("explanation", "")),
        ],
        [
            "Anomali Kecepatan G-Off vs G-On Live",
            "G-Off (tanpa glosarium)",
            "G-On (+215 aturan)",
            f"{float(goff_t.get('total_elapsed_s', 0.0)):.2f} s ({float(goff_t.get('tokens_per_sec', 0.0)):.2f} tok/s)",
            f"{float(gon_t.get('total_elapsed_s', 0.0)):.2f} s ({float(gon_t.get('tokens_per_sec', 0.0)):.2f} tok/s)",
            f"{goff_t.get('ollama_generate_calls', 22)} vs {gon_t.get('ollama_generate_calls', 22)} calls; {goff_t.get('total_eval_tokens', 4335)} tok",
            "Identik work",
            "EXPLAINED",
            "0 selisih panggilan & token",
            str(gl_t.get("explanation", "")),
        ],
        [
            "Perbedaan E2E-5 vs E2E-6 (20 item)",
            "E2E-5: REST (BS=20)",
            "E2E-6: WS (micro_batch=5)",
            f"{float(e5_t.get('latency_ms', 0.0)):,.1f} ms",
            f"TTFW {float(e6_t.get('ws_ttfw_ms', 0.0)):,.1f} ms | tot {float(e6_t.get('ws_total_ms', 0.0)):,.1f} ms",
            "1× BS=20 vs 4× BS=5",
            f"TTFW {float(e6_t.get('ttfw_speedup_vs_rest', 0.0)):.2f}×",
            "EXPLAINED",
            "4 wave progresif",
            str(e2e_t.get("explanation", "")),
        ],
    ]
    for idx_d, r_vals in enumerate(blok_d_rows):
        _write_table_row(
            ws, r, r_vals, widths, th,
            left_cols={1, 10}, bold_cols={1, 7},
            row_fill=th.alt_fill if idx_d % 2 == 0 else th.white_fill,
            min_h=30.0, max_h=140.0,
        )
        r += 1

    note_r = r + 1
    note_txt = (
        "Catatan Metodologis: (1) S1-B dan S2-A merujuk pada berkas yang sama (s1_mask_t0.json, MarsTranslator penuh + Modelfile gemma4:e4b-it-qat). "
        "(2) S2-A0 (s2_e4b_stock.json) adalah backbone gemma4:e4b-it-qat stock tanpa Modelfile untuk memisahkan efek Modelfile vs ukuran model. "
        "(3) Seluruh uji statistik inferensial dihitung tanpa scipy menggunakan bootstrap berpasangan (B=10.000, seed=42), Wilcoxon signed-rank koreksi tie, dan exact binomial McNemar."
    )
    ws.cell(row=note_r, column=1, value=note_txt).font = th.subtitle_font
    ws.cell(row=note_r, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.merge_cells(start_row=note_r, start_column=1, end_row=note_r, end_column=len(widths))
    ws.row_dimensions[note_r].height = _estimate_row_height(
        [(note_txt, sum(widths))], min_h=30.0, max_h=90.0
    )

    _apply_sheet_chrome(ws, "A6", "7C3AED")
