"""Pure-Python evaluation metrics and prompt-leak detection for Mars Web Translator AI."""

from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from eval_core.dataset_io import EvalRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"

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
