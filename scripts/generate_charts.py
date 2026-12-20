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

import argparse
from pathlib import Path
import sys

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from charts import (  # noqa: E402
    ASSETS_DIR,
    EVAL_DIR,
    FONT_FAMILY,
    REPO_ROOT,
    SINTA2_ASSETS_DIR,
    SVGS_DIR,
    build_figure5_svg,
    build_figure6_svg,
    build_figure_qa_en_svg,
    esc,
    find_chrome,
    fmt_en,
    fmt_id,
    fmt_num,
    load_json,
    rasterize_svg,
    rep_stat,
)


def _generate_id(out_dir: Path | None = None) -> int:
    assets_dir = out_dir if out_dir is not None else ASSETS_DIR
    svgs_dir = (out_dir / "figcraft") if out_dir is not None else SVGS_DIR
    svgs_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    svg5, audit5 = build_figure5_svg(lang="id")
    svg5_path = svgs_dir / "gambar5_evaluasi_s2_s3.svg"
    png5_path = assets_dir / "gambar5_evaluasi_s2_s3.png"
    svg5_path.write_text(svg5, encoding="utf-8")
    w5, h5 = rasterize_svg(svg5_path, png5_path, 1600, 680)

    svg6, audit6 = build_figure6_svg(lang="id")
    svg6_path = svgs_dir / "gambar6_streaming_cache_subtitel.svg"
    png6_path = assets_dir / "gambar6_streaming_cache_subtitel.png"
    svg6_path.write_text(svg6, encoding="utf-8")
    w6, h6 = rasterize_svg(svg6_path, png6_path, 1600, 640)

    print("=== Generated Data-Driven Manuscript Charts (ID) ===")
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


def _generate_en(out_dir: Path | None = None) -> int:
    assets_dir = out_dir if out_dir is not None else SINTA2_ASSETS_DIR
    assets_dir.mkdir(parents=True, exist_ok=True)

    svg5, audit5 = build_figure5_svg(lang="en")
    svg5_path = assets_dir / "fig_s2_s3_tradeoff_en.svg"
    png5_path = assets_dir / "fig_s2_s3_tradeoff_en.png"
    svg5_path.write_text(svg5, encoding="utf-8")
    w5, h5 = rasterize_svg(svg5_path, png5_path, 1600, 640)

    svg6, audit6 = build_figure6_svg(lang="en")
    svg6_path = assets_dir / "fig_streaming_cache_subtitle_en.svg"
    png6_path = assets_dir / "fig_streaming_cache_subtitle_en.png"
    svg6_path.write_text(svg6, encoding="utf-8")
    w6, h6 = rasterize_svg(svg6_path, png6_path, 1600, 606)

    svg_qa, audit_qa = build_figure_qa_en_svg()
    svg_qa_path = assets_dir / "fig_qa_ablation_en.svg"
    png_qa_path = assets_dir / "fig_qa_ablation_en.png"
    svg_qa_path.write_text(svg_qa, encoding="utf-8")
    w_qa, h_qa = rasterize_svg(svg_qa_path, png_qa_path, 1600, 580)

    print("=== Generated Data-Driven Manuscript Charts (EN / SINTA 2) ===")
    print(f"Figure S2/S3: {png5_path} ({w5}x{h5} px)")
    for pt in audit5["s2"]:
        print(f"  [S2] {pt['code']} {pt['label']}: chrF={pt['chrf_mean']:.2f}±{pt['chrf_sd']:.2f}, t={pt['time_mean']:.2f}±{pt['time_sd']:.2f}s, vram={pt['vram_mb']} MiB ({pt['gpu_pct']}%), fb={pt['fb']:.2f}%")
    for r in audit5["s3"]:
        print(f"  [S3] {r['bs']}: t={r['time_mean']:.2f}±{r['time_sd']:.2f}s, speedup={r['speedup']:.2f}x, fb={r['fb']:.2f}%, reg={r['reg']}")

    print(f"Figure Streaming/Cache/Subtitle: {png6_path} ({w6}x{h6} px)")
    print(f"  [API] REST={audit6['rest_s']:.2f}s, WS_total={audit6['ws_total_s']:.2f}s, WS_TTFW={audit6['ws_ttfw_s']:.2f}s")
    print(f"  [S4]  Cold={audit6['s4_cold_s']:.2f}s, Warm={audit6['s4_warm_s']:.4f}s, Speedup={audit6['s4_speedup']:.0f}x")
    print(f"  [SUB] Cold={audit6['sub_cold_s']:.2f}s (RTF={audit6['sub_rtf']:.4f}), Warm={audit6['sub_warm_s']:.2f}s, Speedup={audit6['sub_speedup']:.0f}x")

    print(f"Figure QA Ablation: {png_qa_path} ({w_qa}x{h_qa} px)")
    print(f"  [DEF] XML={audit_qa['xml_off']}->{audit_qa['xml_on']}, PureLLM={audit_qa['gen_off']}->{audit_qa['gen_on']}, Tokens={audit_qa['tok_off']}->{audit_qa['tok_on']} ({audit_qa['tok_corr']} corr + {audit_qa['tok_ws']} ws / {audit_qa['n_source_tokens']} src), DefItems={audit_qa['defective_items_off']}->{audit_qa['defective_items_on']}, NegGuards={audit_qa['n_negative_guards']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate data-driven SVG & 300-DPI PNG manuscript charts.")
    parser.add_argument("--lang", choices=("id", "en"), default="id", help="Chart language (default: id).")
    parser.add_argument("--out-dir", type=Path, default=None, help="Optional output directory override.")
    args = parser.parse_args(argv)

    if args.lang == "en":
        return _generate_en(out_dir=args.out_dir)
    return _generate_id(out_dir=args.out_dir)


__all__ = [
    "ASSETS_DIR",
    "EVAL_DIR",
    "FONT_FAMILY",
    "REPO_ROOT",
    "SINTA2_ASSETS_DIR",
    "SVGS_DIR",
    "build_figure5_svg",
    "build_figure6_svg",
    "build_figure_qa_en_svg",
    "esc",
    "find_chrome",
    "fmt_en",
    "fmt_id",
    "fmt_num",
    "load_json",
    "main",
    "rasterize_svg",
    "rep_stat",
]


if __name__ == "__main__":
    raise SystemExit(main())
