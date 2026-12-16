"""Dataset loading and record parsing helpers for evaluation."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from eval_core.metrics import REPO_ROOT

DEFAULT_DATASET_PATH = REPO_ROOT / "dataset" / "eval" / "eval.jsonl"


@dataclass(frozen=True)
class EvalRecord:
    """Single source/reference pair loaded from an evaluation dataset."""

    id: str
    source: str
    reference: str
    expected_glossary_target: str | None = None
    target_term: str | None = None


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
