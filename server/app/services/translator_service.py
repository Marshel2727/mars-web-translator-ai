import asyncio
from collections.abc import AsyncIterator
import logging
import re

from app.clients.ollama_client import OllamaClient, OllamaError
from app.core.config import settings
from app.core.prompts import build_batch_translate_prompt, build_prompt
from app.schemas.translate import OllamaOptionsPayload, TranslateItem
from app.services.cache_service import TranslationCacheService
from app.services.glossary_service import GlossaryService
from app.services.model_service import canonicalize_model_name
from app.services.profile_service import get_translation_profile
from app.utils.language_detector import detect_language, should_skip_translation

logger = logging.getLogger(__name__)

BATCH_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s*(.*)")
CHINESE_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
PLACEHOLDER_TOKEN_RE = re.compile(r"\{\{CODE_\d+\}\}")
URL_TOKEN_RE = re.compile(r"""https?://[^\s<>"')]+""")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
BRACE_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{[a-zA-Z_][a-zA-Z0-9_.-]*\}(?!\})")
CLI_FLAG_RE = re.compile(r"(?<!\w)--[a-zA-Z][a-zA-Z0-9_-]+")
_CODE_OPERATOR_WS_RE = re.compile(
    r"\s*(===|!==|==|!=|<=|>=|=>|->|&&|\|\||[=<>,:;()\[\]{}])\s*"
)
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


def _normalize_code_spacing(code: str) -> str:
    """Normalize internal whitespace around operators and delimiters in inline code."""
    collapsed = re.sub(r"\s+", " ", code.strip())
    return _CODE_OPERATOR_WS_RE.sub(r"\1", collapsed)


def _restore_inline_code_spans(original_text: str, translated_text: str) -> str:
    """Restore verbatim source backtick spans when only operator/delimiter spacing changed."""
    if "`" not in original_text or "`" not in translated_text:
        return translated_text

    norm_map: dict[str, str | None] = {}
    for code in INLINE_CODE_RE.findall(original_text):
        orig_inner = code.strip()
        if not orig_inner:
            continue
        key = _normalize_code_spacing(orig_inner)
        if key not in norm_map:
            norm_map[key] = orig_inner
        elif norm_map[key] != orig_inner:
            norm_map[key] = None

    def _replace(match: re.Match[str]) -> str:
        cand = match.group(1).strip()
        if not cand:
            return match.group(0)
        orig_inner = norm_map.get(_normalize_code_spacing(cand))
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


def _options_to_dict(options: OllamaOptionsPayload | None) -> dict | None:
    """Convert the Pydantic payload to a plain dict, excluding None values."""
    if options is None:
        return None
    result = {}
    for field in ("num_ctx", "num_predict", "temperature", "top_p"):
        val = getattr(options, field, None)
        if val is not None:
            result[field] = val
    return result or None


class TranslatorService:
    def __init__(self, model: str | None = None):
        self.ollama_client = OllamaClient()
        self.cache = TranslationCacheService()
        self.model = canonicalize_model_name(model or settings.OLLAMA_MODEL)

    def translation_profile(self, options: OllamaOptionsPayload | None = None) -> str:
        return get_translation_profile(self.model, options)

    async def translate(
        self,
        text: str,
        mode: str,
        options: OllamaOptionsPayload | None = None,
    ) -> str:
        if mode in ("translate", "subtitle") and should_skip_translation(text):
            return text

        # Check cache before calling Ollama
        profile = self.translation_profile(options)
        cached = await self.cache.get(text, mode, profile)
        if cached is not None:
            logger.info("Cache hit for mode=%s, text_len=%d", mode, len(text))
            return cached

        prompt = build_prompt(text=text, mode=mode)
        result = await self.ollama_client.generate(
            prompt,
            model=self.model,
            options=_options_to_dict(options),
            keep_alive=options.keep_alive if options else None,
        )
        sanitized = self._sanitize_model_output(original_text=text, translated_text=result)
        validated, feedback = self._run_qa_pipeline(text, sanitized, mode=mode)

        if (
            validated is None
            and feedback == MISSING_TECH_TOKEN_FEEDBACK
            and mode in ("translate", "subtitle")
            and "`" in text
        ):
            masked_text, code_map = _mask_inline_code(text)
            if code_map:
                retry_prompt = build_prompt(text=masked_text, mode=mode)
                retry_result = await self.ollama_client.generate(
                    retry_prompt,
                    model=self.model,
                    options=_options_to_dict(options),
                    keep_alive=options.keep_alive if options else None,
                )
                unmasked = _unmask_inline_code(retry_result, code_map) or ""
                retry_sanitized = self._sanitize_model_output(
                    original_text=text, translated_text=unmasked
                )
                validated, feedback = self._run_qa_pipeline(text, retry_sanitized, mode=mode)

        if feedback == UNCHANGED_RESULT_FEEDBACK:
            logger.info("Translation unchanged; keeping the original text.")
        elif feedback:
            logger.warning("Translation QA rejected output: %s", feedback)

        if validated is not None:
            try:
                await self.cache.set(text, mode, validated, profile)
            except Exception as exc:
                logger.warning("Failed to write translation to cache: %s", exc)

        return validated or text

    async def _lookup_batch_cache(
        self,
        items: list[TranslateItem],
        mode: str,
        profile: str,
    ) -> tuple[dict[str, str], list[TranslateItem]]:
        """Look up cached translations in one query when supported, with per-item fallback."""
        cached_results: dict[str, str] = {}
        uncached_items: list[TranslateItem] = []

        batch_cached: dict[str, str] | None = None
        if hasattr(self.cache, "get_batch"):
            try:
                batch_cached = await self.cache.get_batch(
                    [item.text for item in items], mode, profile
                )
            except Exception as exc:
                logger.warning(
                    "Batch cache lookup failed, falling back to per-item lookup: %s",
                    exc,
                )
                batch_cached = None

        if batch_cached is not None:
            for item in items:
                cached = batch_cached.get(item.text)
                if cached is not None:
                    cached_results[item.id] = cached
                else:
                    uncached_items.append(item)
            return cached_results, uncached_items

        async def _check_cache(item: TranslateItem) -> tuple[str, str | None]:
            try:
                cached = await self.cache.get(item.text, mode, profile)
            except Exception:
                cached = None
            return item.id, cached

        cache_results = await asyncio.gather(*[_check_cache(item) for item in items])
        item_by_id = {item.id: item for item in items}
        for item_id, cached in cache_results:
            if cached is not None:
                cached_results[item_id] = cached
            else:
                uncached_items.append(item_by_id[item_id])

        return cached_results, uncached_items

    async def translate_batch(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
    ) -> dict[str, str]:
        skipped_translations = {
            item.id: item.text
            for item in items
            if mode in ("translate", "subtitle") and should_skip_translation(item.text)
        }
        translatable_items = [
            item
            for item in items
            if item.id not in skipped_translations
        ]

        if not translatable_items:
            return skipped_translations

        profile = self.translation_profile(options)
        cached_results, uncached_items = await self._lookup_batch_cache(
            translatable_items, mode, profile
        )

        cache_hits = len(cached_results)
        if cache_hits:
            logger.info(
                "Batch cache: %d hits, %d misses", cache_hits, len(uncached_items)
            )

        # If all items were cached, return early
        if not uncached_items:
            cached_results.update(skipped_translations)
            return cached_results

        # Group duplicate uncached texts so identical strings are translated once per batch.
        norm_groups: dict[str, list[TranslateItem]] = {}
        unique_items: list[TranslateItem] = []
        for item in uncached_items:
            norm = item.text.replace("\r\n", "\n").replace("\r", "\n")
            if norm not in norm_groups:
                norm_groups[norm] = []
                unique_items.append(item)
            norm_groups[norm].append(item)

        if mode == "explain" and len(unique_items) == 1:
            unique_results = await self._translate_items_individually(
                items=unique_items, mode=mode, options=options,
            )
        else:
            chunks = self._chunk_items(unique_items, settings.MAX_BATCH_CHARS)
            logger.info(
                "Batch split into %d chunk(s) for %d unique uncached items (%d total uncached)",
                len(chunks), len(unique_items), len(uncached_items),
            )

            unique_results: dict[str, str] = {}
            all_cache_entries: list[tuple[str, str, str, str]] = []

            for chunk in chunks:
                prompt_items = [{"id": item.id, "text": item.text} for item in chunk]
                prompt = build_batch_translate_prompt(items=prompt_items, mode=mode)
                raw_result = await self.ollama_client.generate(
                    prompt,
                    model=self.model,
                    options=_options_to_dict(options),
                    keep_alive=options.keep_alive if options else None,
                )

                try:
                    parsed_results = self._parse_batch_result(raw_result, len(chunk))
                except ValueError as exc:
                    logger.warning(
                        "Batch translation list parsing failed (chunk of %d items): %s",
                        len(chunk), exc,
                    )
                    logger.debug("Raw model output for failed batch chunk:\n%s", raw_result)
                    fallback = await self._translate_items_individually(
                        items=chunk, mode=mode, options=options,
                    )
                    unique_results.update(fallback)
                    continue

                for idx, text in parsed_results.items():
                    item = chunk[idx]
                    sanitized = self._sanitize_model_output(
                        original_text=item.text, translated_text=text,
                    )
                    validated, feedback = self._run_qa_pipeline(item.text, sanitized, mode=mode)
                    if validated is not None:
                        unique_results[item.id] = validated
                        all_cache_entries.append((item.text, mode, validated, profile))
                    elif feedback == UNCHANGED_RESULT_FEEDBACK:
                        # This is a valid terminal result for code, product names, and terms
                        # that should remain in English. Do not spend another request on fallback.
                        unique_results[item.id] = item.text
                    elif feedback:
                        logger.warning("Batch QA rejected item id=%s: %s", item.id, feedback)

            if all_cache_entries:
                try:
                    await self.cache.set_batch(all_cache_entries)
                except Exception as exc:
                    logger.warning("Failed to cache batch results: %s", exc)

            missing_items = [
                item for item in unique_items if item.id not in unique_results
            ]
            if missing_items:
                fallback_results = await self._translate_items_individually(
                    items=missing_items, mode=mode, options=options,
                )
                unique_results.update(fallback_results)

        translated_results: dict[str, str] = {}
        for group in norm_groups.values():
            rep_item = group[0]
            rep_translation = unique_results.get(rep_item.id)
            for dup_item in group:
                translated_results[dup_item.id] = (
                    rep_translation if rep_translation is not None else dup_item.text
                )

        translated_results.update(cached_results)
        translated_results.update(skipped_translations)

        return translated_results

    def _deduplicate_items(
        self, items: list[TranslateItem]
    ) -> tuple[dict[str, list[TranslateItem]], dict[str, str], list[TranslateItem]]:
        """Group items by normalized text so identical strings are translated once."""
        norm_groups: dict[str, list[TranslateItem]] = {}
        item_norm_key: dict[str, str] = {}
        unique_items: list[TranslateItem] = []
        for item in items:
            norm = item.text.replace("\r\n", "\n").replace("\r", "\n")
            item_norm_key[item.id] = norm
            if norm not in norm_groups:
                norm_groups[norm] = []
                unique_items.append(item)
            norm_groups[norm].append(item)
        return norm_groups, item_norm_key, unique_items

    def _build_micro_chunks(
        self,
        unique_items: list[TranslateItem],
        micro_batch_size: int | None,
    ) -> list[list[TranslateItem]]:
        """Split unique items by both micro_batch_size (when set) and MAX_BATCH_CHARS."""
        if micro_batch_size is not None and micro_batch_size > 0:
            chunks: list[list[TranslateItem]] = []
            for idx in range(0, len(unique_items), micro_batch_size):
                slice_items = unique_items[idx : idx + micro_batch_size]
                chunks.extend(self._chunk_items(slice_items, settings.MAX_BATCH_CHARS))
            return chunks
        return self._chunk_items(unique_items, settings.MAX_BATCH_CHARS)

    async def translate_batch_stream(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
        *,
        micro_batch_size: int | None = None,
    ) -> AsyncIterator[list[tuple[str, str, bool]]]:
        """Stream translated items in progressive waves: (item_id, translated_text, is_cached)."""
        skipped_translations = {
            item.id: item.text
            for item in items
            if mode in ("translate", "subtitle") and should_skip_translation(item.text)
        }
        translatable_items = [
            item for item in items if item.id not in skipped_translations
        ]

        profile = self.translation_profile(options)
        cached_results: dict[str, str] = {}
        uncached_items: list[TranslateItem] = []

        if translatable_items:
            cached_results, uncached_items = await self._lookup_batch_cache(
                translatable_items, mode, profile
            )
            if cached_results:
                logger.info(
                    "Batch cache: %d hits, %d misses",
                    len(cached_results),
                    len(uncached_items),
                )

        wave1: list[tuple[str, str, bool]] = []
        for item in items:
            if item.id in skipped_translations:
                wave1.append((item.id, skipped_translations[item.id], False))
            elif item.id in cached_results:
                wave1.append((item.id, cached_results[item.id], True))
        if wave1:
            yield wave1

        if not uncached_items:
            return

        norm_groups, item_norm_key, unique_items = self._deduplicate_items(uncached_items)
        chunks = self._build_micro_chunks(unique_items, micro_batch_size)
        logger.info(
            "Streaming batch split into %d micro-chunk(s) for %d unique uncached items (%d total uncached)",
            len(chunks),
            len(unique_items),
            len(uncached_items),
        )

        def _expand_wave(
            chunk_items: list[TranslateItem],
            resolved: dict[str, str],
        ) -> list[tuple[str, str, bool]]:
            wave: list[tuple[str, str, bool]] = []
            for rep_item in chunk_items:
                if rep_item.id not in resolved:
                    continue
                translated = resolved[rep_item.id]
                for dup_item in norm_groups[item_norm_key[rep_item.id]]:
                    wave.append((dup_item.id, translated, False))
            return wave

        for chunk in chunks:
            if mode == "explain" and len(chunk) == 1:
                fallback = await self._translate_items_individually(
                    items=chunk, mode=mode, options=options,
                )
                wave = _expand_wave(chunk, fallback)
                if wave:
                    yield wave
                continue

            prompt_items = [{"id": item.id, "text": item.text} for item in chunk]
            prompt = build_batch_translate_prompt(items=prompt_items, mode=mode)
            raw_result = await self.ollama_client.generate(
                prompt,
                model=self.model,
                options=_options_to_dict(options),
                keep_alive=options.keep_alive if options else None,
            )

            try:
                parsed_results = self._parse_batch_result(raw_result, len(chunk))
            except ValueError as exc:
                logger.warning(
                    "Batch translation list parsing failed (chunk of %d items): %s",
                    len(chunk),
                    exc,
                )
                logger.debug("Raw model output for failed batch chunk:\n%s", raw_result)
                fallback = await self._translate_items_individually(
                    items=chunk, mode=mode, options=options,
                )
                wave = _expand_wave(chunk, fallback)
                if wave:
                    yield wave
                continue

            chunk_results: dict[str, str] = {}
            chunk_cache_entries: list[tuple[str, str, str, str]] = []
            for idx, text in parsed_results.items():
                item = chunk[idx]
                sanitized = self._sanitize_model_output(
                    original_text=item.text, translated_text=text,
                )
                validated, feedback = self._run_qa_pipeline(item.text, sanitized, mode=mode)
                if validated is not None:
                    chunk_results[item.id] = validated
                    chunk_cache_entries.append((item.text, mode, validated, profile))
                elif feedback == UNCHANGED_RESULT_FEEDBACK:
                    chunk_results[item.id] = item.text
                elif feedback:
                    logger.warning("Batch QA rejected item id=%s: %s", item.id, feedback)

            if chunk_cache_entries:
                try:
                    await self.cache.set_batch(chunk_cache_entries)
                except Exception as exc:
                    logger.warning("Failed to cache batch results: %s", exc)

            resolved_items = [item for item in chunk if item.id in chunk_results]
            if resolved_items:
                wave = _expand_wave(resolved_items, chunk_results)
                if wave:
                    yield wave

            missing_items = [item for item in chunk if item.id not in chunk_results]
            if missing_items:
                fallback_results = await self._translate_items_individually(
                    items=missing_items, mode=mode, options=options,
                )
                wave = _expand_wave(missing_items, fallback_results)
                if wave:
                    yield wave

    def _chunk_items(
        self, items: list[TranslateItem], max_chars: int
    ) -> list[list[TranslateItem]]:
        """Split items into chunks where total text length <= max_chars per chunk."""
        if max_chars <= 0:
            raise ValueError("Ukuran chunk harus lebih dari nol.")
        oversized = [item.id for item in items if len(item.text) > max_chars]
        if oversized:
            raise ValueError(f"Item melebihi batas chunk: {', '.join(oversized)}")

        chunks: list[list[TranslateItem]] = []
        current_chunk: list[TranslateItem] = []
        current_len = 0
        for item in items:
            if current_chunk and current_len + len(item.text) > max_chars:
                chunks.append(current_chunk)
                current_chunk = []
                current_len = 0
            current_chunk.append(item)
            current_len += len(item.text)
        if current_chunk:
            chunks.append(current_chunk)
        return chunks

    def _parse_batch_result(
        self, raw_result: str, expected_count: int,
    ) -> dict[int, str]:
        results: dict[int, str] = {}
        current_idx: int | None = None
        current_lines: list[str] = []

        def flush_current() -> None:
            if current_idx is None:
                return
            text = "\n".join(current_lines).strip()
            if text:
                results[current_idx] = text

        for line in raw_result.strip().split("\n"):
            m = BATCH_LINE_RE.match(line)
            if m:
                flush_current()
                idx = int(m.group(1)) - 1
                if 0 <= idx < expected_count:
                    current_idx = idx
                    current_lines = [m.group(2).strip()]
                else:
                    current_idx = None
                    current_lines = []
                continue

            if current_idx is not None:
                current_lines.append(line.rstrip())

        flush_current()

        if not results:
            if expected_count == 1:
                stripped = raw_result.strip()
                if stripped and not BATCH_LINE_RE.match(stripped):
                    return {0: stripped}
            raise ValueError("Model tidak mengembalikan format yang valid.")

        return results

    def _sanitize_model_output(self, original_text: str, translated_text: str) -> str | None:
        cleaned_text = translated_text.strip()
        leak_patterns = (
            r"\s*(?:ATURAN OUTPUT|Aturan|ATURAN):[\s\S]*?(?:TEKS|INPUT MULAI|Input JSON|INPUT JSON|<text_to_translate>|<text_to_explain>|<input_json>):?\s*",
            r"\s*(?:Terjemahkan|Jelaskan)[\s\S]*?(?:TEKS|INPUT MULAI|<text_to_translate>|<text_to_explain>):?\s*",
            r"\s*(?:INPUT MULAI|INPUT SELESAI)\s*",
            r"\s*\\?(?:end)?</?(?:text_to_translate|text_to_explain|input_json|\\end\{text_to_translate\}|\\end\{text_to_explain\})>\s*",
            r"\\end\{text_to_translate\}",
            r"\\end\{text_to_explain\}",
        )

        for pattern in leak_patterns:
            cleaned_text = re.sub(pattern, " ", cleaned_text, flags=re.IGNORECASE)

        if "<" in original_text:
            cleaned_text = cleaned_text.replace("&lt;", "<")
        if ">" in original_text:
            cleaned_text = cleaned_text.replace("&gt;", ">")
        if "&" in original_text:
            cleaned_text = cleaned_text.replace("&amp;", "&")

        orig_lower = original_text.lower()
        if "<item" not in orig_lower and "</item" not in orig_lower:
            cleaned_text = re.sub(
                r"</?item(?:\s+[^>]*)?>|&lt;/?item(?:\s+[^&]*)?&gt;|</item\b",
                "",
                cleaned_text,
                flags=re.IGNORECASE,
            )

        cleaned_text = cleaned_text.replace("\r\n", "\n").replace("\r", "\n")
        cleaned_text = re.sub(r"[ \t]+", " ", cleaned_text)
        cleaned_text = re.sub(r" *\n *", "\n", cleaned_text)
        cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text).strip()
        cleaned_text = _restore_inline_code_spans(original_text, cleaned_text)

        if any(marker.lower() in cleaned_text.lower() for marker in PROMPT_LEAK_MARKERS):
            logger.warning("Model output contains prompt leak marker. Returning None.")
            return None

        return cleaned_text or None

    def _check_equality(self, original_text: str, translated_text: str) -> bool:
        """Return True when the model output is effectively unchanged."""
        normalize = lambda value: re.sub(r"\s+", " ", value).strip().casefold()
        return normalize(original_text) == normalize(translated_text)

    def _check_untranslated(self, translated_text: str) -> str | None:
        """Return feedback when a sufficiently long result is still English."""
        language, confidence = detect_language(translated_text)
        if language == "en":
            return f"Hasil masih terdeteksi sebagai Bahasa Inggris (confidence={confidence:.2f})."
        return None

    def _check_chinese_chars(self, translated_text: str) -> str | None:
        """Reject accidental Chinese characters often emitted by the base model."""
        if CHINESE_CHAR_RE.search(translated_text):
            return "Hasil mengandung karakter Mandarin yang tidak diharapkan."
        return None

    def _check_technical_tokens(
        self, original_text: str, translated_text: str
    ) -> str | None:
        """Ensure code placeholders, URLs, inline code, template vars, and CLI flags are preserved."""
        for token in dict.fromkeys(PLACEHOLDER_TOKEN_RE.findall(original_text)):
            if token not in translated_text:
                return MISSING_TECH_TOKEN_FEEDBACK

        for url in dict.fromkeys(URL_TOKEN_RE.findall(original_text)):
            cleaned_url = url.rstrip(".,;:!?")
            if cleaned_url and cleaned_url not in translated_text:
                return MISSING_TECH_TOKEN_FEEDBACK

        translated_backtick_norms = {
            _normalize_code_spacing(span)
            for span in INLINE_CODE_RE.findall(translated_text)
            if span.strip()
        }
        for code in dict.fromkeys(INLINE_CODE_RE.findall(original_text)):
            inner = code.strip()
            if inner and (
                inner not in translated_text
                and _normalize_code_spacing(inner) not in translated_backtick_norms
            ):
                return MISSING_TECH_TOKEN_FEEDBACK

        for placeholder in dict.fromkeys(BRACE_PLACEHOLDER_RE.findall(original_text)):
            if not PLACEHOLDER_TOKEN_RE.fullmatch(placeholder) and placeholder not in translated_text:
                return MISSING_TECH_TOKEN_FEEDBACK

        for flag in dict.fromkeys(CLI_FLAG_RE.findall(original_text)):
            if flag not in translated_text:
                return MISSING_TECH_TOKEN_FEEDBACK

        return None

    def _run_qa_pipeline(
        self,
        original_text: str,
        translated_text: str | None,
        mode: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Validate and post-process a sanitized model result."""
        if not translated_text or not translated_text.strip():
            return None, "Hasil terjemahan kosong."

        candidate = translated_text.strip()

        if any(marker.lower() in candidate.lower() for marker in PROMPT_LEAK_MARKERS):
            return None, "Hasil mengandung bagian prompt internal."

        if self._check_equality(original_text, candidate):
            return None, UNCHANGED_RESULT_FEEDBACK

        feedback = self._check_chinese_chars(candidate)
        if feedback:
            return None, feedback

        feedback = self._check_technical_tokens(original_text, candidate)
        if feedback:
            return None, feedback

        feedback = self._check_untranslated(candidate)
        if feedback:
            return None, feedback

        corrected = GlossaryService.apply(candidate, source_text=original_text, mode=mode)
        return corrected, None

    async def _translate_items_individually(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
    ) -> dict[str, str]:
        """Translate items one by one as fallback. Skips cache/skip checks since items
        were already filtered as cache misses and translatable."""
        results: dict[str, str] = {}
        for item in items:
            try:
                if mode in ("translate", "subtitle"):
                    prompt_text, code_map = _mask_inline_code(item.text)
                else:
                    prompt_text, code_map = item.text, {}
                prompt = build_prompt(text=prompt_text, mode=mode)
                result = await self.ollama_client.generate(
                    prompt,
                    model=self.model,
                    options=_options_to_dict(options),
                    keep_alive=options.keep_alive if options else None,
                )
                unmasked = _unmask_inline_code(result, code_map) or ""
                sanitized = self._sanitize_model_output(
                    original_text=item.text, translated_text=unmasked
                )
                validated, feedback = self._run_qa_pipeline(item.text, sanitized, mode=mode)
                results[item.id] = validated or item.text

                if validated is not None:
                    try:
                        await self.cache.set(
                            item.text,
                            mode,
                            validated,
                            self.translation_profile(options),
                        )
                    except Exception as exc:
                        logger.warning("Failed to cache single item id=%s: %s", item.id, exc)
                elif feedback == UNCHANGED_RESULT_FEEDBACK:
                    logger.info("Single item unchanged id=%s; keeping the original text.", item.id)
                elif feedback:
                    logger.warning("Single item QA rejected id=%s: %s", item.id, feedback)
            except OllamaError:
                raise
            except Exception as exc:
                logger.warning("Single item translation failed for id=%s: %s", item.id, exc)
                results[item.id] = item.text

        return results
