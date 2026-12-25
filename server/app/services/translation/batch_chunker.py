from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import re
from typing import Any

from app.core.config import settings
from app.schemas.translate import TranslateItem

logger = logging.getLogger(__name__)

BATCH_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s*(.*)")
_STREAM_BATCH_LINE_RE = re.compile(r"^\s*\[(\d+)\](?:\s+(.*)|\s*$)")
_ITEM_WRAPPER_OVERHEAD = len('<item index="10"></item>\n')
_SECOND_ITEM_RE = re.compile(r"^\s*\[2\](?:\s|$)", re.MULTILINE)


def _xml_escaped_len(text: str) -> int:
    return (
        len(text)
        + text.count("&") * 4
        + text.count("<") * 3
        + text.count(">") * 3
    )


def split_skippable_items(
    items: list[TranslateItem],
    mode: str,
    should_skip_fn: Callable[[str], bool],
) -> tuple[dict[str, str], list[TranslateItem]]:
    """Partition items into pass-through skipped items and items needing translation."""
    skipped = {
        item.id: item.text
        for item in items
        if mode in ("translate", "subtitle") and should_skip_fn(item.text)
    }
    translatable = [item for item in items if item.id not in skipped]
    return skipped, translatable


async def lookup_batch_cache(
    cache: Any,
    items: list[TranslateItem],
    mode: str,
    profile: str,
) -> tuple[dict[str, str], list[TranslateItem]]:
    """Look up cached translations in one query when supported, with per-item fallback."""
    cached_results: dict[str, str] = {}
    uncached_items: list[TranslateItem] = []

    batch_cached: dict[str, str] | None = None
    if hasattr(cache, "get_batch"):
        try:
            batch_cached = await cache.get_batch(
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
            cached = await cache.get(item.text, mode, profile)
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


def _deduplicate_items(
    items: list[TranslateItem],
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


def _chunk_items(
    items: list[TranslateItem],
    max_chars: int,
) -> list[list[TranslateItem]]:
    """Split items into chunks where total text length <= max_chars per chunk."""
    if max_chars <= 0:
        raise ValueError("Ukuran chunk harus lebih dari nol.")

    chunks: list[list[TranslateItem]] = []
    current_chunk: list[TranslateItem] = []
    current_len = 0
    for item in items:
        item_len = _ITEM_WRAPPER_OVERHEAD + _xml_escaped_len(item.text)
        if current_chunk and current_len + item_len > max_chars:
            chunks.append(current_chunk)
            current_chunk = []
            current_len = 0
        current_chunk.append(item)
        current_len += item_len
    if current_chunk:
        chunks.append(current_chunk)
    return chunks


def _build_micro_chunks(
    unique_items: list[TranslateItem],
    micro_batch_size: int | None,
    *,
    max_chars: int | None = None,
    chunk_fn: Callable[[list[TranslateItem], int], list[list[TranslateItem]]] | None = None,
) -> list[list[TranslateItem]]:
    """Split unique items by both micro_batch_size (when set) and max_chars."""
    limit = settings.MAX_BATCH_CHARS if max_chars is None else max_chars
    chunker = chunk_fn or _chunk_items
    if micro_batch_size is not None and micro_batch_size > 0:
        chunks: list[list[TranslateItem]] = []
        for idx in range(0, len(unique_items), micro_batch_size):
            slice_items = unique_items[idx : idx + micro_batch_size]
            chunks.extend(chunker(slice_items, limit))
        return chunks
    return chunker(unique_items, limit)


def _parse_batch_result(
    raw_result: str,
    expected_count: int,
) -> dict[int, str]:
    """Parse numbered `[n]` batch model output into a zero-based index mapping."""
    results: dict[int, str] = {}
    current_idx: int | None = None
    current_lines: list[str] = []

    def flush_current() -> None:
        if current_idx is None:
            return
        text = "\n".join(current_lines).strip()
        if text:
            results[current_idx] = text

    stripped_raw = raw_result.lstrip()
    if (
        expected_count >= 2
        and stripped_raw
        and not stripped_raw.startswith("[")
        and _SECOND_ITEM_RE.search(stripped_raw)
    ):
        # Rescue outputs where the model continued directly after prompt prefill `OUTPUT:\n[1]`.
        raw_to_parse = f"[1] {stripped_raw}"
    else:
        raw_to_parse = raw_result.strip()

    for line in raw_to_parse.strip().split("\n"):
        match = BATCH_LINE_RE.match(line)
        if match:
            flush_current()
            idx = int(match.group(1)) - 1
            if 0 <= idx < expected_count:
                current_idx = idx
                current_lines = [match.group(2).strip()]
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


class IncrementalBatchParser:
    """Incrementally parse streamed `[n]` batch deltas into `(zero_based_idx, raw_text)` pairs."""

    def __init__(self, expected_count: int) -> None:
        self.expected_count = expected_count
        self._line_buf: str = ""
        self._current_idx: int | None = None
        self._current_lines: list[str] = []
        self._emitted_indices: set[int] = set()
        self._pending_leading_lines: list[str] = []
        self._saw_any_marker: bool = False

    @property
    def saw_any_marker(self) -> bool:
        return self._saw_any_marker

    @property
    def emitted_count(self) -> int:
        return len(self._emitted_indices)

    def _flush_current(self) -> list[tuple[int, str]]:
        if self._current_idx is None:
            return []
        idx = self._current_idx
        text = "\n".join(self._current_lines).strip()
        self._current_idx = None
        self._current_lines = []
        if text:
            self._emitted_indices.add(idx)
            return [(idx, text)]
        return []

    def _consume_line(self, line: str) -> list[tuple[int, str]]:
        match = _STREAM_BATCH_LINE_RE.match(line)
        if match:
            idx = int(match.group(1)) - 1
            if (
                0 <= idx < self.expected_count
                and idx not in self._emitted_indices
                and (self._current_idx is None or idx > self._current_idx)
            ):
                self._saw_any_marker = True
                ready: list[tuple[int, str]] = []
                if self._current_idx is not None:
                    ready.extend(self._flush_current())
                elif idx == 1 and self._pending_leading_lines:
                    # Rescue outputs where the model continued directly after `OUTPUT:\n[1]`.
                    lead_text = "\n".join(self._pending_leading_lines).strip()
                    self._pending_leading_lines.clear()
                    if lead_text:
                        self._emitted_indices.add(0)
                        ready.append((0, lead_text))
                elif idx == 0:
                    self._pending_leading_lines.clear()
                rest = match.group(2)
                self._current_idx = idx
                self._current_lines = [rest.strip()] if rest else []
                return ready

        if self._current_idx is not None:
            self._current_lines.append(line.rstrip())
        elif line.strip():
            self._pending_leading_lines.append(line.rstrip())
        return []

    def feed(self, delta: str) -> list[tuple[int, str]]:
        if not delta:
            return []
        self._line_buf += delta
        ready: list[tuple[int, str]] = []
        while "\n" in self._line_buf:
            line, self._line_buf = self._line_buf.split("\n", 1)
            ready.extend(self._consume_line(line.rstrip("\r")))
        return ready

    def finish(self) -> list[tuple[int, str]]:
        ready: list[tuple[int, str]] = []
        if self._line_buf:
            tail = self._line_buf.rstrip("\r")
            self._line_buf = ""
            ready.extend(self._consume_line(tail))
        ready.extend(self._flush_current())

        if not self._saw_any_marker:
            if self.expected_count == 1 and self._pending_leading_lines:
                lead_text = "\n".join(self._pending_leading_lines).strip()
                self._pending_leading_lines.clear()
                if lead_text:
                    self._emitted_indices.add(0)
                    return [(0, lead_text)]
            raise ValueError("Model tidak mengembalikan format yang valid.")

        if self.emitted_count == 0:
            raise ValueError("Model tidak mengembalikan format yang valid.")

        return ready
