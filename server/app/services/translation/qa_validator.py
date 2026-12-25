from __future__ import annotations

from collections.abc import Callable
import contextvars
import logging
import re
import sys
import time

from app.services.glossary_service import GlossaryService
from app.services.translation.inline_code_guard import (
    INLINE_CODE_RE,
    PLACEHOLDER_TOKEN_RE,
    _normalize_code_spacing,
    _restore_inline_code_spans,
)
from app.utils.language_detector import detect_language

logger = logging.getLogger(__name__)

CHINESE_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
URL_TOKEN_RE = re.compile(r"""https?://[^\s<>"'\)\]]+""")
BRACE_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{[a-zA-Z_][a-zA-Z0-9_.-]*\}(?!\})")
CLI_FLAG_RE = re.compile(r"(?<!\w)--[a-zA-Z][a-zA-Z0-9_-]+")
UNCHANGED_RESULT_FEEDBACK = "Hasil terjemahan sama dengan teks asli."
MISSING_TECH_TOKEN_FEEDBACK = "Token teknis atau URL penting hilang dari hasil terjemahan."

PROMPT_LEAK_MARKERS = (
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

_LEAK_PATTERNS = (
    r"\s*(?:ATURAN OUTPUT|Aturan|ATURAN):[\s\S]*?(?:(?-i:TEKS:)|INPUT MULAI|Input JSON|INPUT JSON|<text_to_translate>|<text_to_explain>|<input_json>):?\s*",
    r"\s*(?:Terjemahkan|Jelaskan)[\s\S]*?(?:(?-i:TEKS:)|INPUT MULAI|<text_to_translate>|<text_to_explain>):?\s*",
    r"\s*(?:INPUT MULAI|INPUT SELESAI)\s*",
    r"\s*\\?(?:end)?</?(?:text_to_translate|text_to_explain|input_json|\\end\{text_to_translate\}|\\end\{text_to_explain\})>\s*",
    r"\\end\{text_to_translate\}",
    r"\\end\{text_to_explain\}",
)
_LEAK_PATTERN_RES = tuple(re.compile(pattern, re.IGNORECASE) for pattern in _LEAK_PATTERNS)
_ITEM_TAG_LEAK_RE = re.compile(
    r"</?item(?:\s+[^>]*)?>|&lt;/?item(?:\s+[^&]*)?&gt;|</item\b",
    re.IGNORECASE,
)
_HSPACE_RE = re.compile(r"[ \t]+")
_LINE_PAD_RE = re.compile(r" *\n *")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_ALL_WS_RE = re.compile(r"\s+")
_PROMPT_LEAK_MARKERS_LOWER = tuple(marker.lower() for marker in PROMPT_LEAK_MARKERS)


_GLOSSARY_TIMING_SINK: contextvars.ContextVar[list[float] | None] = contextvars.ContextVar(
    "mars_glossary_timing_sink", default=None
)


def set_glossary_timing_sink(
    sink: list[float] | None,
) -> contextvars.Token[list[float] | None]:
    """Attach a `[elapsed_ms]` accumulator for GlossaryService.apply timing."""
    return _GLOSSARY_TIMING_SINK.set(sink)


def reset_glossary_timing_sink(token: contextvars.Token[list[float] | None]) -> None:
    _GLOSSARY_TIMING_SINK.reset(token)


def _resolve_ts_attr(name: str, default: object) -> object:
    ts_mod = sys.modules.get("app.services.translator_service")
    if ts_mod is not None:
        return getattr(ts_mod, name, default)
    return default


def sanitize_model_output(
    original_text: str,
    translated_text: str,
    *,
    restore_fn: Callable[[str, str], str] | None = None,
) -> str | None:
    """Clean prompt artifacts, entities, leaked tags, and inline code spacing."""
    cleaned_text = translated_text.strip()
    for pattern in _LEAK_PATTERN_RES:
        cleaned_text = pattern.sub(" ", cleaned_text)

    if "<" in original_text:
        cleaned_text = cleaned_text.replace("&lt;", "<")
    if ">" in original_text:
        cleaned_text = cleaned_text.replace("&gt;", ">")
    if "&" in original_text:
        cleaned_text = cleaned_text.replace("&amp;", "&")

    orig_lower = original_text.lower()
    if "<item" not in orig_lower and "</item" not in orig_lower:
        cleaned_text = _ITEM_TAG_LEAK_RE.sub("", cleaned_text)

    cleaned_text = cleaned_text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned_text = _HSPACE_RE.sub(" ", cleaned_text)
    cleaned_text = _LINE_PAD_RE.sub("\n", cleaned_text)
    cleaned_text = _MULTI_NEWLINE_RE.sub("\n\n", cleaned_text).strip()

    restorer = restore_fn or _resolve_ts_attr(
        "_restore_inline_code_spans", _restore_inline_code_spans
    )
    cleaned_text = restorer(original_text, cleaned_text)

    cleaned_lower = cleaned_text.lower()
    if any(marker in cleaned_lower for marker in _PROMPT_LEAK_MARKERS_LOWER):
        logger.warning("Model output contains prompt leak marker. Returning None.")
        return None

    return cleaned_text or None


def check_equality(original_text: str, translated_text: str) -> bool:
    """Return True when the model output is effectively unchanged."""
    return (
        _ALL_WS_RE.sub(" ", original_text).strip().casefold()
        == _ALL_WS_RE.sub(" ", translated_text).strip().casefold()
    )


def check_untranslated(translated_text: str) -> str | None:
    """Return feedback when a sufficiently long result is still English."""
    language, confidence = detect_language(translated_text)
    if language == "en":
        return f"Hasil masih terdeteksi sebagai Bahasa Inggris (confidence={confidence:.2f})."
    return None


def check_chinese_chars(translated_text: str) -> str | None:
    """Reject accidental Chinese characters often emitted by the base model."""
    if CHINESE_CHAR_RE.search(translated_text):
        return "Hasil mengandung karakter Mandarin yang tidak diharapkan."
    return None


def check_technical_tokens(
    original_text: str,
    translated_text: str,
    *,
    normalize_fn: Callable[[str], str] | None = None,
) -> str | None:
    """Ensure code placeholders, URLs, inline code, template vars, and CLI flags are preserved."""
    for token in dict.fromkeys(PLACEHOLDER_TOKEN_RE.findall(original_text)):
        if token not in translated_text:
            return MISSING_TECH_TOKEN_FEEDBACK

    for url in dict.fromkeys(URL_TOKEN_RE.findall(original_text)):
        cleaned_url = url.rstrip(".,;:!?")
        if cleaned_url and cleaned_url not in translated_text:
            return MISSING_TECH_TOKEN_FEEDBACK

    normalizer = normalize_fn or _resolve_ts_attr(
        "_normalize_code_spacing", _normalize_code_spacing
    )
    translated_backtick_norms = {
        normalizer(span)
        for span in INLINE_CODE_RE.findall(translated_text)
        if span.strip()
    }
    for code in dict.fromkeys(INLINE_CODE_RE.findall(original_text)):
        inner = code.strip()
        if inner and (
            inner not in translated_text
            and normalizer(inner) not in translated_backtick_norms
        ):
            return MISSING_TECH_TOKEN_FEEDBACK

    for placeholder in dict.fromkeys(BRACE_PLACEHOLDER_RE.findall(original_text)):
        if not PLACEHOLDER_TOKEN_RE.fullmatch(placeholder) and placeholder not in translated_text:
            return MISSING_TECH_TOKEN_FEEDBACK

    for flag in dict.fromkeys(CLI_FLAG_RE.findall(original_text)):
        if flag not in translated_text:
            return MISSING_TECH_TOKEN_FEEDBACK

    return None


def run_qa_pipeline(
    original_text: str,
    translated_text: str | None,
    mode: str | None = None,
    *,
    skip_leak_check: bool = False,
    check_equality_fn: Callable[[str, str], bool] | None = None,
    check_chinese_chars_fn: Callable[[str], str | None] | None = None,
    check_technical_tokens_fn: Callable[[str, str], str | None] | None = None,
    check_untranslated_fn: Callable[[str], str | None] | None = None,
) -> tuple[str | None, str | None]:
    """Validate and post-process a sanitized model result."""
    if not translated_text or not translated_text.strip():
        return None, "Hasil terjemahan kosong."

    candidate = translated_text.strip()

    if not skip_leak_check:
        candidate_lower = candidate.lower()
        if any(marker in candidate_lower for marker in _PROMPT_LEAK_MARKERS_LOWER):
            return None, "Hasil mengandung bagian prompt internal."

    if (check_equality_fn or check_equality)(original_text, candidate):
        return None, UNCHANGED_RESULT_FEEDBACK

    feedback = (check_chinese_chars_fn or check_chinese_chars)(candidate)
    if feedback:
        return None, feedback

    feedback = (check_technical_tokens_fn or check_technical_tokens)(original_text, candidate)
    if feedback:
        return None, feedback

    feedback = (check_untranslated_fn or check_untranslated)(candidate)
    if feedback:
        return None, feedback

    t_gloss = time.perf_counter()
    corrected = GlossaryService.apply(candidate, source_text=original_text, mode=mode)
    sink = _GLOSSARY_TIMING_SINK.get()
    if sink is not None:
        sink[0] += (time.perf_counter() - t_gloss) * 1000.0
    return corrected, None
