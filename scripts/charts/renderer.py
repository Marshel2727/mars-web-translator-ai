"""Shared SVG/PNG rendering, JSON loading, and formatting helpers for publication charts."""

from __future__ import annotations

import html
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "Artikel" / "eval_results"
SVGS_DIR = REPO_ROOT / "Artikel" / "assets" / "figcraft"
ASSETS_DIR = REPO_ROOT / "Artikel" / "assets"
SINTA2_ASSETS_DIR = REPO_ROOT / "Artikel" / "sinta2(Khazanah)" / "assets"

FONT_FAMILY = "Segoe UI, Arial, Helvetica, sans-serif"


def fmt_id(val: float, decimals: int = 2) -> str:
    """Format number using Indonesian thousands dot and decimal comma."""
    s = f"{val:,.{decimals}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_en(val: float, decimals: int = 2) -> str:
    """Format number using international thousands comma and decimal point."""
    return f"{val:,.{decimals}f}"


def fmt_num(val: float, decimals: int = 2, lang: str = "id") -> str:
    """Format number according to manuscript language ('id' or 'en')."""
    return fmt_en(val, decimals) if lang == "en" else fmt_id(val, decimals)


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
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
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
