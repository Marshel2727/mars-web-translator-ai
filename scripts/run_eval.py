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
import re
import sys
import tempfile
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

    return EvalRecord(id=record_id, source=source, reference=reference)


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
        }

    chrf_values = [item["chrf"] for item in item_results]
    f1_values = [item["token_f1"] for item in item_results]
    tech_values = [item["technical_preservation"] for item in item_results]
    tech_with_tokens = [
        item["technical_preservation"]
        for item in item_results
        if item["technical_token_count"] > 0
    ]

    return {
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


def run_offline_eval(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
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

    for rec in records:
        skip_source = should_skip_translation(rec.source)
        if skip_source:
            skip_translation_count += 1

        glossary_only = GlossaryService.apply(rec.reference)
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

        src_tech_tokens = extract_technical_tokens(rec.source)
        chrf = compute_chrf(rec.reference, hypothesis)
        token_f1 = compute_token_f1(rec.reference, hypothesis)
        tech_pres = compute_technical_preservation(rec.source, hypothesis)
        ref_tech_pres = compute_technical_preservation(rec.source, rec.reference)
        ref_tech_scores.append(ref_tech_pres)
        leak = has_prompt_leak(hypothesis)

        item_results.append(
            {
                "id": rec.id,
                "source": rec.source,
                "reference": rec.reference,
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

    total = len(records)
    summary = _summarize_metrics(records, item_results)
    summary.update(
        {
            "mode": "offline",
            "dataset": str(resolved_path),
            "model": service.model,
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


async def run_live_eval_async(
    dataset_path: str | Path = DEFAULT_DATASET_PATH,
    limit: int | None = None,
    model: str | None = None,
    batch_size: int = 10,
    use_cache: bool = False,
) -> dict[str, Any]:
    """Run live evaluation via TranslatorService against local Ollama."""
    _ensure_server_on_path()
    from app.clients.ollama_client import OllamaClient
    from app.core.config import settings
    from app.schemas.translate import TranslateItem
    from app.services import cache_service as cache_module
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

    try:
        service = TranslatorService(model=active_model)
        qa_events_by_source: dict[str, list[str | None]] = {}
        fallback_calls = 0

        orig_qa = service._run_qa_pipeline
        orig_individual = service._translate_items_individually

        def tracked_qa(
            original_text: str, translated_text: str | None
        ) -> tuple[str | None, str | None]:
            validated, feedback = orig_qa(original_text, translated_text)
            qa_events_by_source.setdefault(original_text, []).append(feedback)
            return validated, feedback

        async def tracked_individual(
            items: list[TranslateItem],
            mode: str,
            options: Any = None,
        ) -> dict[str, str]:
            nonlocal fallback_calls
            fallback_calls += 1
            return await orig_individual(items=items, mode=mode, options=options)

        service._run_qa_pipeline = tracked_qa  # type: ignore[method-assign]
        service._translate_items_individually = tracked_individual  # type: ignore[method-assign]

        request_latencies_ms: list[float] = []
        per_item_latencies_ms: list[float] = []
        translations: dict[str, str] = {}
        eval_start = time.perf_counter()

        for start in range(0, len(records), batch_size):
            batch_records = records[start : start + batch_size]
            batch_items = [
                TranslateItem(id=rec.id, text=rec.source) for rec in batch_records
            ]
            t0 = time.perf_counter()
            batch_output = await service.translate_batch(batch_items, mode="translate")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            request_latencies_ms.append(elapsed_ms)
            amortized_ms = elapsed_ms / len(batch_records)
            per_item_latencies_ms.extend([amortized_ms] * len(batch_records))
            translations.update(batch_output)

        total_elapsed_s = time.perf_counter() - eval_start

        item_results: list[dict[str, Any]] = []
        rejected_items: list[dict[str, Any]] = []
        qa_accepted_count = 0
        qa_unchanged_count = 0
        qa_rejected_count = 0

        for idx, rec in enumerate(records):
            hypothesis = translations.get(rec.id, rec.source)
            events = qa_events_by_source.get(rec.source, [])
            last_feedback = events[-1] if events else None

            if not events:
                qa_status = "skipped_or_cached"
            elif last_feedback is None:
                qa_status = "accepted"
                qa_accepted_count += 1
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

            src_tech_tokens = extract_technical_tokens(rec.source)
            chrf = compute_chrf(rec.reference, hypothesis)
            token_f1 = compute_token_f1(rec.reference, hypothesis)
            tech_pres = compute_technical_preservation(rec.source, hypothesis)
            leak = has_prompt_leak(hypothesis)

            item_results.append(
                {
                    "id": rec.id,
                    "source": rec.source,
                    "reference": rec.reference,
                    "hypothesis": hypothesis,
                    "qa_status": qa_status,
                    "qa_feedback": last_feedback,
                    "latency_ms": round(per_item_latencies_ms[idx], 2),
                    "chrf": round(chrf, 4),
                    "token_f1": round(token_f1, 4),
                    "technical_token_count": len(src_tech_tokens),
                    "technical_preservation": round(tech_pres, 4),
                    "prompt_leak": leak,
                }
            )

        total = len(records)
        batch_count = len(request_latencies_ms)
        summary = _summarize_metrics(records, item_results)
        summary.update(
            {
                "mode": "live",
                "dataset": str(resolved_path),
                "model": service.model,
                "batch_size": batch_size,
                "batch_count": batch_count,
                "total_elapsed_s": round(total_elapsed_s, 3),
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
                "qa_rejected_count": qa_rejected_count,
                "qa_rejection_rate": round((qa_rejected_count / total) * 100.0, 2)
                if total
                else 0.0,
                "fallback_calls": fallback_calls,
                "fallback_rate": round((fallback_calls / batch_count) * 100.0, 2)
                if batch_count
                else 0.0,
                "rejected_items": rejected_items,
                "items": item_results,
            }
        )
        return summary
    finally:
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
) -> dict[str, Any]:
    """Synchronous wrapper for ``run_live_eval_async``."""
    return asyncio.run(
        run_live_eval_async(
            dataset_path=dataset_path,
            limit=limit,
            model=model,
            batch_size=batch_size,
            use_cache=use_cache,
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
        f"QA rejected              : {report['qa_rejected_count']} ({report['qa_rejection_rate']:.2f}%)",
    ]

    if mode == "offline":
        lines.extend(
            [
                f"QA pass rate             : {report['qa_pass_rate']:.2f}%",
                f"Glossary changed         : {report['glossary_changed_count']}",
                f"Sanitize changed         : {report['sanitize_changed_count']}",
                f"Source skipped as ID     : {report['skip_translation_count']}",
            ]
        )
    else:
        lines.extend(
            [
                f"Batch size / count       : {report['batch_size']} / {report['batch_count']}",
                f"Total elapsed            : {report['total_elapsed_s']:.2f}s",
                f"Request latency p50/p95  : {report['latency_p50_ms']:.1f}ms / {report['latency_p95_ms']:.1f}ms",
                (
                    "Per-item latency p50/p95 : "
                    f"{report['per_item_latency_p50_ms']:.1f}ms / "
                    f"{report['per_item_latency_p95_ms']:.1f}ms"
                ),
                f"Batch fallback calls     : {report['fallback_calls']} ({report['fallback_rate']:.2f}%)",
            ]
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
        )
    else:
        report = run_live_eval(
            dataset_path=args.dataset,
            limit=args.limit,
            model=args.model,
            batch_size=args.batch_size,
            use_cache=args.use_cache,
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
