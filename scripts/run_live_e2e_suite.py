#!/usr/bin/env python3
"""Live end-to-end (black-box) test suite for Mars Web Translator AI.

Covers two empirical validation blocks against a running local FastAPI server
(`127.0.0.1:8000`) + Ollama GPU backend:
  - Blok A (`--api-e2e`): Auth/CORS rejection (401/403), health/GPU check (200),
    REST batch latency vs WebSocket `/api/v1/ws/translate` Time-to-First-Wave (TTFW),
    invalid model switch rejection/rollback, and HTTP cache hit + SHA-256 profile invalidation.
  - Blok B (`--subtitle-e2e`): Real WebVTT subtitle file translation (`mode="subtitle"`),
    timestamp integrity audit, Real-Time Factor (RTF), TTPR, and Cold vs Warm cache speed.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

import httpx
import websockets

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from run_eval import extract_technical_tokens, load_eval_dataset  # noqa: E402

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_API_OUT = REPO_ROOT / "Artikel" / "eval_results" / "live_api_e2e.json"
DEFAULT_SUB_OUT = REPO_ROOT / "Artikel" / "eval_results" / "live_subtitle_e2e.json"
DEFAULT_VTT_PATH = REPO_ROOT / "dataset" / "eval" / "sample_tech_lecture.vtt"
DEFAULT_VTT_OUT = REPO_ROOT / "Artikel" / "eval_results" / "sample_tech_lecture_id.vtt"
DEFAULT_EVAL_DATASET = REPO_ROOT / "dataset" / "eval" / "eval.jsonl"
DEFAULT_EXTENSION_ORIGIN = "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

_TIMING_LINE_RE = re.compile(
    r"^(?P<start>(?:\d{2}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+"
    r"(?P<end>(?:\d{2}:)?\d{2}:\d{2}\.\d{3})(?P<settings>.*)$"
)


def load_api_token(explicit_token: str | None = None) -> str:
    """Resolve MARS_API_TOKEN from CLI flag, environment, or server/.env."""
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()

    env_tok = os.environ.get("MARS_API_TOKEN", "").strip()
    if env_tok:
        return env_tok

    env_path = REPO_ROOT / "server" / ".env"
    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == "MARS_API_TOKEN":
                cleaned = val.strip().strip('"').strip("'")
                if cleaned:
                    return cleaned

    raise RuntimeError(
        "MARS_API_TOKEN tidak ditemukan di --token, environment variable, maupun server/.env."
    )


def timestamp_to_seconds(ts: str) -> float:
    """Convert WebVTT timestamp (`HH:MM:SS.mmm` or `MM:SS.mmm`) to seconds."""
    parts = ts.strip().split(":")
    if len(parts) == 2:
        hours = 0
        minutes, secs = int(parts[0]), float(parts[1])
    elif len(parts) == 3:
        hours, minutes, secs = int(parts[0]), int(parts[1]), float(parts[2])
    else:
        raise ValueError(f"Format timestamp WebVTT tidak valid: {ts!r}")
    return hours * 3600.0 + minutes * 60.0 + secs


def parse_webvtt(vtt_text: str) -> list[dict[str, str]]:
    """Parse WebVTT text into ordered cue dictionaries."""
    normalized = vtt_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", normalized.strip())
    cues: list[dict[str, str]] = []

    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln != ""]
        if not lines:
            continue
        if lines[0].startswith("WEBVTT") or lines[0].startswith(("NOTE", "STYLE", "REGION")):
            continue

        timing_idx = -1
        for idx, line in enumerate(lines):
            if "-->" in line:
                timing_idx = idx
                break
        if timing_idx == -1:
            continue

        m = _TIMING_LINE_RE.match(lines[timing_idx].strip())
        if not m:
            raise ValueError(f"Baris timing WebVTT tidak valid: {lines[timing_idx]!r}")

        cue_id = "\n".join(lines[:timing_idx]).strip() if timing_idx > 0 else ""
        payload_text = "\n".join(lines[timing_idx + 1 :]).strip()
        if not payload_text:
            continue

        cues.append(
            {
                "cue_id": cue_id,
                "start": m.group("start"),
                "end": m.group("end"),
                "settings": m.group("settings").rstrip(),
                "timing": lines[timing_idx].strip(),
                "text": payload_text,
            }
        )
    return cues


def render_webvtt(cues: list[dict[str, str]], translated_texts: list[str] | None = None) -> str:
    """Reconstruct a valid WebVTT string preserving exact cue timings."""
    if translated_texts is not None and len(translated_texts) != len(cues):
        raise ValueError("Jumlah terjemahan harus sama dengan jumlah cue WebVTT.")

    parts = ["WEBVTT", ""]
    for idx, cue in enumerate(cues):
        body = translated_texts[idx] if translated_texts is not None else cue["text"]
        block_lines: list[str] = []
        if cue.get("cue_id"):
            block_lines.append(cue["cue_id"])
        timing = cue.get("timing") or f"{cue['start']} --> {cue['end']}{cue.get('settings', '')}"
        block_lines.append(timing)
        block_lines.append(body.strip() or cue["text"])
        parts.append("\n".join(block_lines))
        parts.append("")
    return "\n".join(parts)


def compute_subtitle_metrics(
    orig_cues: list[dict[str, str]],
    reconstructed_vtt: str,
    translated_texts: list[str],
    elapsed_s: float,
) -> dict[str, Any]:
    """Verify WebVTT round-trip timestamp integrity, RTF, and token preservation."""
    reparsed = parse_webvtt(reconstructed_vtt)
    exact_timings = sum(
        1
        for orig, got in zip(orig_cues, reparsed)
        if orig["start"] == got["start"] and orig["end"] == got["end"]
    )
    cue_count = len(orig_cues)
    parser_ok = len(reparsed) == cue_count and exact_timings == cue_count
    timestamp_integrity_pct = (
        round((exact_timings / cue_count) * 100.0, 2) if cue_count > 0 else 0.0
    )

    video_duration_s = round(
        max((timestamp_to_seconds(c["end"]) for c in orig_cues), default=0.0),
        2,
    )
    rtf = round(elapsed_s / video_duration_s, 4) if video_duration_s > 0 else 0.0

    ratios: list[float] = []
    for cue, hyp in zip(orig_cues, translated_texts):
        src_tokens = extract_technical_tokens(cue["text"])
        if not src_tokens:
            ratios.append(1.0)
            continue
        matched = sum(1 for tok in src_tokens if tok in hyp)
        ratios.append(matched / len(src_tokens))
    ttpr = round(sum(ratios) / len(ratios), 4) if ratios else 1.0

    return {
        "cue_count": cue_count,
        "video_duration_s": video_duration_s,
        "elapsed_s": round(elapsed_s, 2),
        "rtf": rtf,
        "timestamp_integrity_pct": timestamp_integrity_pct,
        "ttpr": ttpr,
        "parser_status": "PASS" if parser_ok else "FAIL",
    }


def _http_to_ws_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.startswith("https://"):
        return "wss://" + clean[len("https://") :]
    if clean.startswith("http://"):
        return "ws://" + clean[len("http://") :]
    return clean


async def run_api_e2e(
    base_url: str,
    token: str,
    output_path: Path,
    *,
    dataset_path: Path = DEFAULT_EVAL_DATASET,
) -> dict[str, Any]:
    """Execute Blok A live black-box tests against the running FastAPI server."""
    clean_base = base_url.rstrip("/")
    ws_base = _http_to_ws_url(clean_base)
    auth_headers = {
        "X-Mars-Token": token,
        "Origin": DEFAULT_EXTENSION_ORIGIN,
    }

    records = load_eval_dataset(dataset_path, limit=20)
    batch_items = [{"id": r.id, "text": r.source} for r in records]
    small_items = batch_items[:5]
    tests: list[dict[str, Any]] = []

    async with httpx.AsyncClient(base_url=clean_base, trust_env=False, timeout=180.0) as client:
        # E2E-1: Missing token -> 401
        t0 = time.perf_counter()
        r1 = await client.get("/api/v1/health/")
        l1 = round((time.perf_counter() - t0) * 1000.0, 1)
        tests.append(
            {
                "code": "E2E-1",
                "actual": f"HTTP {r1.status_code}",
                "latency_ms": l1,
                "status": "PASS" if r1.status_code == 401 else "FAIL",
                "details": {"status_code": r1.status_code},
            }
        )

        # E2E-2: Invalid token -> 401
        t0 = time.perf_counter()
        r2 = await client.post(
            "/api/v1/translate/batch",
            headers={"X-Mars-Token": "invalid-e2e-token", "Origin": DEFAULT_EXTENSION_ORIGIN},
            json={"mode": "translate", "items": small_items[:1]},
        )
        l2 = round((time.perf_counter() - t0) * 1000.0, 1)
        tests.append(
            {
                "code": "E2E-2",
                "actual": f"HTTP {r2.status_code}",
                "latency_ms": l2,
                "status": "PASS" if r2.status_code == 401 else "FAIL",
                "details": {"status_code": r2.status_code},
            }
        )

        # E2E-3: Forbidden Origin with valid token -> 403
        t0 = time.perf_counter()
        r3 = await client.post(
            "/api/v1/translate/batch",
            headers={"X-Mars-Token": token, "Origin": "https://evil.example"},
            json={"mode": "translate", "items": small_items[:1]},
        )
        l3 = round((time.perf_counter() - t0) * 1000.0, 1)
        tests.append(
            {
                "code": "E2E-3",
                "actual": f"HTTP {r3.status_code}",
                "latency_ms": l3,
                "status": "PASS" if r3.status_code == 403 else "FAIL",
                "details": {"status_code": r3.status_code},
            }
        )

        # E2E-4: Health check & GPU gate -> 200
        t0 = time.perf_counter()
        r4 = await client.get("/api/v1/health/", headers=auth_headers)
        l4 = round((time.perf_counter() - t0) * 1000.0, 1)
        h_json = r4.json() if r4.headers.get("content-type", "").startswith("application/json") else {}
        am = h_json.get("active_model") or {}
        e4_ok = r4.status_code == 200 and h_json.get("status") == "ok" and bool(am.get("gpu"))
        vram_mb = round(am["vram_bytes"] / (1024 * 1024), 1) if isinstance(am.get("vram_bytes"), int) else None
        tests.append(
            {
                "code": "E2E-4",
                "actual": f"HTTP {r4.status_code}, status={h_json.get('status')}, gpu={am.get('gpu')}, vram={vram_mb} MiB",
                "latency_ms": l4,
                "status": "PASS" if e4_ok else "FAIL",
                "details": h_json,
            }
        )

        # E2E-5: REST batch cold (20 items)
        await client.delete("/api/v1/cache/clear", headers=auth_headers)
        t0 = time.perf_counter()
        r5 = await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": batch_items,
                "options": {"temperature": 0.0, "top_p": 1.0},
            },
        )
        rest_total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        r5_json = r5.json() if r5.status_code == 200 else {}
        rest_count = len(r5_json.get("results") or [])
        e5_ok = r5.status_code == 200 and rest_count == len(batch_items)
        tests.append(
            {
                "code": "E2E-5",
                "actual": f"HTTP {r5.status_code}, {rest_count}/{len(batch_items)} item, total {rest_total_ms} ms",
                "latency_ms": rest_total_ms,
                "status": "PASS" if e5_ok else "FAIL",
                "details": {"status_code": r5.status_code, "count": rest_count},
            }
        )

        # E2E-6: WebSocket streaming TTFW vs total REST (20 items cold)
        await client.delete("/api/v1/cache/clear", headers=auth_headers)
        ws_url = f"{ws_base}/api/v1/ws/translate"
        ws_ttfw_ms: float | None = None
        ws_total_ms: float = 0.0
        ws_items_received = 0
        ws_error: str | None = None

        async with websockets.connect(
            ws_url,
            origin=DEFAULT_EXTENSION_ORIGIN,
            proxy=None,
            open_timeout=10,
            close_timeout=5,
        ) as ws:
            await ws.send(json.dumps({"action": "auth", "token": token}))
            auth_ack = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            if auth_ack.get("event") != "authenticated":
                raise RuntimeError(f"WebSocket auth gagal: {auth_ack}")

            t_ws_start = time.perf_counter()
            await ws.send(
                json.dumps(
                    {
                        "action": "translate",
                        "request_id": "e2e-ws-1",
                        "mode": "translate",
                        "micro_batch_size": 5,
                        "items": batch_items,
                        "options": {"temperature": 0.0, "top_p": 1.0},
                    }
                )
            )
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=180))
                ev = msg.get("event")
                if ev == "translated_item":
                    ws_items_received += 1
                    if ws_ttfw_ms is None:
                        ws_ttfw_ms = round((time.perf_counter() - t_ws_start) * 1000.0, 1)
                elif ev == "batch_done":
                    ws_total_ms = round((time.perf_counter() - t_ws_start) * 1000.0, 1)
                    break
                elif ev == "error":
                    ws_error = f"{msg.get('code')}: {msg.get('detail')}"
                    ws_total_ms = round((time.perf_counter() - t_ws_start) * 1000.0, 1)
                    break

        e6_ok = (
            ws_error is None
            and ws_items_received == len(batch_items)
            and ws_ttfw_ms is not None
            and ws_ttfw_ms < rest_total_ms
        )
        ttfw_ratio = round(rest_total_ms / ws_ttfw_ms, 2) if ws_ttfw_ms else 0.0
        tests.append(
            {
                "code": "E2E-6",
                "actual": (
                    f"{ws_items_received}/{len(batch_items)} item, TTFW={ws_ttfw_ms} ms "
                    f"({ttfw_ratio}x lebih cepat dari total REST), total={ws_total_ms} ms"
                    if ws_error is None
                    else f"ERROR {ws_error}"
                ),
                "latency_ms": ws_ttfw_ms if ws_ttfw_ms is not None else ws_total_ms,
                "status": "PASS" if e6_ok else "FAIL",
                "details": {
                    "ws_ttfw_ms": ws_ttfw_ms,
                    "ws_total_ms": ws_total_ms,
                    "rest_total_ms": rest_total_ms,
                    "ttfw_speedup_vs_rest": ttfw_ratio,
                    "items_received": ws_items_received,
                    "error": ws_error,
                },
            }
        )

        # E2E-7: Reject & rollback invalid model switch
        m_before = await client.get("/api/v1/models/", headers=auth_headers)
        active_before = (m_before.json() or {}).get("active_model")
        t0 = time.perf_counter()
        r7 = await client.post(
            "/api/v1/models/active",
            headers=auth_headers,
            json={"model": "nonexistent-e2e-model:latest"},
        )
        l7 = round((time.perf_counter() - t0) * 1000.0, 1)
        m_after = await client.get("/api/v1/models/", headers=auth_headers)
        active_after = (m_after.json() or {}).get("active_model")
        e7_ok = r7.status_code in (400, 404, 502) and active_before == active_after
        tests.append(
            {
                "code": "E2E-7",
                "actual": f"HTTP {r7.status_code}, active tetap={active_after}",
                "latency_ms": l7,
                "status": "PASS" if e7_ok else "FAIL",
                "details": {
                    "status_code": r7.status_code,
                    "active_before": active_before,
                    "active_after": active_after,
                },
            }
        )

        # E2E-8: Cache hit HTTP & SHA-256 profile invalidation
        await client.delete("/api/v1/cache/clear", headers=auth_headers)
        await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": small_items,
                "options": {"temperature": 0.0, "top_p": 1.0},
            },
        )
        stats_1 = (await client.get("/api/v1/cache/stats", headers=auth_headers)).json()
        entries_1 = int(stats_1.get("total_entries", 0))

        t0 = time.perf_counter()
        r8_hit = await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": small_items,
                "options": {"temperature": 0.0, "top_p": 1.0},
            },
        )
        hit_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        stats_2 = (await client.get("/api/v1/cache/stats", headers=auth_headers)).json()
        entries_2 = int(stats_2.get("total_entries", 0))

        await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": small_items,
                "options": {"temperature": 0.1, "top_p": 1.0},
            },
        )
        stats_3 = (await client.get("/api/v1/cache/stats", headers=auth_headers)).json()
        entries_3 = int(stats_3.get("total_entries", 0))

        e8_ok = (
            r8_hit.status_code == 200
            and entries_1 == len(small_items)
            and entries_2 == entries_1
            and entries_3 > entries_2
        )
        tests.append(
            {
                "code": "E2E-8",
                "actual": f"Hit={hit_ms} ms (entries={entries_2}); ubah T->0.1 entries={entries_3}",
                "latency_ms": hit_ms,
                "status": "PASS" if e8_ok else "FAIL",
                "details": {
                    "entries_after_t0": entries_1,
                    "entries_after_repeat": entries_2,
                    "entries_after_t01": entries_3,
                    "warm_hit_ms": hit_ms,
                },
            }
        )

    report = {
        "base_url": clean_base,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "rest_total_ms": rest_total_ms,
        "ws_ttfw_ms": ws_ttfw_ms,
        "ws_total_ms": ws_total_ms,
        "tests": tests,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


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


def _print_api_summary(report: dict[str, Any]) -> None:
    print("\n=== Blok A: Live API, Security & WebSocket E2E ===")
    for t in report["tests"]:
        print(f"  [{t['status']}] {t['code']}: {t['actual']} ({t['latency_ms']} ms)")


def _print_sub_summary(report: dict[str, Any]) -> None:
    print("\n=== Blok B: Live Subtitle WebVTT E2E ===")
    for r in report["runs"]:
        print(
            f"  [{r['parser_status']}] {r['code']} ({r['mode']}): "
            f"cues={r['cue_count']} dur={r['video_duration_s']}s "
            f"elapsed={r['elapsed_s']}s RTF={r['rtf']} "
            f"ts_int={r['timestamp_integrity_pct']}% TTPR={r['ttpr']}"
        )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run live black-box E2E tests against Mars Web Translator FastAPI & Ollama."
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="FastAPI server base URL.")
    parser.add_argument("--token", default=None, help="Optional X-Mars-Token override.")
    parser.add_argument("--api-e2e", action="store_true", help="Run Blok A (API/Security/WebSocket E2E).")
    parser.add_argument("--subtitle-e2e", action="store_true", help="Run Blok B (WebVTT subtitle E2E).")
    parser.add_argument("--api-output", default=str(DEFAULT_API_OUT), help="JSON output path for Blok A.")
    parser.add_argument("--subtitle-output", default=str(DEFAULT_SUB_OUT), help="JSON output path for Blok B.")
    parser.add_argument("--vtt", default=str(DEFAULT_VTT_PATH), help="Input WebVTT file path.")
    parser.add_argument("--vtt-out", default=str(DEFAULT_VTT_OUT), help="Output translated WebVTT path.")
    parser.add_argument("--chunk-size", type=int, default=15, help="Cues per subtitle batch request (1-20).")
    return parser


async def _async_main(args: argparse.Namespace) -> int:
    run_a = args.api_e2e or (not args.api_e2e and not args.subtitle_e2e)
    run_b = args.subtitle_e2e or (not args.api_e2e and not args.subtitle_e2e)
    token = load_api_token(args.token)

    if run_a:
        api_rpt = await run_api_e2e(args.base_url, token, Path(args.api_output))
        _print_api_summary(api_rpt)
        print(f"Saved Blok A JSON -> {args.api_output}")

    if run_b:
        sub_rpt = await run_subtitle_e2e(
            args.base_url,
            token,
            Path(args.vtt),
            Path(args.vtt_out),
            Path(args.subtitle_output),
            chunk_size=args.chunk_size,
        )
        _print_sub_summary(sub_rpt)
        print(f"Saved Blok B JSON -> {args.subtitle_output}")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return asyncio.run(_async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
