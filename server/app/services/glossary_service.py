from dataclasses import dataclass
import hashlib
import heapq
import json
import logging
from pathlib import Path
import re
import time
try:
    import re._parser as _sre_parse
except ImportError:  # pragma: no cover
    import sre_parse as _sre_parse  # type: ignore[no-redef]
from typing import Any

logger = logging.getLogger(__name__)

_GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "glossary.json"
_STAT_TTL_SECONDS = 1.0

_VALID_CASE_MODES = frozenset({"exact", "match_first", "preserve_allcaps"})
_INDEX_WORD_RE = re.compile(r"[a-z0-9]+")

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


def _is_regex_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _extract_sound_word_tokens(pattern_str: str) -> frozenset[str] | None:
    """Extract a necessary set of word-bounded lowercase ASCII tokens for a regex pattern.

    Any string matched by `pattern_str` is guaranteed to contain at least one
    returned token in `_INDEX_WORD_RE.findall(text.lower())`. Returns `None` if
    no word-bounded literal token can be proven safely (rule goes to fallback).
    """
    try:
        parsed = _sre_parse.parse(pattern_str)
    except Exception:
        return None

    def op_name(op: Any) -> str:
        return str(op).split(".")[-1]

    def is_non_word_node(op: Any, av: Any) -> bool:
        name = op_name(op)
        if name == "LITERAL":
            return not _is_regex_word_char(chr(av))
        if name == "IN":
            for sub_op, sub_av in av:
                sn = op_name(sub_op)
                if sn == "LITERAL" and not _is_regex_word_char(chr(sub_av)):
                    continue
                if sn == "CATEGORY" and str(sub_av).split(".")[-1] in (
                    "CATEGORY_SPACE",
                    "CATEGORY_NOT_WORD",
                ):
                    continue
                return False
            return True
        if name in ("MAX_REPEAT", "MIN_REPEAT"):
            lo, _hi, sub = av
            if lo >= 1 and len(sub) == 1:
                return is_non_word_node(sub[0][0], sub[0][1])
        return False

    def is_left_boundary(items: list[tuple[Any, Any]], idx: int) -> bool:
        if idx == 0:
            return False
        prev_op, prev_av = items[idx - 1]
        if op_name(prev_op) == "AT":
            return str(prev_av).split(".")[-1] in (
                "AT_BOUNDARY",
                "AT_BEGINNING",
                "AT_BEGINNING_STRING",
            )
        return is_non_word_node(prev_op, prev_av)

    def is_right_boundary(items: list[tuple[Any, Any]], idx: int) -> bool:
        if idx >= len(items):
            return False
        next_op, next_av = items[idx]
        if op_name(next_op) == "AT":
            return str(next_av).split(".")[-1] in (
                "AT_BOUNDARY",
                "AT_END",
                "AT_END_STRING",
            )
        return is_non_word_node(next_op, next_av)

    def collect(
        seq: Any, outer_left_bound: bool = False, outer_right_bound: bool = False
    ) -> list[frozenset[str]]:
        items = list(seq)
        necessary_sets: list[frozenset[str]] = []
        i = 0
        n = len(items)
        while i < n:
            name = op_name(items[i][0])
            if name == "LITERAL" and _is_regex_word_char(chr(items[i][1])):
                j = i
                chars: list[str] = []
                while (
                    j < n
                    and op_name(items[j][0]) == "LITERAL"
                    and _is_regex_word_char(chr(items[j][1]))
                ):
                    chars.append(chr(items[j][1]))
                    j += 1
                left_ok = (outer_left_bound if i == 0 else False) or is_left_boundary(items, i)
                right_ok = (outer_right_bound if j == n else False) or is_right_boundary(items, j)
                word = "".join(chars).lower()
                if left_ok and right_ok and word.isascii() and word.isalnum() and len(word) >= 3:
                    necessary_sets.append(frozenset((word,)))
                i = j
                continue
            if name == "SUBPATTERN":
                lb = (outer_left_bound if i == 0 else False) or is_left_boundary(items, i)
                rb = (outer_right_bound if i + 1 == n else False) or is_right_boundary(items, i + 1)
                necessary_sets.extend(collect(items[i][1][3], lb, rb))
            elif name == "BRANCH":
                lb = (outer_left_bound if i == 0 else False) or is_left_boundary(items, i)
                rb = (outer_right_bound if i + 1 == n else False) or is_right_boundary(items, i + 1)
                branch_union: set[str] = set()
                ok = True
                for branch in items[i][1][1]:
                    b_sets = collect(branch, lb, rb)
                    if not b_sets:
                        ok = False
                        break
                    branch_union.update(
                        min(b_sets, key=lambda s: (len(s), -max(len(x) for x in s)))
                    )
                if ok and branch_union:
                    necessary_sets.append(frozenset(branch_union))
            i += 1
        return necessary_sets

    sets = collect(parsed)
    if not sets:
        return None
    return min(sets, key=lambda s: (len(s), -max(len(x) for x in s)))


def _build_rule_index(
    rules: list[CompiledRule],
) -> tuple[dict[str, tuple[int, ...]], tuple[int, ...]]:
    token_lists: dict[str, list[int]] = {}
    fallback: list[int] = []
    for idx, rule in enumerate(rules):
        tokens = _extract_sound_word_tokens(rule.pattern.pattern)
        if tokens:
            for tok in tokens:
                token_lists.setdefault(tok, []).append(idx)
        else:
            fallback.append(idx)
    return {k: tuple(v) for k, v in token_lists.items()}, tuple(fallback)


class GlossaryService:
    _version: str | None = None
    _corrections: list[dict] | None = None
    _compiled_corrections: list[CompiledRule] | None = None
    _token_index: dict[str, tuple[int, ...]] | None = None
    _fallback_indices: tuple[int, ...] = ()
    _loaded_digest: str | None = None
    _cached_stat: tuple[str, int, int] | None = None
    _cached_digest: str | None = None
    _cached_stat_checked_at: float = 0.0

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
            cls._token_index, cls._fallback_indices = _build_rule_index(compiled)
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
            cls._token_index = {}
            cls._fallback_indices = ()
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
        compiled = cls._compiled_corrections
        if not compiled:
            return text, []

        masked, spans = _mask_protected_spans(text)
        matched_ids: list[str] = []

        token_index = cls._token_index
        if token_index is None:
            candidate_heap = list(range(len(compiled)))
            seen_candidates = set(candidate_heap)
            seen_words: set[str] = set()
        else:
            seen_words = set(_INDEX_WORD_RE.findall(masked.lower()))
            seen_candidates = set(cls._fallback_indices)
            for word in seen_words:
                rule_indices = token_index.get(word)
                if rule_indices:
                    seen_candidates.update(rule_indices)
            if not seen_candidates:
                return text, []
            candidate_heap = list(seen_candidates)
            heapq.heapify(candidate_heap)

        while candidate_heap:
            idx = heapq.heappop(candidate_heap)
            rule = compiled[idx]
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
                if token_index is not None:
                    new_words = set(_INDEX_WORD_RE.findall(masked.lower())) - seen_words
                    if new_words:
                        seen_words.update(new_words)
                        for word in new_words:
                            rule_indices = token_index.get(word)
                            if rule_indices:
                                for r_idx in rule_indices:
                                    if r_idx > idx and r_idx not in seen_candidates:
                                        seen_candidates.add(r_idx)
                                        heapq.heappush(candidate_heap, r_idx)

        if not matched_ids:
            return text, []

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
        cls._token_index = None
        cls._fallback_indices = ()
        cls._loaded_digest = None
        cls._cached_stat = None
        cls._cached_digest = None
        cls._cached_stat_checked_at = 0.0
        cls._load()

    @classmethod
    def digest(cls) -> str:
        now = time.monotonic()
        path_str = str(_GLOSSARY_PATH)
        if (
            cls._cached_digest is not None
            and cls._cached_stat is not None
            and cls._cached_stat[0] == path_str
            and (now - cls._cached_stat_checked_at) < _STAT_TTL_SECONDS
        ):
            return cls._cached_digest
        try:
            st = _GLOSSARY_PATH.stat()
            stat_key = (path_str, st.st_mtime_ns, st.st_size)
            cls._cached_stat_checked_at = now
            if stat_key == cls._cached_stat and cls._cached_digest is not None:
                return cls._cached_digest
            content = _GLOSSARY_PATH.read_bytes()
            cls._cached_stat = stat_key
            cls._cached_digest = hashlib.sha256(content).hexdigest()
            return cls._cached_digest
        except OSError:
            cls._cached_stat = None
            cls._cached_stat_checked_at = 0.0
            cls._cached_digest = hashlib.sha256(b"").hexdigest()
            return cls._cached_digest
