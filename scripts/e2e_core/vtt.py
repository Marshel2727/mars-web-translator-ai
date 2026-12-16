"""WebVTT parsing, rendering, and subtitle fidelity metrics."""

from __future__ import annotations

import re
from typing import Any

from eval_core.metrics import extract_technical_tokens

_TIMING_LINE_RE = re.compile(
    r"^(?P<start>(?:\d{2,}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+"
    r"(?P<end>(?:\d{2,}:)?\d{2}:\d{2}\.\d{3})(?P<settings>.*)$"
)
_VTT_HEADER_BLOCK_RE = re.compile(r"^(?:WEBVTT|NOTE|STYLE|REGION)(?:[\s\t]|$)")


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
        if _VTT_HEADER_BLOCK_RE.match(lines[0]):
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
        normalized_body = re.sub(
            r"\n{2,}", "\n", body.replace("\r\n", "\n").replace("\r", "\n")
        ).strip()
        block_lines.append(normalized_body or cue["text"])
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
    if len(translated_texts) != len(orig_cues):
        raise ValueError("Jumlah terjemahan harus sama dengan jumlah cue WebVTT.")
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
