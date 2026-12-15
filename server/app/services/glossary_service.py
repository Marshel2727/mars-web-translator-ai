from dataclasses import dataclass
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any

logger = logging.getLogger(__name__)

_GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "glossary.json"

_VALID_CASE_MODES = frozenset({"exact", "match_first", "preserve_allcaps"})

_PROTECTED_SPAN_SPECS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("```", re.compile(r"```[\s\S]*?```")),
    ("`", re.compile(r"`[^`\n]+`")),
    ("://", re.compile(r"""https?://[^\s<>"'\)\]]+""")),
    ("{{CODE_", re.compile(r"\{\{CODE_\d+\}\}")),
    ("{", re.compile(r"(?<!\{)\{[a-zA-Z_][a-zA-Z0-9_.-]*\}(?!\})")),
    ("--", re.compile(r"(?<!\w)--[a-zA-Z][a-zA-Z0-9_-]+")),
    ("<", re.compile(r"</?[a-zA-Z][a-zA-Z0-9_-]*(?:\s+[^>\n]*)?>")),
)


@dataclass(frozen=True)
class CompiledRule:
    id: str
    category: str
    pattern: re.Pattern[str]
    replacement: str
    case_mode: str
    context_any: re.Pattern[str] | None
    source_any: re.Pattern[str] | None
    context_none: re.Pattern[str] | None
    modes: frozenset[str] | None
    note: str


def _compile_optional_regex(
    raw_value: Any,
    field_name: str,
    rule_id: str,
) -> re.Pattern[str] | None:
    if raw_value is None:
        return None
    if not isinstance(raw_value, str) or not raw_value:
        logger.debug("Ignoring non-string %s in glossary rule %r", field_name, rule_id)
        return None
    try:
        return re.compile(raw_value)
    except re.error as exc:
        logger.warning(
            "Invalid %s regex in glossary rule %r (%r): %s",
            field_name,
            rule_id,
            raw_value,
            exc,
        )
        return None


def _mask_protected_spans(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Mask code, URLs, placeholders, CLI flags, and HTML/XML tags with NUL sentinels."""
    if not text:
        return text, []

    prefix = "\x00GLOS_"
    while prefix in text:
        prefix += "X_"

    masked = text
    spans: list[tuple[str, str]] = []

    def _replace(match: re.Match[str]) -> str:
        sentinel = f"{prefix}{len(spans)}\x00"
        spans.append((sentinel, match.group(0)))
        return sentinel

    for trigger, pattern in _PROTECTED_SPAN_SPECS:
        if trigger in masked:
            masked = pattern.sub(_replace, masked)

    return masked, spans


def _unmask_protected_spans(text: str, spans: list[tuple[str, str]]) -> str:
    """Restore masked NUL-delimited sentinels back to their original protected spans."""
    if not text or not spans:
        return text
    restored = text
    for sentinel, original in reversed(spans):
        restored = restored.replace(sentinel, original)
    return restored


def _format_replacement(match: re.Match[str], replacement: str, case_mode: str) -> str:
    """Expand regex replacement and adjust casing according to rule case_mode."""
    try:
        expanded = match.expand(replacement)
    except re.error:
        expanded = replacement

    if case_mode == "exact" or not expanded:
        return expanded

    matched = match.group(0)
    alpha_chars = [c for c in matched if c.isalpha()]
    if not alpha_chars:
        return expanded

    if all(c.isupper() for c in alpha_chars):
        return expanded.upper()

    if case_mode == "preserve_allcaps":
        return expanded

    if case_mode == "match_first":
        if alpha_chars[0].isupper():
            return expanded[0].upper() + expanded[1:]
        return expanded[0].lower() + expanded[1:]

    return expanded


class GlossaryService:
    _version: str | None = None
    _corrections: list[dict] | None = None
    _compiled_corrections: list[CompiledRule] | None = None
    _loaded_digest: str | None = None
    _cached_stat: tuple[int, int] | None = None
    _cached_digest: str | None = None

    @classmethod
    def _load(cls) -> list[dict]:
        current_digest = cls.digest()
        if (
            cls._corrections is not None
            and cls._compiled_corrections is not None
            and cls._loaded_digest == current_digest
        ):
            return cls._corrections
        try:
            with open(_GLOSSARY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            version = str(data.get("version") or "unknown")
            corrections = data.get("corrections") or []
            compiled: list[CompiledRule] = []
            for idx, entry in enumerate(corrections):
                if not isinstance(entry, dict):
                    logger.debug("Skipping non-dict glossary entry at index %d", idx)
                    continue
                if entry.get("enabled") is False:
                    continue
                pattern = entry.get("pattern")
                replacement = entry.get("replacement")
                if not isinstance(pattern, str) or not isinstance(replacement, str):
                    logger.debug("Skipping invalid glossary entry: %r", entry)
                    continue
                raw_id = entry.get("id")
                rule_id = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else f"rule_{idx}"
                try:
                    compiled_pattern = re.compile(pattern)
                except re.error as exc:
                    logger.debug("Skipping invalid glossary regex %r in %r: %s", pattern, rule_id, exc)
                    continue

                raw_category = entry.get("category")
                category = (
                    raw_category.strip()
                    if isinstance(raw_category, str) and raw_category.strip()
                    else "general"
                )
                raw_case_mode = entry.get("case_mode")
                case_mode = (
                    raw_case_mode
                    if isinstance(raw_case_mode, str) and raw_case_mode in _VALID_CASE_MODES
                    else "exact"
                )
                raw_note = entry.get("note")
                note = raw_note if isinstance(raw_note, str) else ""
                raw_modes = entry.get("modes")
                modes = (
                    frozenset(m for m in raw_modes if isinstance(m, str))
                    if isinstance(raw_modes, list)
                    else None
                )

                compiled.append(
                    CompiledRule(
                        id=rule_id,
                        category=category,
                        pattern=compiled_pattern,
                        replacement=replacement,
                        case_mode=case_mode,
                        context_any=_compile_optional_regex(
                            entry.get("context_any"), "context_any", rule_id
                        ),
                        source_any=_compile_optional_regex(
                            entry.get("source_any"), "source_any", rule_id
                        ),
                        context_none=_compile_optional_regex(
                            entry.get("context_none"), "context_none", rule_id
                        ),
                        modes=modes,
                        note=note,
                    )
                )
            cls._version = version
            cls._corrections = corrections
            cls._compiled_corrections = compiled
            cls._loaded_digest = current_digest
            logger.info(
                "Loaded %d/%d glossary rules (v%s)",
                len(compiled),
                len(cls._corrections),
                version,
            )
        except Exception as exc:
            logger.warning("Failed to load glossary from %s: %s", _GLOSSARY_PATH, exc)
            cls._version = "unknown"
            cls._corrections = []
            cls._compiled_corrections = []
            cls._loaded_digest = current_digest
        return cls._corrections

    @classmethod
    def _apply_internal(
        cls,
        text: str,
        *,
        source_text: str | None = None,
        mode: str | None = None,
    ) -> tuple[str, list[str]]:
        if not text:
            return text, []
        cls._load()
        masked, spans = _mask_protected_spans(text)
        matched_ids: list[str] = []

        for rule in cls._compiled_corrections or ():
            if rule.modes is not None and mode is not None and mode not in rule.modes:
                continue
            if not rule.pattern.search(masked):
                continue
            if rule.context_none is not None and rule.context_none.search(text):
                continue
            if rule.context_any is not None or rule.source_any is not None:
                src_ok = bool(source_text and rule.source_any and rule.source_any.search(source_text))
                ctx_ok = bool(rule.context_any and rule.context_any.search(text))
                if not (src_ok or ctx_ok):
                    continue
            try:
                new_masked = rule.pattern.sub(
                    lambda m, r=rule: _format_replacement(m, r.replacement, r.case_mode),
                    masked,
                )
            except re.error as exc:
                logger.debug(
                    "Skipping invalid glossary replacement for %r: %s",
                    rule.pattern.pattern,
                    exc,
                )
                continue
            if new_masked != masked:
                matched_ids.append(rule.id)
                masked = new_masked

        result = _unmask_protected_spans(masked, spans)
        if result != text:
            logger.debug("Glossary applied (%d rule(s)): %r -> %r", len(matched_ids), text[:60], result[:60])
        return result, matched_ids

    @classmethod
    def apply(
        cls,
        text: str,
        *,
        source_text: str | None = None,
        mode: str | None = None,
    ) -> str:
        result, _ = cls._apply_internal(text, source_text=source_text, mode=mode)
        return result

    @classmethod
    def inspect(
        cls,
        text: str,
        *,
        source_text: str | None = None,
        mode: str | None = None,
    ) -> tuple[str, list[str]]:
        return cls._apply_internal(text, source_text=source_text, mode=mode)

    @classmethod
    def stats(cls) -> dict[str, Any]:
        cls._load()
        compiled = cls._compiled_corrections or []
        by_category: dict[str, int] = {}
        for rule in compiled:
            by_category[rule.category] = by_category.get(rule.category, 0) + 1
        return {
            "version": cls._version or "unknown",
            "total_rules": len(cls._corrections or []),
            "enabled_rules": len(compiled),
            "by_category": by_category,
        }

    @classmethod
    def reload(cls) -> None:
        cls._version = None
        cls._corrections = None
        cls._compiled_corrections = None
        cls._loaded_digest = None
        cls._cached_stat = None
        cls._cached_digest = None
        cls._load()

    @classmethod
    def digest(cls) -> str:
        try:
            st = _GLOSSARY_PATH.stat()
            stat_key = (st.st_mtime_ns, st.st_size)
            if stat_key == cls._cached_stat and cls._cached_digest is not None:
                return cls._cached_digest
            content = _GLOSSARY_PATH.read_bytes()
            cls._cached_stat = stat_key
            cls._cached_digest = hashlib.sha256(content).hexdigest()
            return cls._cached_digest
        except OSError:
            cls._cached_stat = None
            cls._cached_digest = hashlib.sha256(b"").hexdigest()
            return cls._cached_digest
