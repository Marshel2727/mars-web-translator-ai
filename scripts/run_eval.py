"""Evaluation runner and pure-Python metrics for Mars Web Translator AI.

Supports:
- ``--offline``: validates golden dataset references against the backend
  sanitization, QA pipeline, and glossary rules while computing baseline metrics.
- ``--live``: translates evaluation samples through ``TranslatorService`` and
  local Ollama, measuring latency percentiles, chrF, Token F1, technical token
  preservation, fallback rate, and QA rejection rate.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = REPO_ROOT / "server"
DEFAULT_DATASET_PATH = REPO_ROOT / "dataset" / "eval" / "eval.jsonl"

_BACKTICK_CODE_RE = re.compile(r"`([^`\n]+)`")
_URL_RE = re.compile(r"https?://[^\s<>\"'`\]]+")
_PLACEHOLDER_RE = re.compile(r"\{\{[a-zA-Z0-9_]+\}\}|\{[a-zA-Z0-9_]+\}")
_CLI_FLAG_RE = re.compile(r"(?<![A-Za-z0-9_-])--[a-zA-Z0-9][a-zA-Z0-9_-]*")
_CAMEL_CASE_RE = re.compile(r"\b[a-z][a-z0-9]*[A-Z][a-zA-Z0-9]*\b")
_SNAKE_CASE_RE = re.compile(
    r"\b(?:_+[a-zA-Z][a-zA-Z0-9]*|[a-zA-Z][a-zA-Z0-9]*)(?:_[a-zA-Z0-9]+)+\b"
)
_WORD_TOKEN_RE = re.compile(r"\w+")

_FALLBACK_PROMPT_LEAK_MARKERS = (
    "ATURAN OUTPUT",
    "Aturan:",
    "ATURAN:",
    "Jangan ubah kode",
    "Jangan ubah nama",
    "Format output wajib",
    "<text_to_translate>",
    "</text_to_translate>",
    "\\end{text_to_translate}",
    "<text_to_explain>",
    "</text_to_explain>",
    "\\end{text_to_explain}",
    "<input_json>",
    "</input_json>",
)


@dataclass(frozen=True)
class EvalRecord:
    """Single source/reference pair loaded from an evaluation dataset."""

    id: str
    source: str
    reference: str
    expected_glossary_target: str | None = None
    target_term: str | None = None


def _ensure_server_on_path() -> None:
    server_str = str(SERVER_DIR)
    if server_str not in sys.path:
        sys.path.insert(0, server_str)


def compute_chrf(
    reference: str,
    hypothesis: str,
    n: int = 6,
    beta: float = 2.0,
) -> float:
    """Compute character n-gram F-score (chrF) scaled from 0.0 to 100.0."""
    if n < 1:
        raise ValueError("n must be >= 1")
    if beta <= 0:
        raise ValueError("beta must be > 0")

    ref_chars = re.sub(r"\s+", "", reference)
    hyp_chars = re.sub(r"\s+", "", hypothesis)

    if not ref_chars and not hyp_chars:
        return 100.0 if reference.strip() == hypothesis.strip() else 0.0
    if not ref_chars or not hyp_chars:
        return 0.0

    beta_sq = beta * beta
    f_scores: list[float] = []

    for order in range(1, n + 1):
        ref_ngrams = Counter(
            ref_chars[i : i + order] for i in range(len(ref_chars) - order + 1)
        )
        hyp_ngrams = Counter(
            hyp_chars[i : i + order] for i in range(len(hyp_chars) - order + 1)
        )
        ref_total = sum(ref_ngrams.values())
        hyp_total = sum(hyp_ngrams.values())

        if ref_total == 0 and hyp_total == 0:
            continue
        if ref_total == 0 or hyp_total == 0:
            f_scores.append(0.0)
            continue

        overlap = sum((ref_ngrams & hyp_ngrams).values())
        if overlap == 0:
            f_scores.append(0.0)
            continue

        precision = overlap / hyp_total
        recall = overlap / ref_total
        f_score = ((1.0 + beta_sq) * precision * recall) / (
            beta_sq * precision + recall
        )
        f_scores.append(f_score)

    if not f_scores:
        return 0.0
    return 100.0 * (sum(f_scores) / len(f_scores))


def compute_token_f1(reference: str, hypothesis: str) -> float:
    """Compute normalized word-level F1 score scaled from 0.0 to 100.0."""
    ref_tokens = _WORD_TOKEN_RE.findall(reference.casefold())
    hyp_tokens = _WORD_TOKEN_RE.findall(hypothesis.casefold())

    if not ref_tokens and not hyp_tokens:
        return 100.0 if reference.strip() == hypothesis.strip() else 0.0
    if not ref_tokens or not hyp_tokens:
        return 0.0

    common = sum((Counter(ref_tokens) & Counter(hyp_tokens)).values())
    if common == 0:
        return 0.0

    precision = common / len(hyp_tokens)
    recall = common / len(ref_tokens)
    return 100.0 * (2.0 * precision * recall) / (precision + recall)


def _trim_url(raw_url: str) -> str:
    url = raw_url.rstrip(".,;:!?")
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    return url


def extract_technical_tokens(text: str) -> set[str]:
    """Extract URLs, inline backtick code, CLI flags, placeholders, and identifiers."""
    if not text:
        return set()

    tokens: set[str] = set()
    remaining = text

    def _collect_backtick(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if inner:
            tokens.add(inner)
        return " "

    remaining = _BACKTICK_CODE_RE.sub(_collect_backtick, remaining)

    def _collect_url(match: re.Match[str]) -> str:
        raw = match.group(0)
        url = _trim_url(raw)
        if url:
            tokens.add(url)
        suffix = raw[len(url) :]
        return f" {suffix}"

    remaining = _URL_RE.sub(_collect_url, remaining)

    def _collect_simple(match: re.Match[str]) -> str:
        tokens.add(match.group(0))
        return " "

    remaining = _PLACEHOLDER_RE.sub(_collect_simple, remaining)
    remaining = _CLI_FLAG_RE.sub(_collect_simple, remaining)

    tokens.update(_CAMEL_CASE_RE.findall(remaining))
    tokens.update(_SNAKE_CASE_RE.findall(remaining))

    return tokens


def compute_technical_preservation(source: str, hypothesis: str) -> float:
    """Return ratio (0.0 to 1.0) of source technical tokens preserved in hypothesis."""
    source_tokens = extract_technical_tokens(source)
    if not source_tokens:
        return 1.0
    hypothesis_tokens = extract_technical_tokens(hypothesis)
    preserved = source_tokens & hypothesis_tokens
    return len(preserved) / len(source_tokens)


def compute_percentile(values: list[float], percentile: float) -> float:
    """Compute linear-interpolated percentile (0 to 100) for a sequence of floats."""
    if not values:
        return 0.0
    if percentile <= 0.0:
        return float(min(values))
    if percentile >= 100.0:
        return float(max(values))

    ordered = sorted(float(v) for v in values)
    pos = (len(ordered) - 1) * (percentile / 100.0)
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return ordered[int(pos)]
    weight = pos - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def has_prompt_leak(text: str) -> bool:
    """Return True when text contains internal prompt wrapper or rule markers."""
    if not text:
        return False
    lowered = text.lower()
    markers = _FALLBACK_PROMPT_LEAK_MARKERS
    try:
        _ensure_server_on_path()
        from app.services.translator_service import PROMPT_LEAK_MARKERS

        markers = PROMPT_LEAK_MARKERS
    except Exception:
        pass
    return any(marker.lower() in lowered for marker in markers)


def _strip_translate_prefix(user_content: str) -> str:
    if user_content.startswith("Terjemahkan:\n"):
        return user_content[len("Terjemahkan:\n") :]
    if user_content.startswith("Terjemahkan: "):
        return user_content[len("Terjemahkan: ") :]
    if user_content.startswith("Terjemahkan:"):
        return user_content[len("Terjemahkan:") :].lstrip("\n ")
    return user_content


def parse_eval_record(raw: dict[str, Any], index: int = 1) -> EvalRecord:
    """Parse either a ChatML ``messages`` item or a ``source``/``target`` dict."""
    record_id = str(raw.get("id") or f"eval-{index}")

    if "messages" in raw and isinstance(raw["messages"], list):
        user_msg: str | None = None
        assistant_msg: str | None = None
        for msg in raw["messages"]:
            if not isinstance(msg, dict):
                continue
            role = msg.get("role")
            content = msg.get("content")
            if not isinstance(content, str):
                continue
            if role == "user" and user_msg is None:
                user_msg = content
            elif role == "assistant" and assistant_msg is None:
                assistant_msg = content

        if user_msg is None or assistant_msg is None:
            raise ValueError(
                f"Record {record_id} missing user or assistant content in messages."
            )
        return EvalRecord(
            id=record_id,
            source=_strip_translate_prefix(user_msg),
            reference=assistant_msg,
        )

    source = (
        raw.get("source")
        if raw.get("source") is not None
        else raw.get("original_text", raw.get("input"))
    )
    reference = (
        raw.get("target")
        if raw.get("target") is not None
        else raw.get("reference", raw.get("translated_text", raw.get("output")))
    )
    if not isinstance(source, str) or not isinstance(reference, str):
        raise ValueError(f"Record {record_id} missing valid source/target strings.")

    expected_glossary_target = raw.get("expected_glossary_target")
    if expected_glossary_target is not None and not isinstance(expected_glossary_target, str):
        expected_glossary_target = None

    target_term = raw.get("target_term")
    if target_term is not None and not isinstance(target_term, str):
        target_term = None

    return EvalRecord(
        id=record_id,
        source=source,
        reference=reference,
        expected_glossary_target=expected_glossary_target,
        target_term=target_term,
    )


def resolve_dataset_path(dataset_path: str | Path) -> Path:
    """Resolve dataset path directly or relative to the repository root."""
    candidate = Path(dataset_path)
    if candidate.exists():
        return candidate
    if not candidate.is_absolute():
        repo_candidate = REPO_ROOT / candidate
        if repo_candidate.exists():
            return repo_candidate
    return candidate


def load_eval_dataset(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
) -> list[EvalRecord]:
    """Load evaluation records from JSONL (ChatML ``messages`` or ``source``/``target``)."""
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative")

    resolved = resolve_dataset_path(dataset_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {resolved}")

    if limit == 0:
        return []

    records: list[EvalRecord] = []
    with resolved.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            raw = json.loads(stripped)
            if not isinstance(raw, dict):
                raise ValueError(f"Line {line_no} in {resolved} is not a JSON object.")
            records.append(parse_eval_record(raw, index=len(records) + 1))
            if limit is not None and len(records) >= limit:
                break

    return records


def compute_target_term_accuracy(
    records: list[EvalRecord],
    item_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute target terminology accuracy and token/prompt regression count."""
    by_id = {str(item.get("id", "")): item for item in item_results}
    target_term_total = 0
    target_term_matched = 0

    for idx, rec in enumerate(records):
        item = by_id.get(rec.id)
        if item is None and idx < len(item_results):
            item = item_results[idx]
        if rec.target_term:
            target_term_total += 1
            hypothesis = str(item.get("hypothesis", "")) if item is not None else ""
            if rec.target_term in hypothesis:
                target_term_matched += 1

    token_regression_count = sum(
        1
        for item in item_results
        if float(item.get("technical_preservation", 1.0)) < 1.0
        or bool(item.get("prompt_leak", False))
    )
    accuracy_pct = (
        round((target_term_matched / target_term_total) * 100.0, 2)
        if target_term_total
        else 0.0
    )
    return {
        "target_term_total": target_term_total,
        "target_term_matched": target_term_matched,
        "target_term_accuracy_pct": accuracy_pct,
        "token_regression_count": token_regression_count,
    }


def _summarize_metrics(
    records: list[EvalRecord],
    item_results: list[dict[str, Any]],
) -> dict[str, Any]:
    total = len(records)
    if total == 0:
        return {
            "total_items": 0,
            "mean_chrf": 0.0,
            "mean_token_f1": 0.0,
            "mean_technical_preservation": 0.0,
            "mean_technical_preservation_with_tokens": 0.0,
            "technical_token_items": 0,
            "prompt_leak_count": 0,
            "target_term_total": 0,
            "target_term_matched": 0,
            "target_term_accuracy_pct": 0.0,
            "token_regression_count": 0,
        }

    chrf_values = [item["chrf"] for item in item_results]
    f1_values = [item["token_f1"] for item in item_results]
    tech_values = [item["technical_preservation"] for item in item_results]
    tech_with_tokens = [
        item["technical_preservation"]
        for item in item_results
        if item["technical_token_count"] > 0
    ]

    summary = {
        "total_items": total,
        "mean_chrf": round(sum(chrf_values) / total, 4),
        "mean_token_f1": round(sum(f1_values) / total, 4),
        "mean_technical_preservation": round(sum(tech_values) / total, 4),
        "mean_technical_preservation_with_tokens": round(
            sum(tech_with_tokens) / len(tech_with_tokens), 4
        )
        if tech_with_tokens
        else 1.0,
        "technical_token_items": len(tech_with_tokens),
        "prompt_leak_count": sum(1 for item in item_results if item["prompt_leak"]),
    }
    summary.update(compute_target_term_accuracy(records, item_results))
    return summary


def run_offline_eval(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    disable_glossary: bool = False,
) -> dict[str, Any]:
    """Run offline evaluation of golden references against QA and glossary rules."""
    _ensure_server_on_path()
    from app.services.glossary_service import GlossaryService
    from app.services.translator_service import (
        TranslatorService,
        UNCHANGED_RESULT_FEEDBACK,
    )
    from app.utils.language_detector import should_skip_translation

    resolved_path = resolve_dataset_path(dataset_path)
    records = load_eval_dataset(resolved_path, limit=limit)

    GlossaryService.reload()
    orig_glossary_descriptor = GlossaryService.__dict__["apply"]
    service = TranslatorService(model=model)

    item_results: list[dict[str, Any]] = []
    rejected_items: list[dict[str, Any]] = []
    glossary_changed_items: list[dict[str, Any]] = []

    qa_accepted_count = 0
    qa_unchanged_count = 0
    qa_rejected_count = 0
    glossary_changed_count = 0
    sanitize_changed_count = 0
    skip_translation_count = 0
    ref_tech_scores: list[float] = []

    try:
        if disable_glossary:
            setattr(GlossaryService, "apply", staticmethod(lambda text, *args, **kwargs: text))

        for rec in records:
            skip_source = should_skip_translation(rec.source)
            if skip_source:
                skip_translation_count += 1

            glossary_only = GlossaryService.apply(rec.reference, source_text=rec.source)
            if glossary_only != rec.reference:
                glossary_changed_count += 1
                glossary_changed_items.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "glossary_applied": glossary_only,
                    }
                )

            sanitized = service._sanitize_model_output(
                original_text=rec.source,
                translated_text=rec.reference,
            )
            if sanitized != rec.reference.strip():
                sanitize_changed_count += 1

            validated, feedback = service._run_qa_pipeline(rec.source, sanitized)

            if feedback is None and validated is not None:
                qa_status = "accepted"
                qa_accepted_count += 1
                hypothesis = validated
            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                qa_status = "unchanged"
                qa_unchanged_count += 1
                hypothesis = rec.source
            else:
                qa_status = "rejected"
                qa_rejected_count += 1
                hypothesis = rec.source
                rejected_items.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "feedback": feedback,
                    }
                )

            eval_ref = (
                rec.expected_glossary_target
                if rec.expected_glossary_target is not None
                else rec.reference
            )
            src_tech_tokens = extract_technical_tokens(rec.source)
            chrf = compute_chrf(eval_ref, hypothesis)
            token_f1 = compute_token_f1(eval_ref, hypothesis)
            tech_pres = compute_technical_preservation(rec.source, hypothesis)
            ref_tech_pres = compute_technical_preservation(rec.source, eval_ref)
            ref_tech_scores.append(ref_tech_pres)
            leak = has_prompt_leak(hypothesis)

            item_results.append(
                {
                    "id": rec.id,
                    "source": rec.source,
                    "reference": rec.reference,
                    "expected_glossary_target": rec.expected_glossary_target,
                    "target_term": rec.target_term,
                    "target_term_matched": bool(
                        rec.target_term and rec.target_term in hypothesis
                    )
                    if rec.target_term
                    else None,
                    "hypothesis": hypothesis,
                    "qa_status": qa_status,
                    "qa_feedback": feedback,
                    "glossary_changed": glossary_only != rec.reference,
                    "skipped_by_detector": skip_source,
                    "chrf": round(chrf, 4),
                    "token_f1": round(token_f1, 4),
                    "technical_token_count": len(src_tech_tokens),
                    "technical_preservation": round(tech_pres, 4),
                    "reference_technical_preservation": round(ref_tech_pres, 4),
                    "prompt_leak": leak,
                }
            )
    finally:
        setattr(GlossaryService, "apply", orig_glossary_descriptor)

    total = len(records)
    summary = _summarize_metrics(records, item_results)
    summary.update(
        {
            "mode": "offline",
            "dataset": str(resolved_path),
            "model": service.model,
            "glossary_enabled": not disable_glossary,
            "qa_accepted_count": qa_accepted_count,
            "qa_unchanged_count": qa_unchanged_count,
            "qa_rejected_count": qa_rejected_count,
            "qa_pass_rate": round(
                ((qa_accepted_count + qa_unchanged_count) / total) * 100.0, 2
            )
            if total
            else 0.0,
            "qa_rejection_rate": round((qa_rejected_count / total) * 100.0, 2)
            if total
            else 0.0,
            "glossary_changed_count": glossary_changed_count,
            "sanitize_changed_count": sanitize_changed_count,
            "skip_translation_count": skip_translation_count,
            "reference_technical_preservation": round(
                sum(ref_tech_scores) / total, 4
            )
            if total
            else 0.0,
            "rejected_items": rejected_items,
            "glossary_changed_items": glossary_changed_items,
            "items": item_results,
        }
    )
    return summary


_REPEAT_STAT_KEYS: tuple[str, ...] = (
    "total_elapsed_s",
    "latency_p50_ms",
    "latency_p95_ms",
    "per_item_latency_p50_ms",
    "per_item_latency_p95_ms",
    "segments_per_sec",
    "tokens_per_sec",
    "mean_chrf",
    "mean_token_f1",
    "mean_technical_preservation",
    "mean_technical_preservation_with_tokens",
    "fallback_rate",
    "final_failsafe_rate",
)


def query_nvidia_smi_vram() -> dict[str, float] | None:
    """Query total, used, and free GPU VRAM (MiB) via nvidia-smi."""
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.total,memory.used,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=3.0,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    for line in proc.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            total_mb = float(parts[0])
            used_mb = float(parts[1])
            free_mb = float(parts[2])
        except ValueError:
            continue
        if total_mb > 0:
            return {
                "total_mb": round(total_mb, 1),
                "used_mb": round(used_mb, 1),
                "free_mb": round(free_mb, 1),
            }
    return None


def query_ollama_process_vram_mb() -> float | None:
    """Query Windows WDDM Dedicated GPU Memory (MiB) used by Ollama processes."""
    if sys.platform != "win32":
        return None
    ps_cmd = (
        "$pids = @(Get-Process -ErrorAction SilentlyContinue | "
        "Where-Object { $_.ProcessName -match '^(ollama|llama-server)' } | "
        "Select-Object -ExpandProperty Id); "
        "if ($pids.Count -eq 0) { exit 0 }; "
        "$samples = (Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' "
        "-ErrorAction SilentlyContinue).CounterSamples; "
        "$sum = 0.0; "
        "foreach ($s in $samples) { "
        "if ($s.InstanceName -match '^pid_(\\d+)_' -and ($pids -contains [int]$Matches[1])) { "
        "$sum += [double]$s.CookedValue } }; "
        "if ($sum -gt 0) { [math]::Round($sum / 1MB, 1) }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=5.0,
        )
    except Exception:
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    last_line = proc.stdout.strip().splitlines()[-1].strip().replace(",", ".")
    try:
        val = float(last_line)
    except ValueError:
        return None
    return round(val, 1) if val > 0 else None


class _VramMonitor:
    """Background 1 Hz nvidia-smi sampler with zero impact on inference timings."""

    def __init__(self, interval_s: float = 1.0) -> None:
        self.interval_s = interval_s
        self._stop_event = threading.Event()
        self._samples: list[float] = []
        self._total_mb: float | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _record_sample(self) -> None:
        info = query_nvidia_smi_vram()
        if not info:
            return
        with self._lock:
            self._samples.append(info["used_mb"])
            if self._total_mb is None:
                self._total_mb = info["total_mb"]

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval_s):
            self._record_sample()

    def start(self) -> None:
        self._record_sample()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> dict[str, float | int | None]:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._record_sample()
        with self._lock:
            samples = list(self._samples)
            total_mb = self._total_mb
        if not samples:
            return {
                "total_mb": total_mb,
                "mean_mb": None,
                "peak_mb": None,
                "sample_count": 0,
            }
        return {
            "total_mb": total_mb,
            "mean_mb": round(sum(samples) / len(samples), 1),
            "peak_mb": round(max(samples), 1),
            "sample_count": len(samples),
        }


def _compute_repeated_stats(
    run_summaries: list[dict[str, Any]],
) -> dict[str, dict[str, float]]:
    """Compute mean, sample SD, population SD, min, and max across repeated runs."""
    stats: dict[str, dict[str, float]] = {}
    for key in _REPEAT_STAT_KEYS:
        vals = [float(run[key]) for run in run_summaries if key in run]
        if not vals:
            continue
        mean_val = statistics.mean(vals)
        sample_sd = statistics.stdev(vals) if len(vals) >= 2 else 0.0
        pop_sd = statistics.pstdev(vals)
        stats[key] = {
            "mean": round(mean_val, 4),
            "sd": round(sample_sd, 4),
            "population_sd": round(pop_sd, 4),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
        }
    return stats


async def run_live_eval_async(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    batch_size: int = 10,
    use_cache: bool = False,
    disable_qa_glossary: bool = False,
    temperature: float | None = None,
    top_p: float | None = None,
    warmup_batches: int = 0,
    repeats: int = 1,
    keep_xml_unescape: bool = False,
    qa_mode: str = "mask",
    disable_glossary: bool = False,
    shuffle_seed: int | None = None,
) -> dict[str, Any]:
    """Run live evaluation via TranslatorService against local Ollama."""
    _ensure_server_on_path()
    from app.clients.ollama_client import OllamaClient
    from app.core.config import settings
    from app.schemas.translate import OllamaOptionsPayload, TranslateItem
    from app.services import cache_service as cache_module
    from app.services import translator_service as ts_module
    from app.services.cache_service import TranslationCacheService
    from app.services.glossary_service import GlossaryService
    from app.services.model_service import get_active_model
    from app.services.translator_service import (
        TranslatorService,
        UNCHANGED_RESULT_FEEDBACK,
    )

    if batch_size < 1 or batch_size > settings.MAX_BATCH_ITEMS:
        raise ValueError(
            f"batch_size must be between 1 and {settings.MAX_BATCH_ITEMS}"
        )
    if warmup_batches < 0:
        raise ValueError("warmup_batches must be >= 0")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")

    normalized_qa_mode = qa_mode.strip().lower()
    if normalized_qa_mode not in ("off", "base", "mask"):
        raise ValueError("qa_mode must be one of: off, base, mask")
    if disable_qa_glossary:
        normalized_qa_mode = "off"

    qa_active = normalized_qa_mode != "off"
    glossary_active = qa_active and not disable_glossary

    options = (
        OllamaOptionsPayload(temperature=temperature, top_p=top_p)
        if (temperature is not None or top_p is not None)
        else None
    )

    resolved_path = resolve_dataset_path(dataset_path)
    records = load_eval_dataset(resolved_path, limit=limit)
    active_model = model or get_active_model()

    GlossaryService.reload()
    original_db_path = cache_module._DB_PATH
    temp_dir: tempfile.TemporaryDirectory[str] | None = None

    await TranslationCacheService.close()
    if not use_cache:
        temp_dir = tempfile.TemporaryDirectory(prefix="mars_eval_cache_")
        cache_module._DB_PATH = Path(temp_dir.name) / "eval_cache.db"

    await TranslationCacheService.initialize()

    orig_glossary_descriptor = GlossaryService.__dict__["apply"]
    orig_glossary_apply = GlossaryService.apply
    orig_restore_spans = ts_module._restore_inline_code_spans
    orig_norm_spacing = ts_module._normalize_code_spacing
    orig_mask_code = ts_module._mask_inline_code

    try:
        if normalized_qa_mode == "base":
            ts_module._restore_inline_code_spans = (  # type: ignore[assignment]
                lambda original_text, translated_text: translated_text
            )
            ts_module._normalize_code_spacing = (  # type: ignore[assignment]
                lambda code: code.strip()
            )
            ts_module._mask_inline_code = (  # type: ignore[assignment]
                lambda text: (text, {})
            )

        service = TranslatorService(model=active_model)
        qa_events_by_source: dict[str, list[str | None]] = {}
        glossary_changed_by_source: dict[str, bool] = {}
        fallback_calls = 0
        total_eval_tokens = 0
        total_eval_duration_ns = 0
        ollama_generate_calls = 0
        initial_qa_rejected_count = 0
        glossary_changed_count = 0

        orig_qa = service._run_qa_pipeline
        orig_sanitize = service._sanitize_model_output
        orig_individual = service._translate_items_individually
        orig_generate = service.ollama_client.generate

        def tracked_qa(
            original_text: str,
            translated_text: str | None,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[str | None, str | None]:
            last_glossary_changed = False

            def tracked_glossary_apply(text: str, *g_args: Any, **g_kwargs: Any) -> str:
                nonlocal last_glossary_changed
                if not glossary_active:
                    return text
                result = orig_glossary_apply(text, *g_args, **g_kwargs)
                if result != text:
                    last_glossary_changed = True
                return result

            setattr(GlossaryService, "apply", staticmethod(tracked_glossary_apply))
            try:
                validated, feedback = orig_qa(original_text, translated_text, *args, **kwargs)
            finally:
                setattr(GlossaryService, "apply", orig_glossary_descriptor)

            qa_events_by_source.setdefault(original_text, []).append(feedback)
            if feedback is None and validated is not None:
                glossary_changed_by_source[original_text] = last_glossary_changed
            return validated, feedback

        def raw_sanitize(original_text: str, translated_text: str) -> str | None:
            cleaned = (translated_text or "").strip()
            if not cleaned:
                return None
            if keep_xml_unescape:
                if "<" in original_text:
                    cleaned = cleaned.replace("&lt;", "<")
                if ">" in original_text:
                    cleaned = cleaned.replace("&gt;", ">")
                if "&" in original_text:
                    cleaned = cleaned.replace("&amp;", "&")
            return cleaned or None

        def raw_qa_passthrough(
            original_text: str,
            translated_text: str | None,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[str | None, str | None]:
            candidate = (translated_text or "").strip() or None
            qa_events_by_source.setdefault(original_text, []).append(None)
            return candidate, None

        async def tracked_individual(
            items: list[TranslateItem],
            mode: str,
            options: Any = None,
        ) -> dict[str, str]:
            nonlocal fallback_calls
            fallback_calls += 1
            return await orig_individual(items=items, mode=mode, options=options)

        async def tracked_generate(*args: Any, **kwargs: Any) -> str:
            nonlocal total_eval_tokens, total_eval_duration_ns, ollama_generate_calls
            result = await orig_generate(*args, **kwargs)
            ollama_generate_calls += 1
            stats = getattr(service.ollama_client, "last_generate_stats", None)
            if isinstance(stats, dict):
                ev_cnt = stats.get("eval_count")
                ev_dur = stats.get("eval_duration_ns")
                if isinstance(ev_cnt, int) and ev_cnt > 0:
                    total_eval_tokens += ev_cnt
                if isinstance(ev_dur, int) and ev_dur > 0:
                    total_eval_duration_ns += ev_dur
            return result

        if not qa_active:
            service._sanitize_model_output = raw_sanitize  # type: ignore[method-assign]
            service._run_qa_pipeline = raw_qa_passthrough  # type: ignore[method-assign]
        else:
            service._run_qa_pipeline = tracked_qa  # type: ignore[method-assign]
        service._translate_items_individually = tracked_individual  # type: ignore[method-assign]
        service.ollama_client.generate = tracked_generate  # type: ignore[method-assign]

        async def _reset_eval_state() -> None:
            nonlocal fallback_calls, total_eval_tokens, total_eval_duration_ns
            nonlocal ollama_generate_calls, initial_qa_rejected_count, glossary_changed_count
            qa_events_by_source.clear()
            glossary_changed_by_source.clear()
            fallback_calls = 0
            total_eval_tokens = 0
            total_eval_duration_ns = 0
            ollama_generate_calls = 0
            initial_qa_rejected_count = 0
            glossary_changed_count = 0
            if not use_cache:
                await service.cache.clear()

        pre_gpu_info: dict[str, Any] = {}
        try:
            raw_pre = await service.ollama_client.get_model_gpu_info(service.model)
            if isinstance(raw_pre, dict):
                pre_gpu_info = raw_pre
        except Exception:
            pass
        model_preloaded = bool(pre_gpu_info.get("on_gpu", False))
        baseline_smi = query_nvidia_smi_vram()
        baseline_vram_mb = baseline_smi["used_mb"] if baseline_smi else None

        if warmup_batches > 0 and records:
            for w_idx in range(warmup_batches):
                if w_idx > 0 and not use_cache:
                    await service.cache.clear()
                warmup_records = [
                    records[j % len(records)] for j in range(batch_size)
                ]
                warmup_items = [
                    TranslateItem(id=f"__warmup_{w_idx}_{j}_{rec.id}", text=rec.source)
                    for j, rec in enumerate(warmup_records)
                ]
                await service.translate_batch(
                    warmup_items, mode="translate", options=options
                )
            await _reset_eval_state()

        run_summaries: list[dict[str, Any]] = []
        final_summary: dict[str, Any] = {}

        for repeat_idx in range(repeats):
            if repeat_idx > 0:
                await _reset_eval_state()

            run_seed = shuffle_seed + repeat_idx if shuffle_seed is not None else None
            run_records = list(records)
            if run_seed is not None:
                random.Random(run_seed).shuffle(run_records)

            request_latencies_ms: list[float] = []
            per_item_latencies_ms: list[float] = []
            per_item_latency_by_id: dict[str, float] = {}
            translations: dict[str, str] = {}
            vram_monitor = _VramMonitor(interval_s=1.0)
            vram_monitor.start()
            eval_start = time.perf_counter()

            try:
                for start in range(0, len(run_records), batch_size):
                    batch_records = run_records[start : start + batch_size]
                    batch_items = [
                        TranslateItem(id=rec.id, text=rec.source) for rec in batch_records
                    ]
                    t0 = time.perf_counter()
                    batch_output = await service.translate_batch(
                        batch_items, mode="translate", options=options
                    )
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    request_latencies_ms.append(elapsed_ms)
                    amortized_ms = elapsed_ms / len(batch_records)
                    per_item_latencies_ms.extend([amortized_ms] * len(batch_records))
                    for rec in batch_records:
                        per_item_latency_by_id[rec.id] = amortized_ms
                    translations.update(batch_output)

                total_elapsed_s = time.perf_counter() - eval_start
            finally:
                vram_stats = vram_monitor.stop()

            gpu_info: dict[str, int | bool | None] = {
                "on_gpu": False,
                "size_bytes": None,
                "vram_bytes": None,
                "gpu_percent": 0,
            }
            try:
                raw_gpu = await service.ollama_client.get_model_gpu_info(service.model)
                if isinstance(raw_gpu, dict) and "on_gpu" in raw_gpu:
                    gpu_info = raw_gpu
            except Exception:
                pass

            ollama_proc_vram_mb = query_ollama_process_vram_mb()

            vram_bytes = gpu_info.get("vram_bytes")
            vram_mb = (
                round(vram_bytes / (1024 * 1024), 1)
                if isinstance(vram_bytes, int) and vram_bytes > 0
                else None
            )
            gpu_vram_total_mb = vram_stats.get("total_mb") or (
                baseline_smi["total_mb"] if baseline_smi else None
            )
            nvidia_vram_mean_mb = vram_stats.get("mean_mb")
            nvidia_vram_peak_mb = vram_stats.get("peak_mb")
            nvidia_vram_delta_peak_mb = (
                round(max(0.0, float(nvidia_vram_peak_mb) - float(baseline_vram_mb)), 1)
                if (
                    not model_preloaded
                    and nvidia_vram_peak_mb is not None
                    and baseline_vram_mb is not None
                )
                else None
            )
            gpu_vram_util_mean_pct = (
                round((float(nvidia_vram_mean_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (nvidia_vram_mean_mb is not None and gpu_vram_total_mb)
                else None
            )
            gpu_vram_util_peak_pct = (
                round((float(nvidia_vram_peak_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (nvidia_vram_peak_mb is not None and gpu_vram_total_mb)
                else None
            )
            ollama_process_vram_pct = (
                round((float(ollama_proc_vram_mb) / float(gpu_vram_total_mb)) * 100.0, 1)
                if (ollama_proc_vram_mb is not None and gpu_vram_total_mb)
                else None
            )
            total_eval_duration_s = (
                total_eval_duration_ns / 1_000_000_000
                if total_eval_duration_ns > 0
                else 0.0
            )
            tokens_per_sec = (
                round(total_eval_tokens / total_eval_duration_s, 2)
                if total_eval_duration_s > 0
                else 0.0
            )

            item_results: list[dict[str, Any]] = []
            rejected_items: list[dict[str, Any]] = []
            qa_accepted_count = 0
            qa_unchanged_count = 0
            qa_rejected_count = 0

            for rec in records:
                hypothesis = translations.get(rec.id, rec.source)
                events = qa_events_by_source.get(rec.source, [])
                first_feedback = events[0] if events else None
                last_feedback = events[-1] if events else None

                if (
                    first_feedback is not None
                    and first_feedback != UNCHANGED_RESULT_FEEDBACK
                ):
                    initial_qa_rejected_count += 1

                glossary_changed = False
                if not events:
                    qa_status = "skipped_or_cached"
                elif last_feedback is None:
                    qa_status = "accepted"
                    qa_accepted_count += 1
                    glossary_changed = bool(
                        glossary_changed_by_source.get(rec.source, False)
                    )
                    if glossary_changed:
                        glossary_changed_count += 1
                elif last_feedback == UNCHANGED_RESULT_FEEDBACK:
                    qa_status = "unchanged"
                    qa_unchanged_count += 1
                else:
                    qa_status = "rejected"
                    qa_rejected_count += 1
                    rejected_items.append(
                        {
                            "id": rec.id,
                            "source": rec.source,
                            "reference": rec.reference,
                            "hypothesis": hypothesis,
                            "feedback": last_feedback,
                        }
                    )

                eval_ref = (
                    rec.expected_glossary_target
                    if rec.expected_glossary_target is not None
                    else rec.reference
                )
                src_tech_tokens = extract_technical_tokens(rec.source)
                chrf = compute_chrf(eval_ref, hypothesis)
                token_f1 = compute_token_f1(eval_ref, hypothesis)
                tech_pres = compute_technical_preservation(rec.source, hypothesis)
                leak = has_prompt_leak(hypothesis)

                item_results.append(
                    {
                        "id": rec.id,
                        "source": rec.source,
                        "reference": rec.reference,
                        "expected_glossary_target": rec.expected_glossary_target,
                        "target_term": rec.target_term,
                        "target_term_matched": bool(
                            rec.target_term and rec.target_term in hypothesis
                        )
                        if rec.target_term
                        else None,
                        "hypothesis": hypothesis,
                        "qa_status": qa_status,
                        "qa_feedback": last_feedback,
                        "glossary_changed": glossary_changed,
                        "latency_ms": round(per_item_latency_by_id[rec.id], 2),
                        "chrf": round(chrf, 4),
                        "token_f1": round(token_f1, 4),
                        "technical_token_count": len(src_tech_tokens),
                        "technical_preservation": round(tech_pres, 4),
                        "prompt_leak": leak,
                    }
                )

            total = len(records)
            batch_count = len(request_latencies_ms)
            final_failsafe_rate = (
                round((qa_rejected_count / total) * 100.0, 2) if total else 0.0
            )
            initial_qa_rejection_rate = (
                round((initial_qa_rejected_count / total) * 100.0, 2) if total else 0.0
            )
            summary = _summarize_metrics(records, item_results)
            summary.update(
                {
                    "mode": "live",
                    "dataset": str(resolved_path),
                    "model": service.model,
                    "qa_mode": normalized_qa_mode,
                    "qa_glossary_enabled": qa_active,
                    "glossary_enabled": glossary_active,
                    "keep_xml_unescape": bool(keep_xml_unescape),
                    "temperature": temperature,
                    "top_p": top_p,
                    "warmup_batches": warmup_batches,
                    "repeats": repeats,
                    "shuffle_seed": shuffle_seed,
                    "batch_size": batch_size,
                    "batch_count": batch_count,
                    "total_elapsed_s": round(total_elapsed_s, 3),
                    "segments_per_sec": round(total / total_elapsed_s, 3)
                    if total_elapsed_s > 0
                    else 0.0,
                    "total_eval_tokens": total_eval_tokens,
                    "total_eval_duration_s": round(total_eval_duration_s, 3),
                    "tokens_per_sec": tokens_per_sec,
                    "ollama_generate_calls": ollama_generate_calls,
                    "gpu_on_gpu": bool(gpu_info.get("on_gpu", False)),
                    "gpu_size_bytes": gpu_info.get("size_bytes"),
                    "gpu_vram_bytes": vram_bytes,
                    "gpu_vram_mb": vram_mb,
                    "gpu_percent": gpu_info.get("gpu_percent", 0),
                    "gpu_vram_total_mb": gpu_vram_total_mb,
                    "nvidia_vram_baseline_mb": baseline_vram_mb,
                    "nvidia_vram_mean_mb": nvidia_vram_mean_mb,
                    "nvidia_vram_peak_mb": nvidia_vram_peak_mb,
                    "nvidia_vram_delta_peak_mb": nvidia_vram_delta_peak_mb,
                    "gpu_vram_util_mean_pct": gpu_vram_util_mean_pct,
                    "gpu_vram_util_peak_pct": gpu_vram_util_peak_pct,
                    "ollama_process_vram_mb": ollama_proc_vram_mb,
                    "ollama_process_vram_pct": ollama_process_vram_pct,
                    "vram_model_preloaded": model_preloaded,
                    "latency_p50_ms": round(
                        compute_percentile(request_latencies_ms, 50.0), 2
                    ),
                    "latency_p95_ms": round(
                        compute_percentile(request_latencies_ms, 95.0), 2
                    ),
                    "per_item_latency_p50_ms": round(
                        compute_percentile(per_item_latencies_ms, 50.0), 2
                    ),
                    "per_item_latency_p95_ms": round(
                        compute_percentile(per_item_latencies_ms, 95.0), 2
                    ),
                    "qa_accepted_count": qa_accepted_count,
                    "qa_unchanged_count": qa_unchanged_count,
                    "initial_qa_rejected_count": initial_qa_rejected_count,
                    "initial_qa_rejection_rate": initial_qa_rejection_rate,
                    "qa_rejected_count": qa_rejected_count,
                    "qa_rejection_rate": final_failsafe_rate,
                    "final_failsafe_count": qa_rejected_count,
                    "final_failsafe_rate": final_failsafe_rate,
                    "glossary_changed_count": glossary_changed_count,
                    "fallback_calls": fallback_calls,
                    "fallback_rate": round((fallback_calls / batch_count) * 100.0, 2)
                    if batch_count
                    else 0.0,
                    "rejected_items": rejected_items,
                    "items": item_results,
                }
            )
            final_summary = summary
            run_summaries.append(
                {
                    "run_index": repeat_idx + 1,
                    "shuffle_seed": run_seed,
                    "order_first5_ids": [r.id for r in run_records[:5]],
                    "total_elapsed_s": summary["total_elapsed_s"],
                    "latency_p50_ms": summary["latency_p50_ms"],
                    "latency_p95_ms": summary["latency_p95_ms"],
                    "per_item_latency_p50_ms": summary["per_item_latency_p50_ms"],
                    "per_item_latency_p95_ms": summary["per_item_latency_p95_ms"],
                    "segments_per_sec": summary["segments_per_sec"],
                    "tokens_per_sec": summary["tokens_per_sec"],
                    "mean_chrf": summary["mean_chrf"],
                    "mean_token_f1": summary["mean_token_f1"],
                    "mean_technical_preservation": summary["mean_technical_preservation"],
                    "mean_technical_preservation_with_tokens": summary[
                        "mean_technical_preservation_with_tokens"
                    ],
                    "initial_qa_rejected_count": initial_qa_rejected_count,
                    "initial_qa_rejection_rate": initial_qa_rejection_rate,
                    "qa_rejected_count": qa_rejected_count,
                    "final_failsafe_count": qa_rejected_count,
                    "final_failsafe_rate": final_failsafe_rate,
                    "fallback_calls": fallback_calls,
                    "fallback_rate": summary["fallback_rate"],
                    "glossary_changed_count": glossary_changed_count,
                    "total_eval_tokens": total_eval_tokens,
                    "nvidia_vram_mean_mb": nvidia_vram_mean_mb,
                    "nvidia_vram_peak_mb": nvidia_vram_peak_mb,
                    "ollama_process_vram_mb": ollama_proc_vram_mb,
                    "gpu_vram_util_peak_pct": gpu_vram_util_peak_pct,
                }
            )

        if repeats > 1:
            final_summary["repeats"] = repeats
            final_summary["run_summaries"] = run_summaries
            final_summary["repeated_stats"] = _compute_repeated_stats(run_summaries)

        return final_summary
    finally:
        setattr(GlossaryService, "apply", orig_glossary_descriptor)
        ts_module._restore_inline_code_spans = orig_restore_spans
        ts_module._normalize_code_spacing = orig_norm_spacing
        ts_module._mask_inline_code = orig_mask_code
        if "service" in locals():
            service._run_qa_pipeline = orig_qa  # type: ignore[method-assign]
            service._sanitize_model_output = orig_sanitize  # type: ignore[method-assign]
            service._translate_items_individually = orig_individual  # type: ignore[method-assign]
            service.ollama_client.generate = orig_generate  # type: ignore[method-assign]
        await TranslationCacheService.close()
        await OllamaClient.close()
        cache_module._DB_PATH = original_db_path
        if temp_dir is not None:
            temp_dir.cleanup()


def run_live_eval(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    batch_size: int = 10,
    use_cache: bool = False,
    disable_qa_glossary: bool = False,
    temperature: float | None = None,
    top_p: float | None = None,
    warmup_batches: int = 0,
    repeats: int = 1,
    keep_xml_unescape: bool = False,
    qa_mode: str = "mask",
    disable_glossary: bool = False,
    shuffle_seed: int | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper for ``run_live_eval_async``."""
    return asyncio.run(
        run_live_eval_async(
            dataset_path=dataset_path,
            limit=limit,
            model=model,
            batch_size=batch_size,
            use_cache=use_cache,
            disable_qa_glossary=disable_qa_glossary,
            temperature=temperature,
            top_p=top_p,
            warmup_batches=warmup_batches,
            repeats=repeats,
            keep_xml_unescape=keep_xml_unescape,
            qa_mode=qa_mode,
            disable_glossary=disable_glossary,
            shuffle_seed=shuffle_seed,
        )
    )


def format_eval_summary(report: dict[str, Any]) -> str:
    """Format a human-readable evaluation summary for CLI output."""
    mode = report["mode"]
    lines = [
        f"=== Mars Web Translator AI Eval ({mode.upper()}) ===",
        f"Dataset                  : {report['dataset']}",
        f"Model                    : {report['model']}",
        f"Total items              : {report['total_items']}",
        f"Mean chrF                : {report['mean_chrf']:.2f}",
        f"Mean Token F1            : {report['mean_token_f1']:.2f}",
        f"Tech preservation (all)  : {report['mean_technical_preservation']:.4f}",
        (
            "Tech preservation (toks) : "
            f"{report['mean_technical_preservation_with_tokens']:.4f} "
            f"({report['technical_token_items']} items)"
        ),
        f"Prompt leaks             : {report['prompt_leak_count']}",
        f"QA accepted              : {report['qa_accepted_count']}",
        f"QA unchanged             : {report['qa_unchanged_count']}",
    ]

    if report.get("target_term_total", 0) > 0:
        lines.append(
            "Target term accuracy     : "
            f"{report['target_term_matched']}/{report['target_term_total']} "
            f"({report['target_term_accuracy_pct']:.2f}%)"
        )
    lines.append(f"Token regressions        : {report.get('token_regression_count', 0)}")

    if mode == "offline":
        lines.extend(
            [
                f"QA rejected              : {report['qa_rejected_count']} ({report['qa_rejection_rate']:.2f}%)",
                f"QA pass rate             : {report['qa_pass_rate']:.2f}%",
                f"Glossary enabled         : {report.get('glossary_enabled', True)}",
                f"Glossary changed         : {report['glossary_changed_count']}",
                f"Sanitize changed         : {report['sanitize_changed_count']}",
                f"Source skipped as ID     : {report['skip_translation_count']}",
            ]
        )
    else:
        qa_mode_val = report.get(
            "qa_mode", "mask" if report.get("qa_glossary_enabled", True) else "off"
        )
        qa_mode = f"{qa_mode_val.upper()}" if report.get("qa_glossary_enabled", True) else "OFF (raw)"
        if not report.get("qa_glossary_enabled", True) and report.get(
            "keep_xml_unescape", False
        ):
            qa_mode += " + keep_xml_unescape"
        vram_mb = report.get("gpu_vram_mb")
        gpu_pct = report.get("gpu_percent", 0)
        vram_str = (
            f"{vram_mb:.1f} MiB ({gpu_pct}% layer offload GPU)"
            if vram_mb is not None
            else "N/A"
        )
        init_rej = report.get("initial_qa_rejected_count", 0)
        init_rej_rate = report.get("initial_qa_rejection_rate", 0.0)
        final_fs = report.get("final_failsafe_count", report.get("qa_rejected_count", 0))
        final_fs_rate = report.get(
            "final_failsafe_rate", report.get("qa_rejection_rate", 0.0)
        )
        glossary_hits = report.get("glossary_changed_count", 0)
        lines.extend(
            [
                f"Initial QA rejects       : {init_rej} ({init_rej_rate:.2f}%)",
                f"Final fail-safe          : {final_fs} ({final_fs_rate:.2f}%)",
                f"Glossary enabled / hits  : {report.get('glossary_enabled', True)} / {glossary_hits}",
                f"QA Mode                  : {qa_mode}",
                f"Temperature / Top-p      : {report.get('temperature')} / {report.get('top_p')}",
                f"Warmup batches           : {report.get('warmup_batches', 0)}",
            ]
        )
        if report.get("shuffle_seed") is not None:
            lines.append(f"Shuffle seed             : {report['shuffle_seed']}")
        lines.extend(
            [
                f"Batch size / count       : {report['batch_size']} / {report['batch_count']}",
                f"Total elapsed            : {report['total_elapsed_s']:.2f}s",
                f"Throughput               : {report.get('segments_per_sec', 0.0):.2f} seg/s | {report.get('tokens_per_sec', 0.0):.1f} tok/s",
                f"Ollama VRAM (size_vram)  : {vram_str}",
            ]
        )
        proc_vram = report.get("ollama_process_vram_mb")
        total_vram = report.get("gpu_vram_total_mb")
        if proc_vram is not None:
            proc_pct = report.get("ollama_process_vram_pct")
            if total_vram and proc_pct is not None:
                lines.append(
                    f"Ollama Process VRAM      : {proc_vram:.1f} MiB / {total_vram:.1f} MiB ({proc_pct:.1f}% total VRAM)"
                )
            else:
                lines.append(f"Ollama Process VRAM      : {proc_vram:.1f} MiB")
        nv_peak = report.get("nvidia_vram_peak_mb")
        nv_mean = report.get("nvidia_vram_mean_mb")
        if nv_peak is not None:
            peak_pct = report.get("gpu_vram_util_peak_pct")
            base_mb = report.get("nvidia_vram_baseline_mb")
            mean_str = f"{nv_mean:.1f}" if nv_mean is not None else "N/A"
            tot_str = f" / {total_vram:.1f} MiB" if total_vram else " MiB"
            pct_str = f"{peak_pct:.1f}% VRAM" if peak_pct is not None else "N/A"
            base_str = f"; baseline {base_mb:.1f} MiB" if base_mb is not None else ""
            lines.append(
                f"GPU Total VRAM (nv-smi)  : avg {mean_str} MiB | peak {nv_peak:.1f}{tot_str} ({pct_str}{base_str})"
            )
        lines.extend(
            [
                f"Request latency p50/p95  : {report['latency_p50_ms']:.1f}ms / {report['latency_p95_ms']:.1f}ms",
                (
                    "Per-item latency p50/p95 : "
                    f"{report['per_item_latency_p50_ms']:.1f}ms / "
                    f"{report['per_item_latency_p95_ms']:.1f}ms"
                ),
                f"Batch fallback calls     : {report['fallback_calls']} ({report['fallback_rate']:.2f}%)",
            ]
        )
        repeated_stats = report.get("repeated_stats")
        if report.get("repeats", 1) > 1 and isinstance(repeated_stats, dict):
            lines.append(f"Repeated runs (n={report['repeats']}) mean ± SD:")
            for metric_label, key, unit in (
                ("Total elapsed", "total_elapsed_s", "s"),
                ("Batch p50", "latency_p50_ms", "ms"),
                ("Batch p95", "latency_p95_ms", "ms"),
                ("Item p50", "per_item_latency_p50_ms", "ms"),
                ("Item p95", "per_item_latency_p95_ms", "ms"),
                ("Throughput seg/s", "segments_per_sec", "seg/s"),
                ("Throughput tok/s", "tokens_per_sec", "tok/s"),
                ("Mean chrF", "mean_chrf", ""),
                ("Mean Token F1", "mean_token_f1", ""),
            ):
                stat = repeated_stats.get(key)
                if stat:
                    suffix = f" {unit}" if unit else ""
                    lines.append(
                        f"  - {metric_label:<18}: {stat['mean']:.2f} ± {stat['sd']:.2f}{suffix}"
                    )

    rejected = report.get("rejected_items", [])
    if rejected:
        lines.append("")
        lines.append(f"Rejected items ({len(rejected)}):")
        for item in rejected[:10]:
            lines.append(
                f"  - [{item['id']}] {item['feedback']} | src={item['source']!r} | ref={item['reference']!r}"
            )
        if len(rejected) > 10:
            lines.append(f"  ... and {len(rejected) - 10} more")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run offline or live evaluation against the Mars Web Translator golden dataset."
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--offline",
        action="store_true",
        help="Validate reference translations against backend QA pipeline and glossary.",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Translate dataset items via TranslatorService against local Ollama.",
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help="Path to JSONL evaluation dataset (default: dataset/eval/eval.jsonl).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of dataset items to evaluate.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path to save full JSON evaluation report.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional Ollama model name override.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10,
        help="Batch size per translate_batch call in --live mode (default: 10).",
    )
    parser.add_argument(
        "--use-cache",
        action="store_true",
        help="Reuse production SQLite cache during --live evaluation (disabled by default).",
    )
    parser.add_argument(
        "--no-qa-glossary",
        action="store_true",
        help="Disable sanitization, QA pipeline, and glossary rewrites in --live mode (maps to --qa-mode off).",
    )
    parser.add_argument(
        "--qa-mode",
        choices=("off", "base", "mask"),
        default="mask",
        help="QA pipeline mode in --live mode: off, base (no operator spacing/code masking), or mask (full QA-Mask).",
    )
    parser.add_argument(
        "--no-glossary",
        action="store_true",
        help="Skip GlossaryService.apply in --offline or --live mode while keeping QA active (G-Off).",
    )
    parser.add_argument(
        "--keep-xml-unescape",
        action="store_true",
        help="When combined with --no-qa-glossary, selectively unescape &lt;/&gt;/&amp; when <, >, & appear in source.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Optional Ollama sampling temperature override in --live mode (e.g., 0.0).",
    )
    parser.add_argument(
        "--top-p",
        type=float,
        default=None,
        help="Optional Ollama nucleus sampling top-p override in --live mode.",
    )
    parser.add_argument(
        "--warmup-batches",
        type=int,
        default=0,
        help="Number of untimed warm-up batches before timed --live measurement (default: 0).",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="Number of independent timed --live passes to run and aggregate (default: 1).",
    )
    parser.add_argument(
        "--shuffle-seed",
        type=int,
        default=None,
        help="Optional PRNG base seed for per-repeat record shuffling in --live mode (uses seed + repeat_idx).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any QA rejections occur.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.offline:
        report = run_offline_eval(
            dataset_path=args.dataset,
            limit=args.limit,
            model=args.model,
            disable_glossary=args.no_glossary,
        )
    else:
        report = run_live_eval(
            dataset_path=args.dataset,
            limit=args.limit,
            model=args.model,
            batch_size=args.batch_size,
            use_cache=args.use_cache,
            disable_qa_glossary=args.no_qa_glossary,
            temperature=args.temperature,
            top_p=args.top_p,
            warmup_batches=args.warmup_batches,
            repeats=args.repeats,
            keep_xml_unescape=args.keep_xml_unescape,
            qa_mode=args.qa_mode,
            disable_glossary=args.no_glossary,
            shuffle_seed=args.shuffle_seed,
        )

    print(format_eval_summary(report))

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nReport written to {output_path}")

    if args.strict and report.get("qa_rejected_count", 0) > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
