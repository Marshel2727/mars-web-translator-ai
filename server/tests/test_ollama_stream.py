import asyncio
import json
from collections.abc import AsyncIterator, Callable
from unittest.mock import AsyncMock

import httpx
import pytest

from app.clients.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaHTTPError,
    OllamaModelError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from app.core.config import settings


class _FakeStreamResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        lines: list[str | BaseException] | None = None,
        body: bytes = b"",
        line_factory: Callable[[], AsyncIterator[str]] | None = None,
    ):
        self.status_code = status_code
        self._lines = lines or []
        self._body = body
        self._line_factory = line_factory
        self.closed = False

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self) -> AsyncIterator[str]:
        if self._line_factory is not None:
            async for item in self._line_factory():
                yield item
            return
        for item in self._lines:
            if isinstance(item, BaseException):
                raise item
            yield item


class _StreamContextManager:
    def __init__(self, outcome: _FakeStreamResponse | BaseException):
        self._outcome = outcome
        self.entered = False
        self.exited = False

    async def __aenter__(self) -> _FakeStreamResponse:
        self.entered = True
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        return self._outcome

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        self.exited = True
        if isinstance(self._outcome, _FakeStreamResponse):
            self._outcome.closed = True
        return False


class _FakeStreamHttpClient:
    def __init__(self, outcomes: list[_FakeStreamResponse | BaseException]):
        self._outcomes = list(outcomes)
        self.calls: list[dict] = []
        self.contexts: list[_StreamContextManager] = []

    def stream(self, method: str, url: str, json=None):
        self.calls.append({"method": method, "url": url, "json": json})
        outcome = self._outcomes.pop(0)
        ctx = _StreamContextManager(outcome)
        self.contexts.append(ctx)
        return ctx


def _ndjson(obj: dict) -> str:
    return json.dumps(obj)


@pytest.mark.asyncio
async def test_generate_stream_yields_deltas_and_records_stats(monkeypatch):
    lines = [
        "",
        "   ",
        _ndjson({"response": "[1] ", "done": False}),
        _ndjson({"response": "", "done": False}),
        _ndjson({"response": "Halo", "done": False}),
        _ndjson(
            {
                "response": " dunia",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 42,
                "prompt_eval_duration": 150_000_000,
                "eval_count": 20,
                "eval_duration": 500_000_000,
                "load_duration": 10_000_000,
                "total_duration": 700_000_000,
            }
        ),
    ]
    fake = _FakeStreamHttpClient([_FakeStreamResponse(lines=lines)])
    client = OllamaClient(model="custom-model:latest")
    monkeypatch.setattr(client, "client", lambda: fake)

    deltas = [
        chunk
        async for chunk in client.generate_stream(
            "Hello world",
            response_format="json",
            options={"temperature": 0.2, "num_predict": 128, "ignored_key": 999},
            keep_alive="10m",
        )
    ]

    assert deltas == ["[1] ", "Halo", " dunia"]
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["method"] == "POST"
    assert sent["url"].endswith("/api/generate")
    assert sent["json"]["stream"] is True
    assert sent["json"]["think"] is False
    assert sent["json"]["model"] == "custom-model:latest"
    assert sent["json"]["keep_alive"] == "10m"
    assert sent["json"]["format"] == "json"
    assert sent["json"]["options"]["temperature"] == 0.2
    assert sent["json"]["options"]["num_predict"] == 128
    assert sent["json"]["options"]["num_ctx"] == settings.DEFAULT_NUM_CTX
    assert "ignored_key" not in sent["json"]["options"]

    stats = client.last_generate_stats
    assert stats is not None
    assert OllamaClient.current_generate_stats() == stats
    assert stats["model"] == "custom-model:latest"
    assert stats["retry_count"] == 0
    assert isinstance(stats["first_token_ms"], float)
    assert stats["first_token_ms"] >= 0
    assert stats["tok_per_sec"] == 40.0
    assert stats["prompt_eval_count"] == 42
    assert stats["eval_count"] == 20
    assert stats["load_duration_ns"] == 10_000_000
    assert stats["prompt_eval_duration_ns"] == 150_000_000
    assert stats["eval_duration_ns"] == 500_000_000
    assert stats["total_duration_ns"] == 700_000_000
    assert stats["done_reason"] == "stop"
    expected_keys = {
        "model",
        "elapsed_ms",
        "queue_wait_ms",
        "http_elapsed_ms",
        "first_token_ms",
        "retry_count",
        "prompt_eval_count",
        "eval_count",
        "eval_duration_ns",
        "load_duration_ns",
        "prompt_eval_duration_ns",
        "total_duration_ns",
        "done_reason",
        "tok_per_sec",
    }
    assert set(stats.keys()) == expected_keys
    assert fake.contexts[0].exited is True


@pytest.mark.asyncio
async def test_generate_stream_retries_connect_error_before_first_token(monkeypatch):
    req = httpx.Request("POST", "http://ollama.test/api/generate")
    fake = _FakeStreamHttpClient(
        [
            httpx.ConnectError("offline", request=req),
            _FakeStreamResponse(
                lines=[
                    _ndjson({"response": "ok", "done": True, "done_reason": "stop"}),
                ]
            ),
        ]
    )
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    deltas = [chunk async for chunk in client.generate_stream("hi")]

    assert deltas == ["ok"]
    assert len(fake.calls) == 2
    sleep.assert_awaited_once_with(1.0)
    assert client.last_generate_stats is not None
    assert client.last_generate_stats["retry_count"] == 1


@pytest.mark.asyncio
async def test_generate_stream_retries_http_503_before_first_token(monkeypatch):
    fake = _FakeStreamHttpClient(
        [
            _FakeStreamResponse(status_code=503, body=b"temporarily unavailable"),
            _FakeStreamResponse(
                lines=[
                    _ndjson({"response": "recovered", "done": True, "done_reason": "stop"}),
                ]
            ),
        ]
    )
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    deltas = [chunk async for chunk in client.generate_stream("hi")]

    assert deltas == ["recovered"]
    assert len(fake.calls) == 2
    sleep.assert_awaited_once_with(1.0)
    assert client.last_generate_stats is not None
    assert client.last_generate_stats["retry_count"] == 1
    assert fake.contexts[0].exited is True


@pytest.mark.asyncio
async def test_generate_stream_non_retryable_http_errors_and_exhaustion(monkeypatch):
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    fake_404 = _FakeStreamHttpClient([_FakeStreamResponse(status_code=404, body=b"missing model")])
    monkeypatch.setattr(client, "client", lambda: fake_404)
    with pytest.raises(OllamaModelError) as exc_404:
        async for _ in client.generate_stream("hi"):
            pass
    assert exc_404.value.status_code == 404
    assert len(fake_404.calls) == 1
    sleep.assert_not_awaited()

    fake_500 = _FakeStreamHttpClient([_FakeStreamResponse(status_code=500, body=b"boom")])
    monkeypatch.setattr(client, "client", lambda: fake_500)
    with pytest.raises(OllamaHTTPError) as exc_500:
        async for _ in client.generate_stream("hi"):
            pass
    assert exc_500.value.status_code == 500
    assert len(fake_500.calls) == 1
    sleep.assert_not_awaited()

    fake_503 = _FakeStreamHttpClient(
        [
            _FakeStreamResponse(status_code=503, body=b"busy"),
            _FakeStreamResponse(status_code=503, body=b"busy"),
            _FakeStreamResponse(status_code=503, body=b"busy"),
        ]
    )
    monkeypatch.setattr(client, "client", lambda: fake_503)
    with pytest.raises(OllamaHTTPError) as exc_503:
        async for _ in client.generate_stream("hi"):
            pass
    assert exc_503.value.status_code == 503
    assert len(fake_503.calls) == 3
    assert sleep.await_count == 2


@pytest.mark.asyncio
async def test_generate_stream_network_error_after_first_token_does_not_retry(monkeypatch):
    req = httpx.Request("POST", "http://ollama.test/api/generate")
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    for error in (
        httpx.RemoteProtocolError("peer closed", request=req),
        httpx.ConnectError("reset", request=req),
    ):
        fake = _FakeStreamHttpClient(
            [
                _FakeStreamResponse(
                    lines=[
                        _ndjson({"response": "Halo", "done": False}),
                        error,
                    ]
                )
            ]
        )
        monkeypatch.setattr(client, "client", lambda: fake)
        collected: list[str] = []
        with pytest.raises(OllamaUnavailableError):
            async for chunk in client.generate_stream("hi"):
                collected.append(chunk)
        assert collected == ["Halo"]
        assert len(fake.calls) == 1
        sleep.assert_not_awaited()

    fake_timeout = _FakeStreamHttpClient(
        [
            _FakeStreamResponse(
                lines=[
                    _ndjson({"response": "Halo", "done": False}),
                    httpx.ReadTimeout("slow", request=req),
                ]
            )
        ]
    )
    monkeypatch.setattr(client, "client", lambda: fake_timeout)
    collected = []
    with pytest.raises(OllamaTimeoutError):
        async for chunk in client.generate_stream("hi"):
            collected.append(chunk)
    assert collected == ["Halo"]
    assert len(fake_timeout.calls) == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_generate_stream_mid_stream_error_and_invalid_json(monkeypatch):
    client = OllamaClient()

    fake_err = _FakeStreamHttpClient(
        [
            _FakeStreamResponse(
                lines=[
                    _ndjson({"response": "Halo", "done": False}),
                    _ndjson({"error": "model crashed"}),
                ]
            )
        ]
    )
    monkeypatch.setattr(client, "client", lambda: fake_err)
    collected: list[str] = []
    with pytest.raises(OllamaError, match="model crashed"):
        async for chunk in client.generate_stream("hi"):
            collected.append(chunk)
    assert collected == ["Halo"]

    for bad_line in ("not valid json", "[1, 2, 3]"):
        fake_bad = _FakeStreamHttpClient([_FakeStreamResponse(lines=[bad_line])])
        monkeypatch.setattr(client, "client", lambda: fake_bad)
        with pytest.raises(OllamaError, match="Respons JSON dari Ollama tidak valid."):
            async for _ in client.generate_stream("hi"):
                pass


@pytest.mark.asyncio
async def test_generate_stream_clean_eof_without_done_records_partial_stats(monkeypatch):
    fake = _FakeStreamHttpClient(
        [_FakeStreamResponse(lines=[_ndjson({"response": "partial", "done": False})])]
    )
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)

    deltas = [chunk async for chunk in client.generate_stream("hi")]

    assert deltas == ["partial"]
    stats = client.last_generate_stats
    assert stats is not None
    assert stats["done_reason"] is None
    assert isinstance(stats["first_token_ms"], float)
    assert OllamaClient.current_generate_stats() == stats


@pytest.mark.asyncio
async def test_generate_stream_early_aclose_and_cancel_release_semaphore(monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_MAX_CONCURRENCY", 1)
    OllamaClient._semaphores.clear()
    try:
        gate = asyncio.Event()
        first_emitted = asyncio.Event()

        async def slow_lines() -> AsyncIterator[str]:
            yield _ndjson({"response": "first", "done": False})
            first_emitted.set()
            await gate.wait()
            yield _ndjson({"response": "second", "done": True})

        fake = _FakeStreamHttpClient(
            [
                _FakeStreamResponse(line_factory=slow_lines),
                _FakeStreamResponse(
                    lines=[_ndjson({"response": "next", "done": True, "done_reason": "stop"})]
                ),
            ]
        )
        client = OllamaClient()
        monkeypatch.setattr(client, "client", lambda: fake)

        # 1. Early aclose() releases semaphore and exits httpx stream context
        stream = client.generate_stream("one")
        first = await stream.__anext__()
        assert first == "first"
        await stream.aclose()
        assert fake.contexts[0].exited is True

        next_deltas = await asyncio.wait_for(
            _collect(client.generate_stream("two")),
            timeout=1.0,
        )
        assert next_deltas == ["next"]

        # 2. Task cancellation mid-stream releases semaphore cleanly
        gate.clear()
        first_emitted.clear()
        fake2 = _FakeStreamHttpClient(
            [
                _FakeStreamResponse(line_factory=slow_lines),
                _FakeStreamResponse(
                    lines=[_ndjson({"response": "after-cancel", "done": True})]
                ),
            ]
        )
        monkeypatch.setattr(client, "client", lambda: fake2)

        async def consume_forever():
            async for _ in client.generate_stream("cancel-me"):
                pass

        task = asyncio.create_task(consume_forever())
        await asyncio.wait_for(first_emitted.wait(), timeout=1.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert fake2.contexts[0].exited is True

        after_cancel = await asyncio.wait_for(
            _collect(client.generate_stream("three")),
            timeout=1.0,
        )
        assert after_cancel == ["after-cancel"]
    finally:
        OllamaClient._semaphores.clear()


async def _collect(agen: AsyncIterator[str]) -> list[str]:
    return [chunk async for chunk in agen]
