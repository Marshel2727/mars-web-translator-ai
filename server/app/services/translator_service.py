import asyncio
from collections.abc import AsyncIterator
import contextvars
import logging
import time
from typing import Any
from unittest.mock import NonCallableMock

from app.clients.ollama_client import OllamaClient, OllamaError

_REAL_OLLAMA_CLIENT_CLS = OllamaClient
from app.core.config import settings
from app.core.prompts import build_batch_translate_prompt, build_prompt
from app.schemas.translate import OllamaOptionsPayload, TranslateItem
from app.services.cache_service import TranslationCacheService
from app.services.glossary_service import GlossaryService
from app.services.model_service import canonicalize_model_name
from app.services.profile_service import get_translation_profile
from app.services.translation import (  # noqa: F401
    BATCH_LINE_RE, BRACE_PLACEHOLDER_RE, CHINESE_CHAR_RE, CLI_FLAG_RE,
    INLINE_CODE_RE, MISSING_TECH_TOKEN_FEEDBACK, PLACEHOLDER_TOKEN_RE,
    PROMPT_LEAK_MARKERS, UNCHANGED_RESULT_FEEDBACK, URL_TOKEN_RE,
    _CODE_OPERATOR_WS_RE, _build_micro_chunks, _chunk_items,
    _deduplicate_items, _mask_inline_code, _normalize_code_spacing,
    _parse_batch_result, _restore_inline_code_spans, _unmask_inline_code,
    check_chinese_chars, check_equality, check_technical_tokens,
    check_untranslated, run_qa_pipeline, sanitize_model_output,
)
from app.services.translation.batch_chunker import (
    IncrementalBatchParser,
    lookup_batch_cache,
    split_skippable_items,
)
from app.services.translation.qa_validator import (
    reset_glossary_timing_sink,
    set_glossary_timing_sink,
)
from app.utils.language_detector import detect_language, should_skip_translation  # noqa: F401

logger = logging.getLogger(__name__)


_MS_FIELDS = (
    "skip_ms",
    "dedup_ms",
    "cache_lookup_ms",
    "prompt_build_ms",
    "llm_ms",
    "parse_ms",
    "qa_ms",
    "glossary_ms",
    "cache_write_ms",
    "fallback_ms",
    "total_ms",
)
_BATCH_RETRY_MAX_CHUNK = 5
_ACTIVE_TIMING: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "mars_active_translation_timing", default=None
)
_STRIP_SUBTITLE_PREFIX: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "mars_strip_single_subtitle_prefix", default=False
)


def _new_timing_stats() -> dict[str, Any]:
    return {
        "skip_ms": 0.0,
        "dedup_ms": 0.0,
        "cache_lookup_ms": 0.0,
        "prompt_build_ms": 0.0,
        "llm_ms": 0.0,
        "parse_ms": 0.0,
        "qa_ms": 0.0,
        "glossary_ms": 0.0,
        "cache_write_ms": 0.0,
        "fallback_ms": 0.0,
        "total_ms": 0.0,
        "total_items": 0,
        "skipped_count": 0,
        "cache_hits": 0,
        "cache_misses": 0,
        "unique_uncached": 0,
        "chunks_count": 0,
        "parse_failures": 0,
        "qa_reject_reasons": {},
        "fallback_items": 0,
        "extra_llm_calls": 0,
        "ttft_ms": None,
        "first_item_ms": None,
    }


def _ensure_timing_stats(timing: dict[str, Any] | None) -> dict[str, Any]:
    defaults = _new_timing_stats()
    if timing is None:
        return defaults
    for key, value in defaults.items():
        timing.setdefault(key, value)
    return timing


def _finalize_timing_stats(stats: dict[str, Any], start_t: float) -> dict[str, Any]:
    stats["total_ms"] = (time.perf_counter() - start_t) * 1000.0
    for field in _MS_FIELDS:
        stats[field] = round(float(stats.get(field, 0.0)), 2)
    for opt_field in ("ttft_ms", "first_item_ms"):
        val = stats.get(opt_field)
        if val is not None:
            stats[opt_field] = round(float(val), 2)
    return stats


def _classify_qa_reason(feedback: str | None) -> str:
    if not feedback:
        return "unknown"
    if feedback == UNCHANGED_RESULT_FEEDBACK:
        return "unchanged"
    if feedback == MISSING_TECH_TOKEN_FEEDBACK:
        return "missing_tech_token"
    lowered = feedback.lower()
    if "mandarin" in lowered:
        return "chinese_chars"
    if "inggris" in lowered:
        return "untranslated_en"
    if "kosong" in lowered:
        return "empty"
    if "prompt" in lowered:
        return "prompt_leak"
    return "other"


def _record_qa_reject(stats: dict[str, Any] | None, feedback: str | None) -> None:
    if stats is None:
        return
    reason = _classify_qa_reason(feedback)
    reasons = stats["qa_reject_reasons"]
    reasons[reason] = reasons.get(reason, 0) + 1


def _strip_single_subtitle_batch_prefix(original_text: str, raw_result: str) -> str:
    if original_text.lstrip().startswith("[1]"):
        return raw_result
    match = BATCH_LINE_RE.match(raw_result)
    if match and match.group(1) == "1":
        return match.group(2)
    return raw_result


def _options_to_dict(options: OllamaOptionsPayload | None) -> dict | None:
    """Convert the Pydantic payload to a plain dict, excluding None values."""
    if options is None:
        return None
    result = {
        field: val
        for field in ("num_ctx", "num_predict", "temperature", "top_p")
        if (val := getattr(options, field, None)) is not None
    }
    return result or None


class TranslatorService:
    def __init__(self, model: str | None = None):
        self.ollama_client = OllamaClient()
        self.cache = TranslationCacheService()
        self.model = canonicalize_model_name(model or settings.OLLAMA_MODEL)
        self.last_timing: dict[str, Any] | None = None

    def translation_profile(self, options: OllamaOptionsPayload | None = None) -> str:
        return get_translation_profile(self.model, options)

    async def _generate(
        self,
        prompt: str,
        options: OllamaOptionsPayload | None = None,
        *,
        timing: dict[str, Any] | None = None,
    ) -> str:
        active_timing = timing if timing is not None else _ACTIVE_TIMING.get()
        t0 = time.perf_counter()
        try:
            return await self.ollama_client.generate(
                prompt,
                model=self.model,
                options=_options_to_dict(options),
                keep_alive=options.keep_alive if options else None,
            )
        finally:
            if active_timing is not None:
                active_timing["llm_ms"] += (time.perf_counter() - t0) * 1000.0

    async def translate(
        self, text: str, mode: str, options: OllamaOptionsPayload | None = None
    ) -> str:
        if mode in ("translate", "subtitle") and should_skip_translation(text):
            return text

        profile = self.translation_profile(options)
        cached = await self.cache.get(text, mode, profile)
        if cached is not None:
            logger.info("Cache hit for mode=%s, text_len=%d", mode, len(text))
            return cached

        result = await self._generate(build_prompt(text=text, mode=mode), options)
        sanitized = self._sanitize_model_output(original_text=text, translated_text=result)
        validated, feedback = self._run_qa_pipeline(
            text, sanitized, mode=mode, skip_leak_check=True
        )

        if (
            validated is None
            and feedback == MISSING_TECH_TOKEN_FEEDBACK
            and mode in ("translate", "subtitle")
            and "`" in text
        ):
            masked_text, code_map = _mask_inline_code(text)
            if code_map:
                retry_result = await self._generate(build_prompt(text=masked_text, mode=mode), options)
                unmasked = _unmask_inline_code(retry_result, code_map) or ""
                retry_sanitized = self._sanitize_model_output(
                    original_text=text, translated_text=unmasked
                )
                validated, feedback = self._run_qa_pipeline(
                    text, retry_sanitized, mode=mode, skip_leak_check=True
                )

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
        self, items: list[TranslateItem], mode: str, profile: str
    ) -> tuple[dict[str, str], list[TranslateItem]]:
        return await lookup_batch_cache(self.cache, items, mode, profile)

    def _process_single_parsed_item(
        self,
        item: TranslateItem,
        raw_text: str,
        code_map: dict[str, str] | None,
        mode: str,
        profile: str,
        *,
        timing: dict[str, Any] | None = None,
    ) -> tuple[str | None, str | None, tuple[str, str, str, str] | None]:
        """Unmask, sanitize, and QA-validate a single parsed batch item."""
        t0 = time.perf_counter()
        glossary_sink = [0.0]
        glossary_token = set_glossary_timing_sink(glossary_sink) if timing is not None else None
        try:
            unmasked = (
                (_unmask_inline_code(raw_text, code_map) or "")
                if code_map
                else raw_text
            )
            sanitized = self._sanitize_model_output(
                original_text=item.text, translated_text=unmasked
            )
            validated, feedback = self._run_qa_pipeline(
                item.text, sanitized, mode=mode, skip_leak_check=True
            )
            cache_entry: tuple[str, str, str, str] | None = None
            if validated is not None:
                cache_entry = (item.text, mode, validated, profile)
            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                _record_qa_reject(timing, feedback)
            elif feedback:
                _record_qa_reject(timing, feedback)
                logger.warning("Batch QA rejected item id=%s: %s", item.id, feedback)
            return validated, feedback, cache_entry
        finally:
            if glossary_token is not None:
                reset_glossary_timing_sink(glossary_token)
            if timing is not None:
                total_qa_ms = (time.perf_counter() - t0) * 1000.0
                timing["glossary_ms"] += glossary_sink[0]
                timing["qa_ms"] += max(0.0, total_qa_ms - glossary_sink[0])

    def _process_parsed_chunk(
        self,
        chunk: list[TranslateItem],
        parsed_results: dict[int, str],
        mode: str,
        profile: str,
        *,
        timing: dict[str, Any] | None = None,
    ) -> tuple[dict[str, str], list[tuple[str, str, str, str]]]:
        """Sanitize and QA-validate parsed batch outputs for one chunk."""
        chunk_results: dict[str, str] = {}
        cache_entries: list[tuple[str, str, str, str]] = []
        for idx, text in parsed_results.items():
            item = chunk[idx]
            validated, feedback, cache_entry = self._process_single_parsed_item(
                item, text, None, mode, profile, timing=timing
            )
            if validated is not None:
                chunk_results[item.id] = validated
                if cache_entry is not None:
                    cache_entries.append(cache_entry)
            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                chunk_results[item.id] = item.text
        return chunk_results, cache_entries

    def _supports_streaming(self) -> bool:
        """Return True only when OllamaClient streaming is enabled and not masked by a non-streaming mock."""
        if not settings.OLLAMA_STREAM_ENABLED:
            return False
        client = self.ollama_client
        if isinstance(client, _REAL_OLLAMA_CLIENT_CLS):
            return "generate" not in client.__dict__
        if isinstance(client, NonCallableMock):
            return "generate_stream" in client.__dict__
        return callable(getattr(client, "generate_stream", None))

    def _build_masked_batch_prompt(
        self,
        chunk: list[TranslateItem],
        mode: str,
        *,
        timing: dict[str, Any] | None = None,
    ) -> tuple[str, list[dict[str, str]], bool]:
        t_build = time.perf_counter()
        mask_code = mode in ("translate", "subtitle")
        prompt_items: list[dict[str, str]] = []
        code_maps: list[dict[str, str]] = []
        for item in chunk:
            if mask_code:
                masked_text, code_map = _mask_inline_code(item.text)
            else:
                masked_text, code_map = item.text, {}
            prompt_items.append({"id": item.id, "text": masked_text})
            code_maps.append(code_map)
        prompt = build_batch_translate_prompt(items=prompt_items, mode=mode)
        if timing is not None:
            timing["prompt_build_ms"] += (time.perf_counter() - t_build) * 1000.0
            timing["chunks_count"] += 1
        return prompt, code_maps, mask_code

    async def _cache_batch_entries(
        self,
        entries: list[tuple[str, str, str, str]],
        *,
        timing: dict[str, Any] | None = None,
    ) -> None:
        if not entries:
            return
        t0 = time.perf_counter()
        try:
            await self.cache.set_batch(entries)
        except Exception as exc:
            logger.warning("Failed to cache batch results: %s", exc)
        finally:
            if timing is not None:
                timing["cache_write_ms"] += (time.perf_counter() - t0) * 1000.0

    async def _generate_and_parse_chunk(
        self,
        chunk: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None,
        *,
        timing: dict[str, Any] | None = None,
    ) -> dict[int, str] | None:
        t_build = time.perf_counter()
        mask_code = mode in ("translate", "subtitle")
        prompt_items: list[dict[str, str]] = []
        code_maps: list[dict[str, str]] = []
        for item in chunk:
            if mask_code:
                masked_text, code_map = _mask_inline_code(item.text)
            else:
                masked_text, code_map = item.text, {}
            prompt_items.append({"id": item.id, "text": masked_text})
            code_maps.append(code_map)
        prompt = build_batch_translate_prompt(items=prompt_items, mode=mode)
        if timing is not None:
            timing["prompt_build_ms"] += (time.perf_counter() - t_build) * 1000.0
            timing["chunks_count"] += 1

        raw_result = await self._generate(prompt, options, timing=timing)
        t_parse = time.perf_counter()
        try:
            parsed = self._parse_batch_result(raw_result, len(chunk))
            if mask_code:
                parsed = {
                    idx: (_unmask_inline_code(val, code_maps[idx]) or "")
                    if code_maps[idx]
                    else val
                    for idx, val in parsed.items()
                }
            return parsed
        except ValueError as exc:
            if timing is not None:
                timing["parse_failures"] += 1
            logger.warning("Batch translation list parsing failed (chunk of %d items): %s", len(chunk), exc)
            logger.debug("Raw model output for failed batch chunk:\n%s", raw_result)
            return None
        finally:
            if timing is not None:
                timing["parse_ms"] += (time.perf_counter() - t_parse) * 1000.0

    async def _retry_missing_as_batches(
        self,
        missing_items: list[TranslateItem],
        mode: str,
        profile: str,
        options: OllamaOptionsPayload | None,
        *,
        timing: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        """Retry multiple missing/QA-rejected items once in smaller masked batches before 1-by-1 fallback."""
        retry_results: dict[str, str] = {}
        for start in range(0, len(missing_items), _BATCH_RETRY_MAX_CHUNK):
            sub_chunk = missing_items[start : start + _BATCH_RETRY_MAX_CHUNK]
            if len(sub_chunk) <= 1:
                continue
            if timing is not None:
                timing["extra_llm_calls"] += 1
                timing["fallback_items"] += len(sub_chunk)
            parsed = await self._generate_and_parse_chunk(
                sub_chunk, mode, options, timing=timing
            )
            if parsed is None:
                continue
            chunk_results, chunk_cache_entries = self._process_parsed_chunk(
                sub_chunk, parsed, mode, profile, timing=timing
            )
            retry_results.update(chunk_results)
            await self._cache_batch_entries(chunk_cache_entries, timing=timing)
        return retry_results

    async def _call_individual(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None,
        *,
        timing: dict[str, Any] | None = None,
        strip_subtitle_batch_prefix: bool = False,
    ) -> dict[str, str]:
        """Invoke `_translate_items_individually` with the original 3-arg signature for monkeypatch compatibility."""
        timing_token = _ACTIVE_TIMING.set(timing)
        prefix_token = _STRIP_SUBTITLE_PREFIX.set(strip_subtitle_batch_prefix)
        try:
            return await self._translate_items_individually(items, mode, options)
        finally:
            _STRIP_SUBTITLE_PREFIX.reset(prefix_token)
            _ACTIVE_TIMING.reset(timing_token)

    async def translate_batch(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
        *,
        timing: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        total_start = time.perf_counter()
        stats = _ensure_timing_stats(timing)
        stats["total_items"] = len(items)

        try:
            t_skip = time.perf_counter()
            skipped_translations, translatable_items = split_skippable_items(
                items, mode, should_skip_translation
            )
            stats["skip_ms"] += (time.perf_counter() - t_skip) * 1000.0
            stats["skipped_count"] = len(skipped_translations)
            if not translatable_items:
                return skipped_translations

            profile = self.translation_profile(options)
            t_cache = time.perf_counter()
            cached_results, uncached_items = await self._lookup_batch_cache(translatable_items, mode, profile)
            stats["cache_lookup_ms"] += (time.perf_counter() - t_cache) * 1000.0
            stats["cache_hits"] = len(cached_results)
            stats["cache_misses"] = len(uncached_items)
            if cached_results:
                logger.info("Batch cache: %d hits, %d misses", len(cached_results), len(uncached_items))
            if not uncached_items:
                cached_results.update(skipped_translations)
                return cached_results

            t_dedup = time.perf_counter()
            norm_groups, _norm_key, unique_items = self._deduplicate_items(uncached_items)
            stats["dedup_ms"] += (time.perf_counter() - t_dedup) * 1000.0
            stats["unique_uncached"] = len(unique_items)

            if mode in ("explain", "subtitle") and len(unique_items) == 1:
                unique_results = await self._call_individual(
                    unique_items,
                    mode,
                    options,
                    timing=stats,
                    strip_subtitle_batch_prefix=(mode == "subtitle"),
                )
            else:
                chunks = self._chunk_items(unique_items, settings.MAX_BATCH_CHARS)
                logger.info(
                    "Batch split into %d chunk(s) for %d unique uncached items (%d total uncached)",
                    len(chunks), len(unique_items), len(uncached_items),
                )
                unique_results = {}
                parse_failed_ids: set[str] = set()
                for chunk in chunks:
                    parsed = await self._generate_and_parse_chunk(
                        chunk, mode, options, timing=stats
                    )
                    if parsed is None:
                        parse_failed_ids.update(item.id for item in chunk)
                        t_fb = time.perf_counter()
                        stats["fallback_items"] += len(chunk)
                        stats["extra_llm_calls"] += len(chunk)
                        unique_results.update(
                            await self._call_individual(chunk, mode, options, timing=stats)
                        )
                        stats["fallback_ms"] += (time.perf_counter() - t_fb) * 1000.0
                        continue
                    chunk_results, chunk_cache_entries = self._process_parsed_chunk(
                        chunk, parsed, mode, profile, timing=stats
                    )
                    unique_results.update(chunk_results)
                    await self._cache_batch_entries(chunk_cache_entries, timing=stats)

                missing_items = [item for item in unique_items if item.id not in unique_results]
                if missing_items:
                    t_fb = time.perf_counter()
                    retryable = [item for item in missing_items if item.id not in parse_failed_ids]
                    if len(retryable) > 1:
                        unique_results.update(
                            await self._retry_missing_as_batches(
                                retryable, mode, profile, options, timing=stats
                            )
                        )
                    still_missing = [item for item in missing_items if item.id not in unique_results]
                    if still_missing:
                        stats["fallback_items"] += len(still_missing)
                        stats["extra_llm_calls"] += len(still_missing)
                        unique_results.update(
                            await self._call_individual(
                                still_missing, mode, options, timing=stats
                            )
                        )
                    stats["fallback_ms"] += (time.perf_counter() - t_fb) * 1000.0

            translated_results = {
                dup.id: (rep_val if (rep_val := unique_results.get(group[0].id)) is not None else dup.text)
                for group in norm_groups.values()
                for dup in group
            }
            translated_results.update(cached_results)
            translated_results.update(skipped_translations)
            return translated_results
        finally:
            self.last_timing = _finalize_timing_stats(stats, total_start)

    def _deduplicate_items(self, items: list[TranslateItem]):
        return _deduplicate_items(items)

    def _build_micro_chunks(self, unique_items: list[TranslateItem], micro_batch_size: int | None):
        return _build_micro_chunks(
            unique_items, micro_batch_size, max_chars=settings.MAX_BATCH_CHARS, chunk_fn=self._chunk_items
        )

    async def translate_batch_stream(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
        *,
        micro_batch_size: int | None = None,
        timing: dict[str, Any] | None = None,
    ) -> AsyncIterator[list[tuple[str, str, bool]]]:
        """Stream translated items in progressive waves: (item_id, translated_text, is_cached)."""
        total_start = time.perf_counter()
        stats = _ensure_timing_stats(timing)
        stats["total_items"] = len(items)

        try:
            t_skip = time.perf_counter()
            skipped_translations, translatable_items = split_skippable_items(
                items, mode, should_skip_translation
            )
            stats["skip_ms"] += (time.perf_counter() - t_skip) * 1000.0
            stats["skipped_count"] = len(skipped_translations)

            profile = self.translation_profile(options)
            cached_results: dict[str, str] = {}
            uncached_items: list[TranslateItem] = []
            norm_groups: dict[str, list[TranslateItem]] = {}
            item_norm_key: dict[str, str] = {}
            unique_items: list[TranslateItem] = []

            if translatable_items:
                t_dedup = time.perf_counter()
                norm_groups, item_norm_key, unique_translatable = self._deduplicate_items(
                    translatable_items
                )
                stats["dedup_ms"] += (time.perf_counter() - t_dedup) * 1000.0

                t_cache = time.perf_counter()
                cached_unique, uncached_unique = await self._lookup_batch_cache(
                    unique_translatable, mode, profile
                )
                stats["cache_lookup_ms"] += (time.perf_counter() - t_cache) * 1000.0

                for rep_item in unique_translatable:
                    group = norm_groups[item_norm_key[rep_item.id]]
                    if rep_item.id in cached_unique:
                        cached_val = cached_unique[rep_item.id]
                        for dup_item in group:
                            cached_results[dup_item.id] = cached_val
                    else:
                        unique_items.append(rep_item)
                        uncached_items.extend(group)

                stats["cache_hits"] = len(cached_results)
                stats["cache_misses"] = len(uncached_items)
                if cached_results:
                    logger.info("Batch cache: %d hits, %d misses", len(cached_results), len(uncached_items))

            wave1 = [
                (item.id, skipped_translations[item.id], False)
                if item.id in skipped_translations
                else (item.id, cached_results[item.id], True)
                for item in items
                if item.id in skipped_translations or item.id in cached_results
            ]
            if wave1:
                yield wave1
            if not unique_items:
                return

            stats["unique_uncached"] = len(unique_items)
            chunks = self._build_micro_chunks(unique_items, micro_batch_size)
            logger.info(
                "Streaming batch split into %d micro-chunk(s) for %d unique uncached items (%d total uncached)",
                len(chunks), len(unique_items), len(uncached_items),
            )

            def _expand_wave(chunk_items: list[TranslateItem], resolved: dict[str, str]):
                return [
                    (dup_item.id, resolved[rep_item.id], False)
                    for rep_item in chunk_items
                    if rep_item.id in resolved
                    for dup_item in norm_groups[item_norm_key[rep_item.id]]
                ]

            for chunk in chunks:
                if mode in ("explain", "subtitle") and len(chunk) == 1:
                    resolved = await self._call_individual(
                        chunk,
                        mode,
                        options,
                        timing=stats,
                        strip_subtitle_batch_prefix=(mode == "subtitle"),
                    )
                    if wave := _expand_wave(chunk, resolved):
                        yield wave
                    continue

                if len(chunk) > 1 and self._supports_streaming():
                    prompt, code_maps, mask_code = self._build_masked_batch_prompt(
                        chunk, mode, timing=stats
                    )
                    parser = IncrementalBatchParser(len(chunk))
                    chunk_results: dict[str, str] = {}
                    chunk_cache_entries: list[tuple[str, str, str, str]] = []
                    t_llm_start = time.perf_counter()
                    cancelled = False
                    stream_parse_failed = False

                    def _handle_ready(ready_pairs: list[tuple[int, str]]) -> list[tuple[str, str, bool]]:
                        wave_out: list[tuple[str, str, bool]] = []
                        for idx, raw_text in ready_pairs:
                            item = chunk[idx]
                            code_map = code_maps[idx] if mask_code else None
                            validated, feedback, cache_entry = self._process_single_parsed_item(
                                item, raw_text, code_map, mode, profile, timing=stats
                            )
                            resolved_val: str | None = None
                            if validated is not None:
                                resolved_val = validated
                                if cache_entry is not None:
                                    chunk_cache_entries.append(cache_entry)
                            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                                resolved_val = item.text
                            if resolved_val is not None:
                                chunk_results[item.id] = resolved_val
                                if stats["first_item_ms"] is None:
                                    stats["first_item_ms"] = (time.perf_counter() - total_start) * 1000.0
                                wave_out.extend(_expand_wave([item], {item.id: resolved_val}))
                        return wave_out

                    try:
                        async for delta in self.ollama_client.generate_stream(
                            prompt,
                            model=self.model,
                            options=_options_to_dict(options),
                            keep_alive=options.keep_alive if options else None,
                        ):
                            if delta and stats["ttft_ms"] is None:
                                stats["ttft_ms"] = (time.perf_counter() - total_start) * 1000.0
                            t_parse = time.perf_counter()
                            ready_pairs = parser.feed(delta)
                            stats["parse_ms"] += (time.perf_counter() - t_parse) * 1000.0
                            if ready_pairs:
                                if wave := _handle_ready(ready_pairs):
                                    yield wave

                        t_parse = time.perf_counter()
                        try:
                            tail_pairs = parser.finish()
                        except ValueError as exc:
                            stream_parse_failed = True
                            stats["parse_failures"] += 1
                            logger.warning(
                                "Streaming batch parsing failed (chunk of %d items): %s",
                                len(chunk),
                                exc,
                            )
                            tail_pairs = []
                        finally:
                            stats["parse_ms"] += (time.perf_counter() - t_parse) * 1000.0
                        if tail_pairs:
                            if wave := _handle_ready(tail_pairs):
                                yield wave
                    except asyncio.CancelledError:
                        cancelled = True
                        raise
                    finally:
                        stats["llm_ms"] += (time.perf_counter() - t_llm_start) * 1000.0
                        if not cancelled and chunk_cache_entries:
                            await self._cache_batch_entries(chunk_cache_entries, timing=stats)

                    if missing_items := [item for item in chunk if item.id not in chunk_results]:
                        t_fb = time.perf_counter()
                        fallback_results: dict[str, str] = {}
                        if stream_parse_failed or not parser.saw_any_marker:
                            stats["fallback_items"] += len(missing_items)
                            stats["extra_llm_calls"] += len(missing_items)
                            fallback_results.update(
                                await self._call_individual(
                                    missing_items, mode, options, timing=stats
                                )
                            )
                        elif len(missing_items) > 1:
                            fallback_results.update(
                                await self._retry_missing_as_batches(
                                    missing_items, mode, profile, options, timing=stats
                                )
                            )
                            still_missing = [item for item in missing_items if item.id not in fallback_results]
                            if still_missing:
                                stats["fallback_items"] += len(still_missing)
                                stats["extra_llm_calls"] += len(still_missing)
                                fallback_results.update(
                                    await self._call_individual(
                                        still_missing, mode, options, timing=stats
                                    )
                                )
                        else:
                            stats["fallback_items"] += len(missing_items)
                            stats["extra_llm_calls"] += len(missing_items)
                            fallback_results.update(
                                await self._call_individual(
                                    missing_items, mode, options, timing=stats
                                )
                            )
                        stats["fallback_ms"] += (time.perf_counter() - t_fb) * 1000.0
                        if wave := _expand_wave(missing_items, fallback_results):
                            yield wave
                    continue

                parsed = await self._generate_and_parse_chunk(
                    chunk, mode, options, timing=stats
                )
                if parsed is None:
                    t_fb = time.perf_counter()
                    stats["fallback_items"] += len(chunk)
                    stats["extra_llm_calls"] += len(chunk)
                    resolved = await self._call_individual(
                        chunk, mode, options, timing=stats
                    )
                    stats["fallback_ms"] += (time.perf_counter() - t_fb) * 1000.0
                    if wave := _expand_wave(chunk, resolved):
                        yield wave
                    continue
                chunk_results, chunk_cache_entries = self._process_parsed_chunk(
                    chunk, parsed, mode, profile, timing=stats
                )
                await self._cache_batch_entries(chunk_cache_entries, timing=stats)
                if resolved_items := [item for item in chunk if item.id in chunk_results]:
                    if wave := _expand_wave(resolved_items, chunk_results):
                        yield wave
                if missing_items := [item for item in chunk if item.id not in chunk_results]:
                    t_fb = time.perf_counter()
                    fallback_results: dict[str, str] = {}
                    if len(missing_items) > 1:
                        fallback_results.update(
                            await self._retry_missing_as_batches(
                                missing_items, mode, profile, options, timing=stats
                            )
                        )
                    still_missing = [item for item in missing_items if item.id not in fallback_results]
                    if still_missing:
                        stats["fallback_items"] += len(still_missing)
                        stats["extra_llm_calls"] += len(still_missing)
                        fallback_results.update(
                            await self._call_individual(
                                still_missing, mode, options, timing=stats
                            )
                        )
                    stats["fallback_ms"] += (time.perf_counter() - t_fb) * 1000.0
                    if wave := _expand_wave(missing_items, fallback_results):
                        yield wave
        finally:
            self.last_timing = _finalize_timing_stats(stats, total_start)

    def _chunk_items(self, items: list[TranslateItem], max_chars: int) -> list[list[TranslateItem]]:
        return _chunk_items(items, max_chars)

    def _parse_batch_result(self, raw_result: str, expected_count: int) -> dict[int, str]:
        return _parse_batch_result(raw_result, expected_count)

    def _sanitize_model_output(self, original_text: str, translated_text: str) -> str | None:
        return sanitize_model_output(original_text, translated_text, restore_fn=_restore_inline_code_spans)

    def _check_equality(self, original_text: str, translated_text: str) -> bool:
        return check_equality(original_text, translated_text)

    def _check_untranslated(self, translated_text: str) -> str | None:
        return check_untranslated(translated_text)

    def _check_chinese_chars(self, translated_text: str) -> str | None:
        return check_chinese_chars(translated_text)

    def _check_technical_tokens(self, original_text: str, translated_text: str) -> str | None:
        return check_technical_tokens(original_text, translated_text, normalize_fn=_normalize_code_spacing)

    def _run_qa_pipeline(
        self,
        original_text: str,
        translated_text: str | None,
        mode: str | None = None,
        *,
        skip_leak_check: bool = False,
    ) -> tuple[str | None, str | None]:
        return run_qa_pipeline(
            original_text,
            translated_text,
            mode=mode,
            skip_leak_check=skip_leak_check,
            check_equality_fn=self._check_equality,
            check_chinese_chars_fn=self._check_chinese_chars,
            check_technical_tokens_fn=self._check_technical_tokens,
            check_untranslated_fn=self._check_untranslated,
        )

    async def _translate_items_individually(
        self,
        items: list[TranslateItem],
        mode: str,
        options: OllamaOptionsPayload | None = None,
    ) -> dict[str, str]:
        """Translate items one by one as fallback after cache/skip filtering."""
        timing = _ACTIVE_TIMING.get()
        strip_subtitle_batch_prefix = _STRIP_SUBTITLE_PREFIX.get()
        resolved_profile = self.translation_profile(options)
        results: dict[str, str] = {}
        cache_entries: list[tuple[str, str, str, str]] = []
        try:
            for item in items:
                try:
                    t_build = time.perf_counter()
                    prompt_text, code_map = (
                        _mask_inline_code(item.text) if mode in ("translate", "subtitle") else (item.text, {})
                    )
                    prompt = build_prompt(text=prompt_text, mode=mode)
                    if timing is not None:
                        timing["prompt_build_ms"] += (time.perf_counter() - t_build) * 1000.0
                    result = await self._generate(prompt, options, timing=timing)
                    if strip_subtitle_batch_prefix:
                        result = _strip_single_subtitle_batch_prefix(item.text, result)
                    t_qa = time.perf_counter()
                    unmasked = _unmask_inline_code(result, code_map) or ""
                    sanitized = self._sanitize_model_output(original_text=item.text, translated_text=unmasked)
                    glossary_sink = [0.0]
                    glossary_token = set_glossary_timing_sink(glossary_sink) if timing is not None else None
                    try:
                        validated, feedback = self._run_qa_pipeline(
                            item.text, sanitized, mode=mode, skip_leak_check=True
                        )
                    finally:
                        if glossary_token is not None:
                            reset_glossary_timing_sink(glossary_token)
                    if timing is not None:
                        total_qa_ms = (time.perf_counter() - t_qa) * 1000.0
                        timing["glossary_ms"] += glossary_sink[0]
                        timing["qa_ms"] += max(0.0, total_qa_ms - glossary_sink[0])
                    results[item.id] = validated or item.text
                    if validated is not None:
                        cache_entries.append((item.text, mode, validated, resolved_profile))
                    elif feedback == UNCHANGED_RESULT_FEEDBACK:
                        _record_qa_reject(timing, feedback)
                        logger.info("Single item unchanged id=%s; keeping the original text.", item.id)
                    elif feedback:
                        _record_qa_reject(timing, feedback)
                        logger.warning("Single item QA rejected id=%s: %s", item.id, feedback)
                except OllamaError:
                    raise
                except Exception as exc:
                    logger.warning("Single item translation failed for id=%s: %s", item.id, exc)
                    results[item.id] = item.text
        finally:
            await self._cache_batch_entries(cache_entries, timing=timing)
        return results
