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
    SVGS_DIR,
    build_figure5_svg,
    build_figure6_svg,
    esc,
    find_chrome,
    fmt_id,
    load_json,
    rasterize_svg,
    rep_stat,
)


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


__all__ = [
    "ASSETS_DIR",
    "EVAL_DIR",
    "FONT_FAMILY",
    "REPO_ROOT",
    "SVGS_DIR",
    "build_figure5_svg",
    "build_figure6_svg",
    "esc",
    "find_chrome",
    "fmt_id",
    "load_json",
    "main",
    "rasterize_svg",
    "rep_stat",
]


if __name__ == "__main__":
    raise SystemExit(main())
