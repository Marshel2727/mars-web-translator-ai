import asyncio
import threading
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.translate import TranslateItem
from app.services.cache_service import TranslationCacheService
from app.services.translation.batch_chunker import IncrementalBatchParser
from app.services.translator_service import TranslatorService
from conftest import TEST_API_TOKEN


class _FakeStreamingOllamaClient:
    """Minimal fake implementing generate_stream() without inheriting MagicMock."""

    def __init__(self, stream_fn, generate_fn=None):
        self._stream_fn = stream_fn
        self._generate_fn = generate_fn or AsyncMock(return_value="[1] Cadangan")

    async def generate_stream(self, prompt, *, model=None, options=None, keep_alive=None):
        async for delta in self._stream_fn(prompt, model=model, options=options, keep_alive=keep_alive):
            yield delta

    async def generate(self, prompt, *, model=None, options=None, keep_alive=None):
        return await self._generate_fn(prompt, model=model, options=options, keep_alive=keep_alive)


# ================================================================
# IncrementalBatchParser tests
# ================================================================


def test_incremental_parser_split_marker_across_deltas():
    parser = IncrementalBatchParser(expected_count=3)
    deltas = ["[1] Halo ", "dunia", "\n", "[", "2", "]", " Selamat pagi\n[", "3] ", "Sampai jumpa"]
    emitted = []
    for d in deltas:
        emitted.extend(parser.feed(d))
    # Item [1] flushes as soon as line `[2] Selamat pagi\n` completes; item [2] flushes when `[3]` line finishes.
    assert emitted == [(0, "Halo dunia")]

    tail = parser.finish()
    assert tail == [(1, "Selamat pagi"), (2, "Sampai jumpa")]
    assert parser.saw_any_marker is True
    assert parser.emitted_count == 3


def test_incremental_parser_repeated_1_vs_omitted_1_rescue():
    # Repeated [1] (matches active model behavior)
    p_repeat = IncrementalBatchParser(expected_count=2)
    out = []
    for d in ["[1] Satu\n", "[2] Dua\n"]:
        out.extend(p_repeat.feed(d))
    out.extend(p_repeat.finish())
    assert out == [(0, "Satu"), (1, "Dua")]

    # Omitted [1] (model continues directly after `OUTPUT:\n[1]`)
    p_omit = IncrementalBatchParser(expected_count=2)
    out2 = []
    for d in ["Baris satu\n", "Lanjutan satu\n", "[2] Dua\n"]:
        out2.extend(p_omit.feed(d))
    out2.extend(p_omit.finish())
    assert out2 == [(0, "Baris satu\nLanjutan satu"), (1, "Dua")]


def test_incremental_parser_monotonic_guard_and_invalid_markers():
    parser = IncrementalBatchParser(expected_count=3)
    raw_lines = [
        "[1] Pertama\n",
        "[2] Lihat contoh [1] berikut:\n",
        "[1] tetap isi item kedua\n",
        "[9] di luar batas tetap isi item kedua\n",
        "[2] duplikat tetap isi item kedua\n",
        "[3] Ketiga\n",
    ]
    out = []
    for line in raw_lines:
        out.extend(parser.feed(line))
    out.extend(parser.finish())

    assert out == [
        (0, "Pertama"),
        (
            1,
            "Lihat contoh [1] berikut:\n"
            "[1] tetap isi item kedua\n"
            "[9] di luar batas tetap isi item kedua\n"
            "[2] duplikat tetap isi item kedua",
        ),
        (2, "Ketiga"),
    ]


def test_incremental_parser_single_item_rescue_and_multi_item_error():
    p_single = IncrementalBatchParser(expected_count=1)
    assert p_single.feed("Halo dunia saja") == []
    assert p_single.finish() == [(0, "Halo dunia saja")]

    p_multi_bad = IncrementalBatchParser(expected_count=2)
    assert p_multi_bad.feed("keluaran acak tanpa penanda\n") == []
    with pytest.raises(ValueError):
        p_multi_bad.finish()


# ================================================================
# TranslatorService.translate_batch_stream() Option A tests
# ================================================================


@pytest.mark.asyncio
async def test_stream_option_a_yields_item_1_before_item_2_unmasks_and_fans_out():
    item2_gate = asyncio.Event()
    item1_received = asyncio.Event()
    seen_prompts: list[str] = []

    async def fake_stream(prompt, **kwargs):
        seen_prompts.append(prompt)
        yield "[1] Jalankan {{CODE_0}} sekarang\n"
        yield "[2] Tutup jendela\n"
        yield "[3] "
        await item2_gate.wait()
        yield "Buka pintu\n"

    service = TranslatorService()
    service.ollama_client = _FakeStreamingOllamaClient(fake_stream)

    items = [
        TranslateItem(id="a", text="Run `npm start` now"),
        TranslateItem(id="a-dup", text="Run `npm start` now"),
        TranslateItem(id="b", text="Close the window"),
        TranslateItem(id="c", text="Open the door"),
    ]

    timing: dict = {}
    with (
        patch.object(service.cache, "get_batch", new=AsyncMock(return_value={})),
        patch.object(service.cache, "set_batch", wraps=service.cache.set_batch) as set_batch_spy,
    ):
        gen = service.translate_batch_stream(items, "translate", timing=timing)
        wave1 = await anext(gen)
        item1_received.set()
        assert wave1 == [
            ("a", "Jalankan `npm start` sekarang", False),
            ("a-dup", "Jalankan `npm start` sekarang", False),
        ]
        # Item 1 already arrived while item 3 is still blocked on item2_gate.
        assert not item2_gate.is_set()
        assert set_batch_spy.await_count == 0
        assert "`npm start`" not in seen_prompts[0]
        assert "{{CODE_0}}" in seen_prompts[0]

        item2_gate.set()
        wave2 = await anext(gen)
        assert wave2 == [("b", "Tutup jendela", False)]
        wave3 = await anext(gen)
        assert wave3 == [("c", "Buka pintu", False)]

        with pytest.raises(StopAsyncIteration):
            await anext(gen)

        assert set_batch_spy.await_count == 1
        saved_entries = set_batch_spy.await_args.args[0]
        assert len(saved_entries) == 3

    assert timing["ttft_ms"] is not None and timing["ttft_ms"] >= 0
    assert timing["first_item_ms"] is not None and timing["first_item_ms"] >= 0
    assert await TranslationCacheService().get(
        "Run `npm start` now", "translate", service.translation_profile()
    ) == "Jalankan `npm start` sekarang"


@pytest.mark.asyncio
async def test_stream_option_a_recovers_qa_rejected_item_without_retranslating_item_1():
    fallback_mock = AsyncMock(return_value="Periksa {{CODE_0}} sekarang")

    async def fake_stream(prompt, **kwargs):
        yield "[1] Buka pengaturan\n"
        # Missing {{CODE_0}} triggers QA rejection for item 2 only
        yield "[2] Periksa pengaturan sekarang\n"

    service = TranslatorService()
    service.ollama_client = _FakeStreamingOllamaClient(fake_stream, generate_fn=fallback_mock)

    items = [
        TranslateItem(id="1", text="Open settings"),
        TranslateItem(id="2", text="Check `config.json` now"),
    ]
    timing: dict = {}
    with patch.object(service.cache, "get_batch", new=AsyncMock(return_value={})):
        waves = [
            wave
            async for wave in service.translate_batch_stream(items, "translate", timing=timing)
        ]

    assert waves == [
        [("1", "Buka pengaturan", False)],
        [("2", "Periksa `config.json` sekarang", False)],
    ]
    assert fallback_mock.await_count == 1
    assert timing["fallback_items"] == 1
    assert timing["extra_llm_calls"] == 1


@pytest.mark.asyncio
async def test_stream_option_a_propagates_cancellation_and_skips_cache_write():
    started = asyncio.Event()

    async def fake_stream(prompt, **kwargs):
        started.set()
        yield "[1] Satu\n"
        await asyncio.sleep(10)
        yield "[2] Dua\n"

    service = TranslatorService()
    service.ollama_client = _FakeStreamingOllamaClient(fake_stream)

    with (
        patch.object(service.cache, "get_batch", new=AsyncMock(return_value={})),
        patch.object(service.cache, "set_batch", new=AsyncMock()) as set_batch_spy,
    ):
        async def consume():
            async for _ in service.translate_batch_stream(
                [TranslateItem(id="1", text="One"), TranslateItem(id="2", text="Two")],
                "translate",
            ):
                pass

        task = asyncio.create_task(consume())
        await started.wait()
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        set_batch_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_option_a_disabled_flag_falls_back_to_generate():
    stream_called = False

    async def fake_stream(prompt, **kwargs):
        nonlocal stream_called
        stream_called = True
        yield "[1] Tidak dipakai\n[2] Tidak dipakai\n"

    gen_mock = AsyncMock(return_value="[1] Satu\n[2] Dua")
    service = TranslatorService()
    service.ollama_client = _FakeStreamingOllamaClient(fake_stream, generate_fn=gen_mock)

    with (
        patch.object(settings, "OLLAMA_STREAM_ENABLED", False),
        patch.object(service.cache, "get_batch", new=AsyncMock(return_value={})),
    ):
        waves = [
            wave
            async for wave in service.translate_batch_stream(
                [TranslateItem(id="1", text="One"), TranslateItem(id="2", text="Two")],
                "translate",
            )
        ]

    assert waves == [[("1", "Satu", False), ("2", "Dua", False)]]
    assert stream_called is False
    assert gen_mock.await_count == 1


# ================================================================
# WebSocket Option A streaming test
# ================================================================


def test_websocket_stream_option_a_emits_first_item_early_and_reports_ttft():
    gate2 = threading.Event()
    item2_waiting = threading.Event()

    async def fake_stream(prompt, **kwargs):
        yield "[1] Satu\n[2] Dua\n[3] "
        item2_waiting.set()
        while not gate2.is_set():
            await asyncio.sleep(0.005)
        yield "Tiga\n"

    fake_client = _FakeStreamingOllamaClient(fake_stream)

    with (
        patch.object(settings, "MARS_API_TOKEN", TEST_API_TOKEN),
        patch("app.services.translator_service.OllamaClient", return_value=fake_client),
    ):
        client = TestClient(app)
        with client.websocket_connect("/api/v1/ws/translate") as ws:
            ws.send_json({"action": "auth", "token": TEST_API_TOKEN})
            assert ws.receive_json()["event"] == "authenticated"
            ws.send_json(
                {
                    "action": "translate",
                    "request_id": "req-stream-a",
                    "include_timing": True,
                    "items": [
                        {"id": "1", "text": "One"},
                        {"id": "2", "text": "Two"},
                        {"id": "3", "text": "Three"},
                    ],
                }
            )

            # Item 1 arrives BEFORE gate2 releases item 3!
            msg1 = ws.receive_json()
            assert msg1["event"] == "translated_item"
            assert msg1["id"] == "1"
            assert msg1["translated_text"] == "Satu"
            assert item2_waiting.is_set()
            assert not gate2.is_set()

            gate2.set()
            msg2 = ws.receive_json()
            assert msg2["event"] == "translated_item"
            assert msg2["id"] == "2"
            assert msg2["translated_text"] == "Dua"
            msg3 = ws.receive_json()
            assert msg3["event"] == "translated_item"
            assert msg3["id"] == "3"
            assert msg3["translated_text"] == "Tiga"

            done = ws.receive_json()
            assert done["event"] == "batch_done"
            assert done["request_id"] == "req-stream-a"
            assert done["count"] == 3
            timing = done["timing"]
            assert isinstance(timing["ttft_ms"], (int, float))
            assert isinstance(timing["first_item_ms"], (int, float))
