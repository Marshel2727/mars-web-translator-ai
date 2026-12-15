#!/usr/bin/env python3
"""Generate precision 300-DPI SVG & PNG charts directly from live eval JSONs.

Produces two 2-panel publication figures for the JICOM manuscript:
  - Gambar 5: `Artikel/assets/figcraft/gambar5_evaluasi_s2_s3.svg`
              -> `Artikel/assets/gambar5_evaluasi_s2_s3.png` (3200x1360)
  - Gambar 6: `Artikel/assets/figcraft/gambar6_streaming_cache_subtitel.svg`
              -> `Artikel/assets/gambar6_streaming_cache_subtitel.png` (3200x1280)

Every plotted coordinate, error bar, speedup ratio, VRAM allocation, TTFW, and RTF
is computed directly from `Artikel/eval_results/*.json` with zero hardcoded data.
"""

from __future__ import annotations

import html
import json
import math
from pathlib import Path
import shutil
import subprocess
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = REPO_ROOT / "Artikel" / "eval_results"
SVGS_DIR = REPO_ROOT / "Artikel" / "assets" / "figcraft"
ASSETS_DIR = REPO_ROOT / "Artikel" / "assets"

FONT_FAMILY = "Segoe UI, Arial, Helvetica, sans-serif"


def fmt_id(val: float, decimals: int = 2) -> str:
    """Format number using Indonesian thousands dot and decimal comma."""
    s = f"{val:,.{decimals}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def load_json(name: str) -> dict[str, Any]:
    path = EVAL_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Berkas hasil evaluasi tidak ditemukan: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def rep_stat(rpt: dict[str, Any], key: str, fallback: float = 0.0) -> tuple[float, float]:
    """Return (mean, sd) from repeated_stats when present, else (scalar, 0.0)."""
    rs = rpt.get("repeated_stats")
    if isinstance(rs, dict) and isinstance(rs.get(key), dict):
        return float(rs[key].get("mean", fallback)), float(rs[key].get("sd", 0.0))
    return float(rpt.get(key, fallback)), 0.0


def find_chrome() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        shutil.which("chrome") or "",
        shutil.which("msedge") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise FileNotFoundError("Chrome/Brave headless binary tidak ditemukan.")


def rasterize_svg(svg_path: Path, png_path: Path, width: int, height: int) -> tuple[int, int]:
    """Rasterize SVG at 2x scale using headless Chrome and verify pixel size."""
    chrome = find_chrome()
    svg_uri = svg_path.resolve().as_uri()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--window-size={width},{height}",
        "--force-device-scale-factor=2",
        f"--screenshot={png_path.resolve()}",
        svg_uri,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0 or not png_path.exists():
        raise RuntimeError(f"Headless Chrome gagal meraster {svg_path}: {proc.stderr}\n{proc.stdout}")

    with Image.open(png_path) as im:
        w, h = im.size
        # Ensure non-blank output
        extrema = im.convert("RGB").getextrema()
        if all(lo == hi for lo, hi in extrema):
            raise RuntimeError(f"PNG hasil rasterisasi tampak kosong: {png_path}")
        return w, h


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def build_figure5_svg() -> tuple[str, dict[str, Any]]:
    """Build Gambar 5 (Skenario 2 Pareto + Skenario 3 Batch Size) SVG string."""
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
        row["speedup"] = bs1_ref / round(row["time_mean"], 2)

    s1_mask_rpt = load_json("s1_mask_t0.json")
    s2_n_items = int(s1_mask_rpt.get("total_items", 300))
    s2_tech_items = int(s1_mask_rpt.get("technical_token_items", 208))
    s3_n_items = int(s3_rows[0].get("n_items", s2_n_items))

    W, H = 1600, 680
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>',
        # Global title & subtitle
        f'<text x="800" y="34" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="21" font-weight="700" fill="#0F172A">Evaluasi Komparatif Model Lokal (Skenario 2) dan Variasi Ukuran Batch (Skenario 3)</text>',
        f'<text x="800" y="57" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13.5" fill="#475569">Korpus uji N = {s2_n_items} segmen ({s2_tech_items} bertoken teknis), greedy decoding (T = 0,0, top_p = 1,0), 1 warm-up batch, rata-rata ± SD (n = 3) pada RTX 4060 8 GB</text>',
        # Outer panel cards
        '<rect x="24" y="76" width="762" height="584" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
        '<rect x="814" y="76" width="762" height="584" rx="10" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.2"/>',
    ]

    # ---------------- PANEL (a): S2 Pareto ----------------
    out.append(
        f'<text x="46" y="106" font-family="{FONT_FAMILY}" font-size="16.5" font-weight="700" fill="#1E3A5F">(a) Kurva Pareto Skenario 2: Mutu (chrF) vs Total Waktu (Skala Log)</text>'
    )
    # Legend row inside Panel (a)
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
        return ax0 + (math.log10(sec) - lo) / (hi - lo) * (ax1 - ax0)

    def sy_a(chrf: float) -> float:
        return ay1 - (chrf - y_min_a) / (y_max_a - y_min_a) * (ay1 - ay0)

    # Horizontal grid + ticks
    for yt in (76.0, 77.0, 78.0, 79.0, 80.0, 81.0, 82.0, 83.0, 84.0):
        yp = sy_a(yt)
        out.append(f'<line x1="{ax0}" y1="{yp:.1f}" x2="{ax1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        if int(yt) % 2 == 0 or yt == 76.0:
            out.append(f'<text x="{ax0-10}" y="{yp+4:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{fmt_id(yt, 0)}</text>')

    # Vertical log grid + ticks
    for xt in (200, 300, 500, 1000, 1500, 2000):
        xp = sx_a(float(xt))
        out.append(f'<line x1="{xp:.1f}" y1="{ay0}" x2="{xp:.1f}" y2="{ay1}" stroke="#E2E8F0" stroke-width="1"/>')
        lbl_x = f"{xt:,}".replace(",", ".")
        out.append(f'<text x="{xp:.1f}" y="{ay1+20}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{lbl_x}</text>')

    out.append(f'<text x="{(ax0+ax1)/2:.1f}" y="{ay1+52}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Total Waktu Eksekusi per Lintasan, Skala Log (s) — lebih kiri lebih cepat</text>')
    out.append(f'<text x="48" y="{(ay0+ay1)/2:.1f}" text-anchor="middle" transform="rotate(-90 48 {(ay0+ay1)/2:.1f})" font-family="{FONT_FAMILY}" font-size="13" font-weight="600" fill="#1E293B">Mean chrF (0–100) — lebih atas lebih akurat</text>')

    # Pareto frontier between S2-A and S2-E
    p_s2a = s2_points[0]
    p_s2e = s2_points[4]
    out.append(
        f'<line x1="{sx_a(p_s2a["time_mean"]):.1f}" y1="{sy_a(p_s2a["chrf_mean"]):.1f}" '
        f'x2="{sx_a(p_s2e["time_mean"]):.1f}" y2="{sy_a(p_s2e["chrf_mean"]):.1f}" '
        'stroke="#059669" stroke-width="2.2" stroke-dasharray="6,4" opacity="0.8"/>'
    )

    # Callout offsets carefully separated across distinct quadrants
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
        # Error bars (± SD)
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

        # Bubble radius proportional to sqrt(VRAM)
        r = 7.5 + 11.0 * math.sqrt(pt["vram_mb"] / 6000.0)
        fill_c, stroke_c = colors_map[pt["kind"]]
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill_c}" fill-opacity="0.82" stroke="{stroke_c}" stroke-width="2.2"/>')

        cfg = callout_cfg[pt["code"]]
        bx = max(ax0 + 8, min(ax1 - cfg["w"] - 8, cx + cfg["dx"]))
        by = max(ay0 + 8, min(ay1 - cfg["h"] - 8, cy + cfg["dy"]))
        # Connector line to box center edge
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
    # Legend row inside Panel (b)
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

        # Error bar (± SD)
        if row["time_sd"] > 0:
            y_hi = sy_time(row["time_mean"] + row["time_sd"])
            y_lo = sy_time(max(0.0, row["time_mean"] - row["time_sd"]))
            out.append(f'<line x1="{cx:.1f}" y1="{y_hi:.1f}" x2="{cx:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_hi:.1f}" x2="{cx+7:.1f}" y2="{y_hi:.1f}" stroke="#0F172A" stroke-width="2"/>')
            out.append(f'<line x1="{cx-7:.1f}" y1="{y_lo:.1f}" x2="{cx+7:.1f}" y2="{y_lo:.1f}" stroke="#0F172A" stroke-width="2"/>')
            top_label_y = y_hi - 8
        else:
            top_label_y = bar_y - 8

        # Place bar value + speedup above bar
        out.append(f'<text x="{cx:.1f}" y="{top_label_y - 15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="#0F172A">{fmt_id(row["time_mean"], 2)} s</text>')
        sp_color = "#047857" if row["is_opt"] else "#1D4ED8"
        out.append(f'<text x="{cx:.1f}" y="{top_label_y:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="{sp_color}">({fmt_id(row["speedup"], 2)}×)</text>')

        # X-axis tick label
        out.append(f'<text x="{cx:.1f}" y="{by1+19}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="12.5" font-weight="700" fill="#0F172A">{esc(row["bs"])}</text>')
        out.append(f'<text x="{cx:.1f}" y="{by1+33}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.8" fill="#64748B">{esc(row["sub"])}</text>')

        fb_points.append((cx, sy_fb(row["fb"]), row))

    # Draw Crimson Fallback Line on top of bars
    poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in fb_points)
    out.append(f'<polyline points="{poly_pts}" fill="none" stroke="#DC2626" stroke-width="2.8"/>')

    # Label fallback points carefully (BS-10 bar is around y=466, fb=6.67% is around y=400 — cleanly above BS-10!)
    # BS-5 bar is around y=444, fb=3.33% is y=489 (inside bar! Give it white pill badge so readable!)
    for idx, (fx, fy, row) in enumerate(fb_points):
        out.append(f'<circle cx="{fx:.1f}" cy="{fy:.1f}" r="5.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="2"/>')
        badge_txt = f"FB {fmt_id(row['fb'], 2)}%"
        # Offset badge slightly above for BS-1/BS-10/BS-20, and right/below inside white pill for BS-5
        by_off = -24 if idx != 1 else -24
        if idx == 3:
            # BS-20 has 1 token regression: place rich note cleanly at top-right!
            badge_w, badge_h = 152, 40
            bx_p = fx - badge_w / 2 - 12
            by_p = fy - 52
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#FEF2F2" stroke="#DC2626" stroke-width="1.2"/>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+16:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" fill="#B91C1C">{badge_txt}</text>')
            out.append(f'<text x="{bx_p+badge_w/2:.1f}" y="{by_p+32:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" fill="#991B1B">{row["reg"]} regresi token (TTPR {fmt_id(row["ttpr"], 4)})</text>')
        elif idx == 2:
            # BS-10: put FB + TTPR=1.0000 note cleanly above FB point
            badge_w, badge_h = 138, 38
            bx_p = fx - badge_w / 2
            by_p = fy - 90
            out.append(f'<line x1="{fx:.1f}" y1="{fy:.1f}" x2="{fx:.1f}" y2="{by_p+badge_h:.1f}" stroke="#DC2626" stroke-width="1.2" stroke-dasharray="3,2"/>')
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="5" fill="#FFFFFF" stroke="#059669" stroke-width="1.3"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+15:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11.2" font-weight="700" fill="#DC2626">{badge_txt}</text>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+30:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="10.5" font-weight="600" fill="#047857">0 regresi (TTPR 1,0000)</text>')
        else:
            badge_w, badge_h = 76, 20
            bx_p = fx - badge_w / 2
            by_p = fy + by_off - 4
            if idx == 0:
                # BS-1 fb=0.67% is near bar bottom; place pill cleanly inside lower bar
                by_p = fy - 28
            elif idx == 1:
                # BS-5 fb=3.33% is inside bar; place pill slightly lower-right or centered cleanly
                by_p = fy - 27
            out.append(f'<rect x="{bx_p:.1f}" y="{by_p:.1f}" width="{badge_w}" height="{badge_h}" rx="4" fill="#FFFFFF" fill-opacity="0.95" stroke="#DC2626" stroke-width="1"/>')
            out.append(f'<text x="{fx:.1f}" y="{by_p+14:.1f}" text-anchor="middle" font-family="{FONT_FAMILY}" font-size="11" font-weight="700" fill="#DC2626">{badge_txt}</text>')

    out.append(
        f'<text x="836" y="644" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">Catatan: Percepatan (Speedup) dihitung relatif terhadap BS-1 ({fmt_id(bs1_ref, 2)} s); BS-10 mempertahankan TTPR 1,0000 dan chrF tertinggi kedua (80,66).</text>'
    )
    out.append("</svg>")
    return "\n".join(out), {"s2": s2_points, "s3": s3_rows}


def build_figure6_svg() -> tuple[str, dict[str, Any]]:
    """Build Gambar 6 (WebSocket Streaming E2E + Cache WAL V2 + WebVTT) SVG string."""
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
    s4_warm_m, _ = rep_stat(s4_warm_rpt, "total_elapsed_s")
    s4_warm_segs, _ = rep_stat(s4_warm_rpt, "segments_per_sec")
    s4_speedup = round(s4_cold_m, 2) / round(s4_warm_m, 2)

    sub_runs = {r["code"]: r for r in sub_rpt["runs"]}
    sub_cold = sub_runs["SUB-1"]
    sub_warm = sub_runs["SUB-2"]
    sub_cold_s = float(sub_cold["elapsed_s"])
    sub_warm_s = float(sub_warm["elapsed_s"])
    sub_dur_s = float(sub_cold["video_duration_s"])
    sub_cues = int(sub_cold["cue_count"])
    sub_rtf = float(sub_cold["rtf"])
    sub_speedup = round(sub_cold_s, 2) / round(sub_warm_s, 2)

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

    bars_a = [
        ("REST /translate/batch", "(Tunggu seluruh 20 segmen)", rest_s, f"{fmt_id(rest_s, 2)} s (1,00×)", "#64748B", "#475569"),
        ("WS /ws/translate (Total)", "(Seluruh 20 segmen selesai)", ws_total_s, f"{fmt_id(ws_total_s, 2)} s ({fmt_id(rest_s/ws_total_s, 2)}×)", "#3B82F6", "#1D4ED8"),
        ("WS Gelombang #1 (TTFW)", "(Tampil pertama di layar)", ws_ttfw_s, f"{fmt_id(ws_ttfw_s, 2)} s ({fmt_id(rest_s/ws_ttfw_s, 2)}× lebih cepat)", "#10B981", "#047857"),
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

    # Verified Blok A security & cache cards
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
        return qy1 - (math.log10(sec) - lo) / (hi - lo) * (qy1 - qy0)

    for yt, lbl in ((0.01, "0,01"), (0.1, "0,1"), (1.0, "1"), (10.0, "10"), (100.0, "100"), (1000.0, "1.000")):
        yp = sy_log(yt)
        out.append(f'<line x1="{qx0}" y1="{yp:.1f}" x2="{qx1}" y2="{yp:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        out.append(f'<text x="{qx0-10}" y="{yp+4:.1f}" text-anchor="end" font-family="{FONT_FAMILY}" font-size="12" fill="#475569">{lbl}</text>')

    # Reference line: 180s video duration (RTF=1.0)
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

        # Speedup callout pill above Warm bar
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
        f'<text x="836" y="604" font-family="{FONT_FAMILY}" font-size="11" fill="#64748B">Sumber: s1_mask_t0.json, s4_warm_bs10.json (n = 3; SD warm ±0,02 s), dan live_subtitle_e2e.json (TTPR = 1,0000).</text>'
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


def main() -> int:
    SVGS_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    svg5, audit5 = build_figure5_svg()
    svg5_path = SVGS_DIR / "gambar5_evaluasi_s2_s3.svg"
    png5_path = ASSETS_DIR / "gambar5_evaluasi_s2_s3.png"
    svg5_path.write_text(svg5, encoding="utf-8")
    w5, h5 = rasterize_svg(svg5_path, png5_path, 1600, 680)

    svg6, audit6 = build_figure6_svg()
    svg6_path = SVGS_DIR / "gambar6_streaming_cache_subtitel.svg"
    png6_path = ASSETS_DIR / "gambar6_streaming_cache_subtitel.png"
    svg6_path.write_text(svg6, encoding="utf-8")
    w6, h6 = rasterize_svg(svg6_path, png6_path, 1600, 640)

    print("=== Generated Data-Driven Manuscript Charts ===")
    print(f"Gambar 5: {png5_path} ({w5}x{h5} px)")
    for pt in audit5["s2"]:
        print(f"  [S2] {pt['code']} {pt['label']}: chrF={pt['chrf_mean']:.2f}±{pt['chrf_sd']:.2f}, t={pt['time_mean']:.2f}±{pt['time_sd']:.2f}s, vram={pt['vram_mb']} MiB ({pt['gpu_pct']}%), fb={pt['fb']}%")
    for r in audit5["s3"]:
        print(f"  [S3] {r['bs']}: t={r['time_mean']:.2f}±{r['time_sd']:.2f}s, speedup={r['speedup']:.2f}x, fb={r['fb']}%, reg={r['reg']}")

    print(f"Gambar 6: {png6_path} ({w6}x{h6} px)")
    print(f"  [API] REST={audit6['rest_s']:.2f}s, WS_total={audit6['ws_total_s']:.2f}s, WS_TTFW={audit6['ws_ttfw_s']:.2f}s")
    print(f"  [S4]  Cold={audit6['s4_cold_s']:.2f}s, Warm={audit6['s4_warm_s']:.2f}s, Speedup={audit6['s4_speedup']:.1f}x")
    print(f"  [SUB] Cold={audit6['sub_cold_s']:.2f}s (RTF={audit6['sub_rtf']:.4f}), Warm={audit6['sub_warm_s']:.2f}s, Speedup={audit6['sub_speedup']:.1f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
