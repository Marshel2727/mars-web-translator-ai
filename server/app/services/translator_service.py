from collections.abc import AsyncIterator
import logging

from app.clients.ollama_client import OllamaClient, OllamaError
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
    lookup_batch_cache,
    split_skippable_items,
)
from app.utils.language_detector import detect_language, should_skip_translation  # noqa: F401

logger = logging.getLogger(__name__)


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

    def translation_profile(self, options: OllamaOptionsPayload | None = None) -> str:
        return get_translation_profile(self.model, options)

    async def _generate(
        self, prompt: str, options: OllamaOptionsPayload | None = None
    ) -> str:
        return await self.ollama_client.generate(
            prompt,
            model=self.model,
            options=_options_to_dict(options),
            keep_alive=options.keep_alive if options else None,
        )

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

    def _process_parsed_chunk(
        self,
        chunk: list[TranslateItem],
        parsed_results: dict[int, str],
        mode: str,
        profile: str,
    ) -> tuple[dict[str, str], list[tuple[str, str, str, str]]]:
        """Sanitize and QA-validate parsed batch outputs for one chunk."""
        chunk_results: dict[str, str] = {}
        cache_entries: list[tuple[str, str, str, str]] = []
        for idx, text in parsed_results.items():
            item = chunk[idx]
            sanitized = self._sanitize_model_output(original_text=item.text, translated_text=text)
            validated, feedback = self._run_qa_pipeline(
                item.text, sanitized, mode=mode, skip_leak_check=True
            )
            if validated is not None:
                chunk_results[item.id] = validated
                cache_entries.append((item.text, mode, validated, profile))
            elif feedback == UNCHANGED_RESULT_FEEDBACK:
                chunk_results[item.id] = item.text
            elif feedback:
                logger.warning("Batch QA rejected item id=%s: %s", item.id, feedback)
        return chunk_results, cache_entries

    async def _cache_batch_entries(self, entries: list[tuple[str, str, str, str]]) -> None:
        if not entries:
            return
        try:
            await self.cache.set_batch(entries)
        except Exception as exc:
            logger.warning("Failed to cache batch results: %s", exc)

    async def _generate_and_parse_chunk(
        self, chunk: list[TranslateItem], mode: str, options: OllamaOptionsPayload | None
    ) -> dict[int, str] | None:
        prompt = build_batch_translate_prompt(
            items=[{"id": item.id, "text": item.text} for item in chunk], mode=mode
        )
        raw_result = await self._generate(prompt, options)
        try:
            return self._parse_batch_result(raw_result, len(chunk))
        except ValueError as exc:
            logger.warning("Batch translation list parsing failed (chunk of %d items): %s", len(chunk), exc)
            logger.debug("Raw model output for failed batch chunk:\n%s", raw_result)
            return None

    async def translate_batch(
        self, items: list[TranslateItem], mode: str, options: OllamaOptionsPayload | None = None
    ) -> dict[str, str]:
        skipped_translations, translatable_items = split_skippable_items(
            items, mode, should_skip_translation
        )
        if not translatable_items:
            return skipped_translations

        profile = self.translation_profile(options)
        cached_results, uncached_items = await self._lookup_batch_cache(translatable_items, mode, profile)
        if cached_results:
            logger.info("Batch cache: %d hits, %d misses", len(cached_results), len(uncached_items))
        if not uncached_items:
            cached_results.update(skipped_translations)
            return cached_results

        norm_groups, _norm_key, unique_items = self._deduplicate_items(uncached_items)
        if mode == "explain" and len(unique_items) == 1:
            unique_results = await self._translate_items_individually(unique_items, mode, options)
        else:
            chunks = self._chunk_items(unique_items, settings.MAX_BATCH_CHARS)
            logger.info(
                "Batch split into %d chunk(s) for %d unique uncached items (%d total uncached)",
                len(chunks), len(unique_items), len(uncached_items),
            )
            unique_results = {}
            for chunk in chunks:
                parsed = await self._generate_and_parse_chunk(chunk, mode, options)
                if parsed is None:
                    unique_results.update(await self._translate_items_individually(chunk, mode, options))
                    continue
                chunk_results, chunk_cache_entries = self._process_parsed_chunk(chunk, parsed, mode, profile)
                unique_results.update(chunk_results)
                await self._cache_batch_entries(chunk_cache_entries)

            missing_items = [item for item in unique_items if item.id not in unique_results]
            if missing_items:
                unique_results.update(await self._translate_items_individually(missing_items, mode, options))

        translated_results = {
            dup.id: (rep_val if (rep_val := unique_results.get(group[0].id)) is not None else dup.text)
            for group in norm_groups.values()
            for dup in group
        }
        translated_results.update(cached_results)
        translated_results.update(skipped_translations)
        return translated_results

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
    ) -> AsyncIterator[list[tuple[str, str, bool]]]:
        """Stream translated items in progressive waves: (item_id, translated_text, is_cached)."""
        skipped_translations, translatable_items = split_skippable_items(
            items, mode, should_skip_translation
        )
        profile = self.translation_profile(options)
        cached_results: dict[str, str] = {}
        uncached_items: list[TranslateItem] = []
        if translatable_items:
            cached_results, uncached_items = await self._lookup_batch_cache(translatable_items, mode, profile)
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
        if not uncached_items:
            return

        norm_groups, item_norm_key, unique_items = self._deduplicate_items(uncached_items)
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
            if mode == "explain" and len(chunk) == 1:
                if wave := _expand_wave(chunk, await self._translate_items_individually(chunk, mode, options)):
                    yield wave
                continue
            parsed = await self._generate_and_parse_chunk(chunk, mode, options)
            if parsed is None:
                if wave := _expand_wave(chunk, await self._translate_items_individually(chunk, mode, options)):
                    yield wave
                continue
            chunk_results, chunk_cache_entries = self._process_parsed_chunk(chunk, parsed, mode, profile)
            await self._cache_batch_entries(chunk_cache_entries)
            if resolved_items := [item for item in chunk if item.id in chunk_results]:
                if wave := _expand_wave(resolved_items, chunk_results):
                    yield wave
            if missing_items := [item for item in chunk if item.id not in chunk_results]:
                if wave := _expand_wave(missing_items, await self._translate_items_individually(missing_items, mode, options)):
                    yield wave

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
        resolved_profile = self.translation_profile(options)
        results: dict[str, str] = {}
        cache_entries: list[tuple[str, str, str, str]] = []
        try:
            for item in items:
                try:
                    prompt_text, code_map = (
                        _mask_inline_code(item.text) if mode in ("translate", "subtitle") else (item.text, {})
                    )
                    result = await self._generate(build_prompt(text=prompt_text, mode=mode), options)
                    unmasked = _unmask_inline_code(result, code_map) or ""
                    sanitized = self._sanitize_model_output(original_text=item.text, translated_text=unmasked)
                    validated, feedback = self._run_qa_pipeline(
                        item.text, sanitized, mode=mode, skip_leak_check=True
                    )
                    results[item.id] = validated or item.text
                    if validated is not None:
                        cache_entries.append((item.text, mode, validated, resolved_profile))
                    elif feedback == UNCHANGED_RESULT_FEEDBACK:
                        logger.info("Single item unchanged id=%s; keeping the original text.", item.id)
                    elif feedback:
                        logger.warning("Single item QA rejected id=%s: %s", item.id, feedback)
                except OllamaError:
                    raise
                except Exception as exc:
                    logger.warning("Single item translation failed for id=%s: %s", item.id, exc)
                    results[item.id] = item.text
        finally:
            await self._cache_batch_entries(cache_entries)
        return results
