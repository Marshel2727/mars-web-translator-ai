from __future__ import annotations

from collections.abc import Callable
import re
import sys

PLACEHOLDER_TOKEN_RE = re.compile(r"\{\{CODE_\d+\}\}")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_CODE_OPERATOR_WS_RE = re.compile(
    r"\s*(===|!==|==|!=|<=|>=|=>|->|&&|\|\||[=<>,:;()\[\]{}])\s*"
)


def _resolve_normalize_fn(
    normalize_fn: Callable[[str], str] | None,
) -> Callable[[str], str]:
    if normalize_fn is not None:
        return normalize_fn
    ts_mod = sys.modules.get("app.services.translator_service")
    if ts_mod is not None:
        return getattr(ts_mod, "_normalize_code_spacing", _normalize_code_spacing)
    return _normalize_code_spacing


def _normalize_code_spacing(code: str) -> str:
    """Normalize internal whitespace around operators and delimiters in inline code."""
    collapsed = re.sub(r"\s+", " ", code.strip())
    return _CODE_OPERATOR_WS_RE.sub(r"\1", collapsed)


def _restore_inline_code_spans(
    original_text: str,
    translated_text: str,
    *,
    normalize_fn: Callable[[str], str] | None = None,
) -> str:
    """Restore verbatim source backtick spans when only operator/delimiter spacing changed."""
    if "`" not in original_text or "`" not in translated_text:
        return translated_text

    norm = _resolve_normalize_fn(normalize_fn)
    norm_map: dict[str, str | None] = {}
    for code in INLINE_CODE_RE.findall(original_text):
        orig_inner = code.strip()
        if not orig_inner:
            continue
        key = norm(orig_inner)
        if key not in norm_map:
            norm_map[key] = orig_inner
        elif norm_map[key] != orig_inner:
            norm_map[key] = None

    def _replace(match: re.Match[str]) -> str:
        cand = match.group(1).strip()
        if not cand:
            return match.group(0)
        orig_inner = norm_map.get(norm(cand))
        if orig_inner is not None and cand != orig_inner:
            return f"`{orig_inner}`"
        return match.group(0)

    return INLINE_CODE_RE.sub(_replace, translated_text)


def _mask_inline_code(text: str) -> tuple[str, dict[str, str]]:
    """Mask inline backtick code spans with non-colliding {{CODE_n}} placeholders."""
    if "`" not in text:
        return text, {}

    next_idx = (
        max(
            (int(m.group(0)[7:-2]) for m in PLACEHOLDER_TOKEN_RE.finditer(text)),
            default=-1,
        )
        + 1
    )
    code_map: dict[str, str] = {}

    def _replace(match: re.Match[str]) -> str:
        nonlocal next_idx
        placeholder = f"{{{{CODE_{next_idx}}}}}"
        next_idx += 1
        code_map[placeholder] = match.group(0)
        return placeholder

    masked = INLINE_CODE_RE.sub(_replace, text)
    return masked, code_map


def _unmask_inline_code(text: str | None, code_map: dict[str, str]) -> str | None:
    """Restore masked {{CODE_n}} placeholders back to their original backtick spans."""
    if not text or not code_map:
        return text
    restored = text
    for placeholder, original_span in code_map.items():
        restored = restored.replace(placeholder, original_span)
    return restored
