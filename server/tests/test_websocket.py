import asyncio
import threading
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from conftest import TEST_API_TOKEN

client = TestClient(app)


def authenticate(websocket):
    websocket.send_json({"action": "auth", "token": TEST_API_TOKEN})
    response = websocket.receive_json()
    assert response["event"] == "authenticated"


def test_websocket_health():
    payload = {
        "status": "ok",
        "ollama": {"status": "ok"},
        "active_model": {
            "name": "mars-translator-qwen3:latest",
            "installed": True,
            "gpu": True,
        },
        "translation_profile": "profile",
    }
    with patch(
        "app.api.v1.endpoints.ws.get_health_payload",
        new=AsyncMock(return_value=(payload, True)),
    ):
        with client.websocket_connect("/api/v1/ws/health") as websocket:
            authenticate(websocket)
            websocket.send_json({"action": "ping", "timestamp": 123456789})
            data = websocket.receive_json()
        assert data["event"] == "pong"
        assert data["status"] == "ok"
        assert "active_model" in data
        assert "translation_profile" in data


def test_websocket_cache_stats():
    with client.websocket_connect("/api/v1/ws/cache") as websocket:
        authenticate(websocket)
        websocket.send_json({"action": "get_stats"})
        data = websocket.receive_json()
        assert data["event"] == "cache_stats"
        assert data["data"]["schema_version"] == 2


def test_websocket_translate_validates_and_forwards_options(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Halo\nBaris kedua"

    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "items": [{"id": "ws-1", "text": "Hello from websocket"}],
                "options": {
                    "num_ctx": 512,
                    "num_predict": 64,
                    "keep_alive": "15m",
                },
            }
        )
        data = websocket.receive_json()

    assert data["event"] == "translated_item"
    assert data["id"] == "ws-1"
    assert data["translated_text"] == "Halo\nBaris kedua"
    assert len(data["translation_profile"]) == 64
    call_kwargs = mock_ollama_client.generate.call_args.kwargs
    assert call_kwargs["options"]["num_ctx"] == 512
    assert call_kwargs["keep_alive"] == "15m"


def test_websocket_translate_rejects_duplicate_ids():
    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "items": [
                    {"id": "same", "text": "First item"},
                    {"id": "same", "text": "Second item"},
                ],
            }
        )
        data = websocket.receive_json()

    assert data["event"] == "error"
    assert data["code"] == "VALIDATION_ERROR"
    assert "Duplicate item IDs" in data["detail"]


def test_websocket_translate_rejects_empty_batch():
    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json({"action": "translate", "items": []})
        data = websocket.receive_json()

    assert data["event"] == "error"
    assert data["code"] == "VALIDATION_ERROR"


def test_websocket_rejects_invalid_token_with_4401():
    with pytest.raises(WebSocketDisconnect) as caught:
        with client.websocket_connect("/api/v1/ws/health") as websocket:
            websocket.send_json({"action": "auth", "token": "invalid"})
            assert websocket.receive_json()["code"] == "AUTH_INVALID"
            websocket.receive_json()
    assert caught.value.code == 4401


def test_websocket_rejects_forbidden_origin_with_4403():
    with pytest.raises(WebSocketDisconnect) as caught:
        with client.websocket_connect(
            "/api/v1/ws/health", headers={"Origin": "https://evil.example"}
        ) as websocket:
            assert websocket.receive_json()["code"] == "ORIGIN_FORBIDDEN"
            websocket.receive_json()
    assert caught.value.code == 4403


@pytest.mark.asyncio
async def test_websocket_translate_progressive_waves_and_batch_done(mock_ollama_client):
    from app.services.cache_service import TranslationCacheService
    from app.services.model_service import get_active_model
    from app.services.profile_service import get_translation_profile

    active = get_active_model()
    profile = get_translation_profile(active, None)
    await TranslationCacheService().set("Cached source", "translate", "Hasil cache", profile)

    call1_started = threading.Event()
    call2_started = threading.Event()
    gate1 = threading.Event()
    gate2 = threading.Event()
    call_count = 0

    async def gated_generate(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        current = call_count
        if current == 1:
            call1_started.set()
            while not gate1.is_set():
                await asyncio.sleep(0.005)
            return "[1] Dua\n[2] Tiga"
        call2_started.set()
        while not gate2.is_set():
            await asyncio.sleep(0.005)
        return "[1] Empat"

    mock_ollama_client.generate.side_effect = gated_generate

    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-prog-1",
                "micro_batch_size": 2,
                "items": [
                    {"id": "1", "text": "Cached source"},
                    {"id": "2", "text": "Two"},
                    {"id": "3", "text": "Three"},
                    {"id": "4", "text": "Four"},
                ],
            }
        )

        # Wave 1 (cached item) arrives immediately before micro-batch 1 finishes.
        msg1 = websocket.receive_json()
        assert msg1["event"] == "translated_item"
        assert msg1["id"] == "1"
        assert msg1["translated_text"] == "Hasil cache"
        assert msg1["cached"] is True
        assert msg1["request_id"] == "req-prog-1"
        assert call1_started.wait(timeout=2.0)
        assert not call2_started.is_set()

        # Release micro-batch #1; it arrives before micro-batch #2 finishes.
        gate1.set()
        msg2 = websocket.receive_json()
        msg3 = websocket.receive_json()
        assert [(msg2["id"], msg2["translated_text"], msg2["cached"]), (msg3["id"], msg3["translated_text"], msg3["cached"])] == [
            ("2", "Dua", False),
            ("3", "Tiga", False),
        ]
        assert msg2["request_id"] == "req-prog-1"
        assert msg3["request_id"] == "req-prog-1"
        assert call2_started.wait(timeout=2.0)

        # Release micro-batch #2 and expect final item + batch_done.
        gate2.set()
        msg4 = websocket.receive_json()
        assert msg4["event"] == "translated_item"
        assert msg4["id"] == "4"
        assert msg4["translated_text"] == "Empat"
        assert msg4["cached"] is False
        assert msg4["request_id"] == "req-prog-1"

        done = websocket.receive_json()
        assert done == {
            "event": "batch_done",
            "request_id": "req-prog-1",
            "model": active,
            "translation_profile": profile,
            "count": 4,
        }


def test_websocket_translate_cancel_inflight_request(mock_ollama_client):
    started = threading.Event()
    cancelled = threading.Event()

    async def slow_generate(*args, **kwargs):
        started.set()
        try:
            await asyncio.sleep(10)
            return "[1] Tidak selesai"
        except asyncio.CancelledError:
            cancelled.set()
            raise

    mock_ollama_client.generate.side_effect = slow_generate

    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-cancel-1",
                "items": [{"id": "c1", "text": "Long running translation"}],
            }
        )
        assert started.wait(timeout=2.0)

        websocket.send_json({"action": "cancel", "request_id": "req-cancel-1"})
        frame = websocket.receive_json()

    assert frame == {"event": "cancelled", "request_id": "req-cancel-1"}
    assert cancelled.wait(timeout=2.0)


def test_websocket_translate_cancel_unknown_request_emits_cancelled():
    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json({"action": "cancel", "request_id": "req-missing"})
        frame = websocket.receive_json()

    assert frame == {"event": "cancelled", "request_id": "req-missing"}


def test_websocket_translate_rejects_invalid_micro_batch_size():
    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-bad-mbs",
                "micro_batch_size": 0,
                "items": [{"id": "1", "text": "Hello"}],
            }
        )
        frame = websocket.receive_json()

    assert frame["event"] == "error"
    assert frame["request_id"] == "req-bad-mbs"


def test_websocket_rejects_non_dict_auth_frame_and_non_string_token():
    with pytest.raises(WebSocketDisconnect) as caught_list:
        with client.websocket_connect("/api/v1/ws/health") as websocket:
            websocket.send_json(["auth", TEST_API_TOKEN])
            assert websocket.receive_json()["code"] == "AUTH_INVALID"
            websocket.receive_json()
    assert caught_list.value.code == 4401

    with pytest.raises(WebSocketDisconnect) as caught_int:
        with client.websocket_connect("/api/v1/ws/health") as websocket:
            websocket.send_json({"action": "auth", "token": 123456})
            assert websocket.receive_json()["code"] == "AUTH_INVALID"
            websocket.receive_json()
    assert caught_int.value.code == 4401


def test_websocket_translate_reports_unexpected_background_error_and_model_error(mock_ollama_client):
    from app.clients.ollama_client import OllamaModelError

    mock_ollama_client.generate.side_effect = RuntimeError("unexpected boom")
    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-err-1",
                "items": [{"id": "1", "text": "Trigger unexpected error"}],
            }
        )
        frame = websocket.receive_json()
        assert frame["event"] == "error"
        assert frame["code"] == "INTERNAL_ERROR"
        assert frame["request_id"] == "req-err-1"

        mock_ollama_client.generate.side_effect = OllamaModelError(404, "model missing")
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-err-2",
                "items": [{"id": "2", "text": "Trigger model error"}],
            }
        )
        frame2 = websocket.receive_json()
        assert frame2["event"] == "error"
        assert frame2["code"] == "OLLAMA_MODEL_ERROR"
        assert frame2["request_id"] == "req-err-2"


def test_websocket_cache_models_health_handle_malformed_frames():
    with client.websocket_connect("/api/v1/ws/cache") as websocket:
        authenticate(websocket)
        websocket.send_text("not-json")
        err1 = websocket.receive_json()
        assert err1["event"] == "error"
        assert err1["code"] == "VALIDATION_ERROR"

        websocket.send_json(["not-a-dict"])
        err2 = websocket.receive_json()
        assert err2["event"] == "error"
        assert err2["code"] == "VALIDATION_ERROR"

        websocket.send_json({"action": "get_stats"})
        ok = websocket.receive_json()
        assert ok["event"] == "cache_stats"

    with client.websocket_connect("/api/v1/ws/models") as websocket:
        authenticate(websocket)
        websocket.send_json(["not-a-dict"])
        err = websocket.receive_json()
        assert err["event"] == "error"
        assert err["code"] == "VALIDATION_ERROR"

    with client.websocket_connect("/api/v1/ws/health") as websocket:
        authenticate(websocket)
        websocket.send_json(["not-a-dict"])
        err = websocket.receive_json()
        assert err["event"] == "error"
        assert err["code"] == "VALIDATION_ERROR"


def test_websocket_translate_cancel_then_reuse_same_request_id(mock_ollama_client):
    started = threading.Event()
    call_num = 0

    async def generate_side_effect(*args, **kwargs):
        nonlocal call_num
        call_num += 1
        if call_num == 1:
            started.set()
            await asyncio.sleep(10)
            return "[1] Tidak selesai"
        return "[1] Berhasil baru"

    mock_ollama_client.generate.side_effect = generate_side_effect

    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-reuse",
                "items": [{"id": "1", "text": "First long request"}],
            }
        )
        assert started.wait(timeout=2.0)

        websocket.send_json({"action": "cancel", "request_id": "req-reuse"})
        cancelled_frame = websocket.receive_json()
        assert cancelled_frame == {"event": "cancelled", "request_id": "req-reuse"}

        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-reuse",
                "items": [{"id": "2", "text": "Second reused request"}],
            }
        )
        item_frame = websocket.receive_json()
        done_frame = websocket.receive_json()
        assert item_frame["event"] == "translated_item"
        assert item_frame["id"] == "2"
        assert item_frame["translated_text"] == "Berhasil baru"
        assert done_frame["event"] == "batch_done"
        assert done_frame["request_id"] == "req-reuse"


def test_websocket_translate_overwrite_inflight_request_suppresses_stale_cancelled(mock_ollama_client):
    started = threading.Event()
    call_num = 0

    async def generate_side_effect(*args, **kwargs):
        nonlocal call_num
        call_num += 1
        if call_num == 1:
            started.set()
            await asyncio.sleep(10)
            return "[1] Lama"
        return "[1] Baru"

    mock_ollama_client.generate.side_effect = generate_side_effect

    with client.websocket_connect("/api/v1/ws/translate") as websocket:
        authenticate(websocket)
        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-overwrite",
                "items": [{"id": "old", "text": "First inflight request"}],
            }
        )
        assert started.wait(timeout=2.0)

        websocket.send_json(
            {
                "action": "translate",
                "request_id": "req-overwrite",
                "items": [{"id": "new", "text": "Replacement request"}],
            }
        )
        item_frame = websocket.receive_json()
        done_frame = websocket.receive_json()
        assert item_frame["event"] == "translated_item"
        assert item_frame["id"] == "new"
        assert item_frame["translated_text"] == "Baru"
        assert done_frame["event"] == "batch_done"
        assert done_frame["request_id"] == "req-overwrite"
