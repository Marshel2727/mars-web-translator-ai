#!/usr/bin/env python3
"""Export empirical live browser session metrics from SQLite cache and server.log.

Reads `server/data/translation_cache.db` (read-only) and `.runtime/server.log`
to produce `Artikel/eval_results/live_browser_db_audit.json`, which populates
Blok D on the `Uji_Langsung_E2E_Web` sheet in Data_Evaluasi_Bab3_MarsTranslator.xlsx.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import statistics
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from run_eval import extract_technical_tokens  # noqa: E402

DEFAULT_DB_PATH = REPO_ROOT / "server" / "data" / "translation_cache.db"
ACTUAL_LOG_PATH = REPO_ROOT / ".runtime" / "server.log"
DEFAULT_OUT_PATH = REPO_ROOT / "Artikel" / "eval_results" / "live_browser_db_audit.json"
DEFAULT_SESSION_GAP_SECONDS = 600

_WORD_LENGTH_CLASSES: list[tuple[str, int, int | None]] = [
    ("1–2 kata (Nav/Label UI)", 0, 2),
    ("3–5 kata (Subjudul/Menu)", 3, 5),
    ("6–15 kata (Kalimat Pendek)", 6, 15),
    ("16–30 kata (Paragraf Sedang)", 16, 30),
    (">30 kata (Paragraf Panjang)", 31, None),
]

_LATENCY_BUCKETS: list[tuple[str, float, float | None]] = [
    ("< 500 ms", 0.0, 500.0),
    ("500–999 ms", 500.0, 1000.0),
    ("1.000–1.999 ms", 1000.0, 2000.0),
    ("2.000–3.999 ms", 2000.0, 4000.0),
    (">= 4.000 ms", 4000.0, None),
]

_SITE_MARKERS = [
    ("Python Docs (asyncio)", ["asyncio", "the python standard library", "asynchronous i/o"]),
    ("FastAPI Docs (path-params)", ["fastapi", "path parameters", "query parameter models"]),
    ("Docker Docs (best-practices)", ["multi-stage builds", "ephemeral containers", "dockerfile"]),
    ("MDN Web Docs (Using Fetch)", ["using the fetch api", "fetch is the modern replacement", "making a request"]),
    ("TypeScript Docs (Narrowing)", ["typeof type guards", "truthiness narrowing", "discriminated unions", "typescript docs"]),
    ("Ollama / GitHub Docs (docs.ollama.com)", ["ollama", "structured outputs", "anthropic compatibility"]),
]

_PURE_CODE_RE = re.compile(
    r"^\s*(?:def\s+\w+\s*\(|class\s+\w+\s*[:({]|import\s+\w+\s+from\s+['\"]|"
    r"const\s+\w+\s*=|let\s+\w+\s*=|function\s+\w+\s*\(|SELECT\s+.+\s+FROM\s+|"
    r"#!/|FROM\s+\w+:|RUN\s+apt-get|COPY\s+\.)",
    re.MULTILINE,
)

_GIN_LOG_RE = re.compile(
    r"\[GIN\]\s+\d{4}/\d{2}/\d{2}\s+-\s+(?P<hms>\d{2}:\d{2}:\d{2})\s+\|\s*"
    r"(?P<code>\d+)\s*\|\s*(?P<dur>[0-9.]+(?:ns|µs|us|ms|s|m[0-9.]+s))\s*\|.*POST\s+\"/api/generate\""
)


def _parse_gin_duration_ms(dur_str: str) -> float | None:
    if dur_str.endswith("ns"):
        return float(dur_str[:-2]) / 1_000_000.0
    if dur_str.endswith(("µs", "us")):
        return float(dur_str[:-2]) / 1000.0
    if dur_str.endswith("ms"):
        return float(dur_str[:-2])
    if "m" in dur_str and dur_str.endswith("s"):
        m_part, s_part = dur_str[:-1].split("m", 1)
        return (float(m_part) * 60.0 + float(s_part)) * 1000.0
    if dur_str.endswith("s"):
        return float(dur_str[:-1]) * 1000.0
    return None


def _is_pure_code_block(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if _PURE_CODE_RE.search(stripped):
        return True
    lines = stripped.splitlines()
    if len(lines) >= 3 and sum(1 for ln in lines if ln.rstrip().endswith((";", "{", "}"))) >= 2:
        return True
    return False


def _split_chronological_sessions(
    rows: list[tuple[Any, ...]],
    gap_seconds: int = DEFAULT_SESSION_GAP_SECONDS,
) -> list[list[tuple[Any, ...]]]:
    """Partition ordered DB rows into chronological browsing sessions by idle gap."""
    if not rows:
        return []
    sessions: list[list[tuple[Any, ...]]] = [[rows[0]]]
    prev_dt = _parse_utc_timestamp(rows[0][5])
    for row in rows[1:]:
        cur_dt = _parse_utc_timestamp(row[5])
        if (
            prev_dt is not None
            and cur_dt is not None
            and (cur_dt - prev_dt).total_seconds() >= gap_seconds
        ):
            sessions.append([row])
        else:
            sessions[-1].append(row)
        if cur_dt is not None:
            prev_dt = cur_dt
    return sessions


def _parse_utc_timestamp(raw: Any) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        iso_candidate = cleaned[:-1] + "+00:00" if cleaned.endswith("Z") else cleaned
        dt = datetime.fromisoformat(iso_candidate)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _session_label(index: int, sess_rows: list[tuple[Any, ...]]) -> str:
    modes = {r[1] for r in sess_rows}
    if index == 1:
        return "Sesi 1: Dokumentasi Teknis Resmi (6 Situs)"
    if "subtitle" in modes:
        return f"Sesi {index}: YouTube & Subtitel Live"
    if index == 2:
        return "Sesi 2: Web Sosial & Umum (X / Login)"
    return f"Sesi {index}: Web Sosial & Umum"


def _audit_row_slice(slice_rows: list[tuple[Any, ...]]) -> dict[str, Any]:
    """Compute character, word-length, defect, and TTPR metrics for a row slice."""
    nodes = len(slice_rows)
    word_counts = [len((r[3] or "").split()) for r in slice_rows]
    src_chars = sum(len(r[3] or "") for r in slice_rows)
    hyp_chars = sum(len(r[4] or "") for r in slice_rows)
    expansion_ratio = round(hyp_chars / src_chars, 4) if src_chars else 0.0

    xml_leaks = 0
    cjk_leaks = 0
    unchanged_failsafe = 0
    pure_code_blocks = 0
    tok_items = 0
    total_tokens = 0
    kept_tokens = 0
    ttpr_sum = 0.0
    tech_samples: list[dict[str, Any]] = []

    for row_id, _mode, _prof, src_raw, hyp_raw, created_at in slice_rows:
        src = src_raw or ""
        hyp = hyp_raw or ""
        if src.strip() == hyp.strip():
            unchanged_failsafe += 1
        has_entity_leak = bool(re.search(r"&(?:lt|gt|amp);", hyp)) and not bool(
            re.search(r"&(?:lt|gt|amp);", src)
        )
        has_tag_leak = bool(re.search(r"</?(?:item|text_to_translate)\b", hyp)) and not bool(
            re.search(r"</?(?:item|text_to_translate)\b", src)
        )
        if has_entity_leak or has_tag_leak:
            xml_leaks += 1
        if re.search(r"[\u4e00-\u9fff]", hyp) and not re.search(r"[\u4e00-\u9fff]", src):
            cjk_leaks += 1
        if _is_pure_code_block(src):
            pure_code_blocks += 1

        src_toks = sorted(extract_technical_tokens(src))
        if src_toks:
            tok_items += 1
            total_tokens += len(src_toks)
            matched = sum(1 for tok in src_toks if tok in hyp)
            kept_tokens += matched
            item_ttpr = matched / len(src_toks)
            ttpr_sum += item_ttpr
            tech_samples.append(
                {
                    "db_id": int(row_id),
                    "created_at": created_at,
                    "tokens": src_toks,
                    "source": src,
                    "translated": hyp,
                    "ttpr": round(item_ttpr, 4),
                }
            )

    ttpr_all = round(((nodes - tok_items) + ttpr_sum) / nodes, 4) if nodes else 1.0
    ttpr_tok = round(ttpr_sum / tok_items, 4) if tok_items else 1.0
    return {
        "nodes": nodes,
        "src_chars": src_chars,
        "hyp_chars": hyp_chars,
        "expansion_ratio": expansion_ratio,
        "mean_words": round(statistics.mean(word_counts), 1) if word_counts else 0.0,
        "median_words": round(statistics.median(word_counts), 1) if word_counts else 0.0,
        "max_words": max(word_counts) if word_counts else 0,
        "xml_leaks": xml_leaks,
        "cjk_leaks": cjk_leaks,
        "unchanged_failsafe": unchanged_failsafe,
        "pure_code_blocks_sent": pure_code_blocks,
        "tech_token_items": tok_items,
        "tech_tokens_total": total_tokens,
        "tech_tokens_preserved": kept_tokens,
        "ttpr_all": ttpr_all,
        "ttpr_tok": ttpr_tok,
        "defects": xml_leaks + cjk_leaks + unchanged_failsafe + pure_code_blocks,
        "tech_samples": tech_samples,
    }


def _summarize_log_calls(
    entries: list[tuple[int, str, float | None]],
    include_hours: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Summarize parsed Gin /api/generate entries and compute latency buckets."""
    total_calls = len(entries)
    non200_calls = 0
    durs_ms: list[float] = []
    hours_seen: set[int] = set()
    for hh, code, parsed_ms in entries:
        hours_seen.add(hh)
        if code != "200":
            non200_calls += 1
            continue
        if parsed_ms is not None:
            durs_ms.append(parsed_ms)

    durs_sorted = sorted(durs_ms)
    n_ok = len(durs_sorted)
    p50_ms = round(statistics.median(durs_sorted), 1) if n_ok else None
    p95_idx = min(n_ok - 1, int(n_ok * 0.95)) if n_ok else 0
    p95_ms = round(durs_sorted[p95_idx], 1) if n_ok else None
    mean_ms = round(statistics.mean(durs_sorted), 1) if n_ok else None

    stats: dict[str, Any] = {
        "total_calls": total_calls,
        "http_200_calls": n_ok,
        "cancelled_or_non200_calls": non200_calls,
        "mean_ms": mean_ms,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "min_ms": round(durs_sorted[0], 1) if n_ok else None,
        "max_ms": round(durs_sorted[-1], 1) if n_ok else None,
    }
    if include_hours:
        stats["hours_included"] = sorted(hours_seen)

    buckets: list[dict[str, Any]] = []
    for label, low, high in _LATENCY_BUCKETS:
        if high is None:
            cnt = sum(1 for d in durs_sorted if d >= low)
        else:
            cnt = sum(1 for d in durs_sorted if low <= d < high)
        pct = round((cnt / n_ok) * 100.0, 2) if n_ok else 0.0
        buckets.append({"bucket": label, "count": cnt, "pct": pct})
    return stats, buckets


def _build_site_breakdown(s1_rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    """Partition Session 1 rows into non-overlapping chronological site windows."""
    if not s1_rows:
        return []
    first_hits: list[tuple[int, str]] = []
    for label, markers in _SITE_MARKERS:
        hit_idx = next(
            (
                idx
                for idx, row in enumerate(s1_rows)
                if any(m in (row[3] or "").lower() for m in markers)
            ),
            None,
        )
        if hit_idx is not None:
            first_hits.append((hit_idx, label))
    first_hits.sort(key=lambda item: item[0])

    if not first_hits:
        metrics = _audit_row_slice(s1_rows)
        return [
            {
                "site": "Sesi 1 (Umum)",
                "nodes": metrics["nodes"],
                "src_chars": metrics["src_chars"],
                "hyp_chars": metrics["hyp_chars"],
                "mean_words": metrics["mean_words"],
                "tech_token_items": metrics["tech_token_items"],
                "defects": metrics["defects"],
            }
        ]

    breakdown: list[dict[str, Any]] = []
    for idx, (_hit_pos, site_label) in enumerate(first_hits):
        start_idx = 0 if idx == 0 else first_hits[idx][0]
        end_idx = first_hits[idx + 1][0] if idx + 1 < len(first_hits) else len(s1_rows)
        slice_rows = s1_rows[start_idx:end_idx]
        metrics = _audit_row_slice(slice_rows)
        breakdown.append(
            {
                "site": site_label,
                "nodes": metrics["nodes"],
                "src_chars": metrics["src_chars"],
                "hyp_chars": metrics["hyp_chars"],
                "mean_words": metrics["mean_words"],
                "tech_token_items": metrics["tech_token_items"],
                "defects": metrics["defects"],
            }
        )
    return breakdown


def _bucket_word_count(wc: int, low: int, high: int | None) -> bool:
    if high is None:
        return wc >= low
    return low <= wc <= high


def build_live_db_audit(
    db_path: Path = DEFAULT_DB_PATH,
    log_path: Path = ACTUAL_LOG_PATH,
    existing_audit_path: Path | None = DEFAULT_OUT_PATH,
) -> dict[str, Any]:
    """Compute audit statistics from SQLite translation_cache and server.log."""
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite cache database tidak ditemukan: {db_path}")

    db_uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(db_uri, uri=True)
    try:
        rows = conn.execute(
            "SELECT id, mode, translation_profile, original_text, translated_text, created_at "
            "FROM translation_cache ORDER BY id ASC"
        ).fetchall()
    finally:
        conn.close()

    sessions_raw = _split_chronological_sessions(rows, gap_seconds=DEFAULT_SESSION_GAP_SECONDS)
    s1_rows = sessions_raw[0] if sessions_raw else []
    s1_metrics = _audit_row_slice(s1_rows)

    total_nodes = len(s1_rows)
    mode_counts = dict(Counter(r[1] for r in s1_rows))
    unique_profiles = sorted({r[2] for r in s1_rows if r[2]})
    timestamps = [r[5] for r in s1_rows if r[5]]
    time_range_utc = {
        "start": min(timestamps) if timestamps else None,
        "end": max(timestamps) if timestamps else None,
    }

    joined_lower = "\n".join((r[3] or "").lower() for r in s1_rows)
    detected_sites = [
        label for label, markers in _SITE_MARKERS if any(m in joined_lower for m in markers)
    ]

    # Parse Ollama /api/generate latency from server.log.
    # Session 1 entries match Session 1's local hour; later hours go to server_log_latest.
    s1_target_hh: int | None = None
    if timestamps:
        dt_start = _parse_utc_timestamp(min(timestamps))
        if dt_start is not None:
            s1_target_hh = dt_start.astimezone().hour

    s1_log_entries: list[tuple[int, str, float | None]] = []
    latest_log_entries: list[tuple[int, str, float | None]] = []
    if log_path.exists():
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        for m in _GIN_LOG_RE.finditer(log_text):
            hh = int(m.group("hms").split(":", 1)[0])
            code = m.group("code")
            parsed_ms = _parse_gin_duration_ms(m.group("dur")) if code == "200" else None
            if s1_target_hh is None or hh == s1_target_hh:
                s1_log_entries.append((hh, code, parsed_ms))
            else:
                latest_log_entries.append((hh, code, parsed_ms))

    server_log_inference, _ = _summarize_log_calls(s1_log_entries, include_hours=False)
    if (
        server_log_inference["total_calls"] == 0
        and existing_audit_path is not None
        and existing_audit_path.exists()
    ):
        try:
            prev_payload = json.loads(existing_audit_path.read_text(encoding="utf-8"))
            prev_log = prev_payload.get("server_log_inference")
            if isinstance(prev_log, dict) and int(prev_log.get("total_calls", 0)) > 0:
                server_log_inference = dict(prev_log)
        except Exception:
            pass

    server_log_latest, latency_buckets_latest = _summarize_log_calls(
        latest_log_entries, include_hours=True
    )

    sessions_summary: list[dict[str, Any]] = []
    tech_token_samples: list[dict[str, Any]] = []
    doc_word_counts: list[int] = []
    social_word_counts: list[int] = []
    subtitle_word_counts: list[int] = []

    for idx, sess_rows in enumerate(sessions_raw, start=1):
        sess_label = _session_label(idx, sess_rows)
        sess_timestamps = [r[5] for r in sess_rows if r[5]]
        sess_modes = dict(Counter(r[1] for r in sess_rows))
        metrics = _audit_row_slice(sess_rows)
        sessions_summary.append(
            {
                "session_id": f"Sesi {idx}",
                "label": sess_label,
                "time_start_utc": min(sess_timestamps) if sess_timestamps else None,
                "time_end_utc": max(sess_timestamps) if sess_timestamps else None,
                "mode_counts": sess_modes,
                "nodes": metrics["nodes"],
                "src_chars": metrics["src_chars"],
                "hyp_chars": metrics["hyp_chars"],
                "expansion_ratio": metrics["expansion_ratio"],
                "mean_words": metrics["mean_words"],
                "median_words": metrics["median_words"],
                "max_words": metrics["max_words"],
                "xml_leaks": metrics["xml_leaks"],
                "cjk_leaks": metrics["cjk_leaks"],
                "unchanged_failsafe": metrics["unchanged_failsafe"],
                "pure_code_blocks_sent": metrics["pure_code_blocks_sent"],
                "tech_token_items": metrics["tech_token_items"],
                "tech_tokens_total": metrics["tech_tokens_total"],
                "tech_tokens_preserved": metrics["tech_tokens_preserved"],
                "ttpr_all": metrics["ttpr_all"],
                "ttpr_tok": metrics["ttpr_tok"],
            }
        )

        wcs = [len((r[3] or "").split()) for r in sess_rows]
        if idx == 1:
            doc_word_counts.extend(wcs)
            for sample in metrics["tech_samples"]:
                tech_token_samples.append({"session": sess_label, **sample})
        else:
            if "subtitle" in sess_modes:
                subtitle_word_counts.extend(wcs)
            else:
                social_word_counts.extend(wcs)
            for sample in metrics["tech_samples"][:2]:
                tech_token_samples.append({"session": sess_label, **sample})

    word_length_buckets: list[dict[str, Any]] = []
    for label, low, high in _WORD_LENGTH_CLASSES:
        doc_c = sum(1 for wc in doc_word_counts if _bucket_word_count(wc, low, high))
        soc_c = sum(1 for wc in social_word_counts if _bucket_word_count(wc, low, high))
        sub_c = sum(1 for wc in subtitle_word_counts if _bucket_word_count(wc, low, high))
        word_length_buckets.append(
            {
                "bucket": label,
                "doc_count": doc_c,
                "social_count": soc_c,
                "subtitle_count": sub_c,
                "total_count": doc_c + soc_c + sub_c,
            }
        )

    site_breakdown = _build_site_breakdown(s1_rows)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "db_path": str(db_path),
        "log_path": str(log_path) if log_path.exists() else None,
        "total_cached_nodes": total_nodes,
        "total_source_chars": s1_metrics["src_chars"],
        "mean_words": s1_metrics["mean_words"],
        "median_words": s1_metrics["median_words"],
        "max_words": s1_metrics["max_words"],
        "mode_counts": mode_counts,
        "unique_profiles": [p[:12] for p in unique_profiles],
        "time_range_utc": time_range_utc,
        "detected_sites": detected_sites,
        "defect_audit": {
            "xml_leaks": s1_metrics["xml_leaks"],
            "cjk_leaks": s1_metrics["cjk_leaks"],
            "unchanged_failsafe": s1_metrics["unchanged_failsafe"],
            "pure_code_blocks_sent": s1_metrics["pure_code_blocks_sent"],
            "tech_token_items": s1_metrics["tech_token_items"],
            "tech_tokens_preserved": s1_metrics["tech_tokens_preserved"],
            "tech_tokens_total": s1_metrics["tech_tokens_total"],
            "ttpr_all": s1_metrics["ttpr_all"],
            "ttpr_tok": s1_metrics["ttpr_tok"],
        },
        "server_log_inference": server_log_inference,
        "deep_analysis": {
            "sessions": sessions_summary,
            "word_length_buckets": word_length_buckets,
            "site_breakdown": site_breakdown,
            "server_log_latest": server_log_latest,
            "latency_buckets_latest": latency_buckets_latest,
            "tech_token_samples": tech_token_samples,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export empirical DB & server log audit JSON.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite translation_cache.db.")
    parser.add_argument("--log", default=str(ACTUAL_LOG_PATH), help="Path to .runtime/server.log.")
    parser.add_argument("--output", default=str(DEFAULT_OUT_PATH), help="Output JSON file path.")
    parser.add_argument(
        "--existing-audit",
        default=None,
        help="Optional existing audit JSON used to preserve Session 1 server_log_inference if rotated out.",
    )
    args = parser.parse_args(argv)

    out_path = Path(args.output)
    existing_path = Path(args.existing_audit) if args.existing_audit else out_path
    audit = build_live_db_audit(
        Path(args.db),
        Path(args.log),
        existing_audit_path=existing_path,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
    deep = audit["deep_analysis"]
    total_all = sum(s["nodes"] for s in deep["sessions"])
    print(f"Live DB audit written to {out_path}")
    print(
        f"  S1Nodes={audit['total_cached_nodes']} | TotalAllSessions={total_all} ({len(deep['sessions'])} sessions) | "
        f"Sites={len(audit['detected_sites'])} | TTPR_all={audit['defect_audit']['ttpr_all']} | "
        f"S1_HTTP200={audit['server_log_inference']['http_200_calls']} | "
        f"Latest_HTTP200={deep['server_log_latest']['http_200_calls']} (hours={deep['server_log_latest']['hours_included']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
