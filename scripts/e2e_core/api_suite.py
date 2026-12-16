"""Blok A live API, security, and WebSocket streaming E2E suite."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any

import httpx
import websockets

from eval_core.dataset_io import load_eval_dataset
from eval_core.metrics import REPO_ROOT

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_API_OUT = REPO_ROOT / "Artikel" / "eval_results" / "live_api_e2e.json"
DEFAULT_EVAL_DATASET = REPO_ROOT / "dataset" / "eval" / "eval.jsonl"
DEFAULT_EXTENSION_ORIGIN = "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


def load_api_token(explicit_token: str | None = None) -> str:
    """Resolve MARS_API_TOKEN from CLI flag, environment, or server/.env."""
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()

    env_tok = os.environ.get("MARS_API_TOKEN", "").strip()
    if env_tok:
        return env_tok

    env_path = REPO_ROOT / "server" / ".env"
    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == "MARS_API_TOKEN":
                cleaned = val.strip()
                if len(cleaned) >= 2 and (
                    (cleaned[0] == cleaned[-1] == '"')
                    or (cleaned[0] == cleaned[-1] == "'")
                ):
                    cleaned = cleaned[1:-1]
                if cleaned:
                    return cleaned

    raise RuntimeError(
        "MARS_API_TOKEN tidak ditemukan di --token, environment variable, maupun server/.env."
    )


def _http_to_ws_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.startswith("https://"):
        return "wss://" + clean[len("https://") :]
    if clean.startswith("http://"):
        return "ws://" + clean[len("http://") :]
    return clean


def _safe_json(resp: httpx.Response) -> dict[str, Any]:
    if not resp.headers.get("content-type", "").startswith("application/json"):
        return {}
    try:
        parsed = resp.json()
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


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
        active_before = _safe_json(m_before).get("active_model") if m_before.status_code == 200 else None
        t0 = time.perf_counter()
        r7 = await client.post(
            "/api/v1/models/active",
            headers=auth_headers,
            json={"model": "nonexistent-e2e-model:latest"},
        )
        l7 = round((time.perf_counter() - t0) * 1000.0, 1)
        m_after = await client.get("/api/v1/models/", headers=auth_headers)
        active_after = _safe_json(m_after).get("active_model") if m_after.status_code == 200 else None
        e7_ok = (
            m_before.status_code == 200
            and m_after.status_code == 200
            and r7.status_code in (400, 404, 502)
            and active_before == active_after
        )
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
        r8_cold = await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": small_items,
                "options": {"temperature": 0.0, "top_p": 1.0},
            },
        )
        stats_1_resp = await client.get("/api/v1/cache/stats", headers=auth_headers)
        stats_1 = _safe_json(stats_1_resp) if stats_1_resp.status_code == 200 else {}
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
        stats_2_resp = await client.get("/api/v1/cache/stats", headers=auth_headers)
        stats_2 = _safe_json(stats_2_resp) if stats_2_resp.status_code == 200 else {}
        entries_2 = int(stats_2.get("total_entries", 0))

        r8_t01 = await client.post(
            "/api/v1/translate/batch",
            headers=auth_headers,
            json={
                "mode": "translate",
                "items": small_items,
                "options": {"temperature": 0.1, "top_p": 1.0},
            },
        )
        stats_3_resp = await client.get("/api/v1/cache/stats", headers=auth_headers)
        stats_3 = _safe_json(stats_3_resp) if stats_3_resp.status_code == 200 else {}
        entries_3 = int(stats_3.get("total_entries", 0))

        e8_ok = (
            r8_cold.status_code == 200
            and r8_hit.status_code == 200
            and r8_t01.status_code == 200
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


def _print_api_summary(report: dict[str, Any]) -> None:
    print("\n=== Blok A: Live API, Security & WebSocket E2E ===")
    for t in report["tests"]:
        print(f"  [{t['status']}] {t['code']}: {t['actual']} ({t['latency_ms']} ms)")
