"""Blok B live WebVTT subtitle translation E2E benchmark."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

import httpx

from e2e_core.api_suite import DEFAULT_EXTENSION_ORIGIN
from e2e_core.vtt import compute_subtitle_metrics, parse_webvtt, render_webvtt
from eval_core.metrics import REPO_ROOT

DEFAULT_SUB_OUT = REPO_ROOT / "Artikel" / "eval_results" / "live_subtitle_e2e.json"
DEFAULT_VTT_PATH = REPO_ROOT / "dataset" / "eval" / "sample_tech_lecture.vtt"
DEFAULT_VTT_OUT = REPO_ROOT / "Artikel" / "eval_results" / "sample_tech_lecture_id.vtt"


async def run_subtitle_e2e(
    base_url: str,
    token: str,
    vtt_path: Path,
    vtt_out_path: Path,
    output_path: Path,
    *,
    chunk_size: int = 15,
) -> dict[str, Any]:
    """Execute Blok B live WebVTT subtitle translation benchmark (Cold vs Warm)."""
    if not 1 <= chunk_size <= 20:
        raise ValueError("chunk_size harus di antara 1 sampai 20.")

    clean_base = base_url.rstrip("/")
    auth_headers = {
        "X-Mars-Token": token,
        "Origin": DEFAULT_EXTENSION_ORIGIN,
    }
    raw_vtt = vtt_path.read_text(encoding="utf-8")
    cues = parse_webvtt(raw_vtt)
    if not cues:
        raise ValueError(f"Tidak ada cue ditemukan di {vtt_path}")

    async def _translate_all_cues(client: httpx.AsyncClient) -> tuple[list[str], float]:
        translated: list[str] = []
        started = time.perf_counter()
        for offset in range(0, len(cues), chunk_size):
            slice_cues = cues[offset : offset + chunk_size]
            items = [
                {"id": f"cue-{offset + i + 1}", "text": cue["text"]}
                for i, cue in enumerate(slice_cues)
            ]
            resp = await client.post(
                "/api/v1/translate/batch",
                headers=auth_headers,
                json={
                    "mode": "subtitle",
                    "items": items,
                    "options": {"temperature": 0.0, "top_p": 1.0},
                },
            )
            resp.raise_for_status()
            data = resp.json()
            by_id = {entry["id"]: entry["translated_text"] for entry in data.get("results", [])}
            for item in items:
                translated.append(by_id.get(item["id"], item["text"]))
        return translated, time.perf_counter() - started

    runs: list[dict[str, Any]] = []
    async with httpx.AsyncClient(base_url=clean_base, trust_env=False, timeout=180.0) as client:
        # SUB-1: Cold Cache
        await client.delete("/api/v1/cache/clear", headers=auth_headers)
        cold_texts, cold_s = await _translate_all_cues(client)
        reconstructed_cold = render_webvtt(cues, cold_texts)
        vtt_out_path.parent.mkdir(parents=True, exist_ok=True)
        vtt_out_path.write_text(reconstructed_cold, encoding="utf-8")
        cold_metrics = compute_subtitle_metrics(cues, reconstructed_cold, cold_texts, cold_s)
        runs.append({"code": "SUB-1", "mode": "cold", **cold_metrics})

        # SUB-2: Warm Cache
        warm_texts, warm_s = await _translate_all_cues(client)
        reconstructed_warm = render_webvtt(cues, warm_texts)
        warm_metrics = compute_subtitle_metrics(cues, reconstructed_warm, warm_texts, warm_s)
        runs.append({"code": "SUB-2", "mode": "warm", **warm_metrics})

    report = {
        "base_url": clean_base,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "vtt_source": str(vtt_path),
        "vtt_output": str(vtt_out_path),
        "chunk_size": chunk_size,
        "runs": runs,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def _print_sub_summary(report: dict[str, Any]) -> None:
    print("\n=== Blok B: Live Subtitle WebVTT E2E ===")
    for r in report["runs"]:
        print(
            f"  [{r['parser_status']}] {r['code']} ({r['mode']}): "
            f"cues={r['cue_count']} dur={r['video_duration_s']}s "
            f"elapsed={r['elapsed_s']}s RTF={r['rtf']} "
            f"ts_int={r['timestamp_integrity_pct']}% TTPR={r['ttpr']}"
        )
