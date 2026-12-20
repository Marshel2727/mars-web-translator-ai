import json
import sqlite3
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.ollama_client import (
    OllamaClient,
    OllamaHTTPError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from app.core.errors import MarsAPIError
from app.main import app
from app.schemas.translate import OllamaOptionsPayload
from app.services.cache_service import TranslationCacheService
from app.services.model_service import activate_model, ensure_active_model_on_gpu, get_active_model
from app.services.profile_service import get_translation_profile
from conftest import TEST_API_TOKEN


def test_rest_requires_token_and_accepts_cli_without_origin():
    client = TestClient(app)
    missing = client.get("/api/v1/cache/stats")
    invalid = client.get("/api/v1/cache/stats", headers={"X-Mars-Token": "wrong"})
    valid = client.get(
        "/api/v1/cache/stats", headers={"X-Mars-Token": TEST_API_TOKEN}
    )

    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTH_INVALID"
    assert invalid.status_code == 401
    assert valid.status_code == 200


def test_rest_rejects_web_origin_and_accepts_extension_origin():
    client = TestClient(app)
    token = {"X-Mars-Token": TEST_API_TOKEN}
    forbidden = client.get(
        "/api/v1/cache/stats",
        headers={**token, "Origin": "https://evil.example"},
    )
    allowed = client.get(
        "/api/v1/cache/stats",
        headers={**token, "Origin": f"chrome-extension://{'a' * 32}"},
    )

    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "ORIGIN_FORBIDDEN"
    assert allowed.status_code == 200


def test_extension_cors_preflight_allows_token_header():
    client = TestClient(app)
    origin = f"chrome-extension://{'b' * 32}"
    response = client.options(
        "/api/v1/translate/batch",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-mars-token",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize(
    "payload",
    [
        {"mode": "translate", "items": [{"id": "x" * 129, "text": "Hello"}]},
        {"mode": "translate", "items": [{"id": "x", "text": "a" * 4001}]},
        {
            "mode": "translate",
            "items": [{"id": str(index), "text": "a" * 4000} for index in range(11)],
        },
        {
            "mode": "translate",
            "items": [{"id": "x", "text": "Hello"}],
            "model": "invalid model!",
        },
        {
            "mode": "translate",
            "items": [{"id": "x", "text": "Hello"}],
            "options": {"keep_alive": "forever"},
        },
    ],
)
def test_translate_validation_returns_structured_422(test_client, payload):
    response = test_client.post("/api/v1/translate/batch", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_translate_rejects_non_active_model(test_client):
    response = test_client.post(
        "/api/v1/translate/batch",
        json={
            "mode": "translate",
            "model": "another-model:latest",
            "items": [{"id": "x", "text": "Hello"}],
        },
    )
    assert response.status_code == 404
    assert response.json()["code"] == "MODEL_NOT_ACTIVE"


def test_models_list_does_not_insert_stale_active_model(test_client):
    with patch(
        "app.api.v1.endpoints.models.list_installed_models",
        new=AsyncMock(return_value=["installed:latest"]),
    ):
        response = test_client.get("/api/v1/models/")
    assert response.status_code == 200
    assert response.json()["models"] == ["installed:latest"]
    assert response.json()["active_model"] not in response.json()["models"]


@pytest.mark.asyncio
async def test_model_activation_verifies_gpu_then_persists(tmp_path, monkeypatch):
    active_file = tmp_path / "active_model.json"
    active_file.write_text('{"model":"old:latest"}', encoding="utf-8")
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)
    events: list[str] = []
    client = AsyncMock(spec=OllamaClient)
    client.list_models.return_value = ["new"]
    client.is_model_on_gpu.return_value = True
    client.unload_model.side_effect = lambda m: events.append(f"unload:{m}")
    client.load_model.side_effect = lambda m: events.append(f"load:{m}")

    result = await activate_model("new", client)

    assert result == "new:latest"
    assert events == ["unload:old:latest", "load:new:latest"]
    client.is_model_on_gpu.assert_awaited_once_with("new:latest")
    assert json.loads(active_file.read_text(encoding="utf-8"))["model"] == "new:latest"


@pytest.mark.asyncio
async def test_model_activation_does_not_persist_cpu_model(tmp_path, monkeypatch):
    active_file = tmp_path / "active_model.json"
    active_file.write_text('{"model":"old:latest"}', encoding="utf-8")
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)
    events: list[str] = []
    client = AsyncMock(spec=OllamaClient)
    client.list_models.return_value = ["cpu-model:latest"]
    client.is_model_on_gpu.return_value = False
    client.unload_model.side_effect = lambda m: events.append(f"unload:{m}")
    client.load_model.side_effect = lambda m: events.append(f"load:{m}")

    with pytest.raises(MarsAPIError) as caught:
        await activate_model("cpu-model", client)

    assert caught.value.code == "GPU_REQUIRED"
    assert get_active_model() == "old:latest"
    assert events == [
        "unload:old:latest",
        "load:cpu-model:latest",
        "unload:cpu-model:latest",
        "load:old:latest",
    ]


@pytest.mark.asyncio
async def test_backend_runtime_gate_rejects_cpu_model(tmp_path, monkeypatch):
    active_file = tmp_path / "active_model.json"
    active_file.write_text('{"model":"cpu-model:latest"}', encoding="utf-8")
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)
    client = AsyncMock(spec=OllamaClient)
    client.list_models.return_value = ["cpu-model:latest"]
    client.is_model_on_gpu.return_value = False

    with pytest.raises(Exception, match="size_vram=0"):
        await ensure_active_model_on_gpu(client)

    client.load_model.assert_awaited_once_with("cpu-model:latest")
    client.unload_model.assert_awaited_once_with("cpu-model:latest")


def test_active_model_is_read_fresh_from_disk(tmp_path, monkeypatch):
    active_file = tmp_path / "active_model.json"
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)
    active_file.write_text('{"model":"first"}', encoding="utf-8")
    assert get_active_model() == "first:latest"
    active_file.write_text('{"model":"second:tag"}', encoding="utf-8")
    assert get_active_model() == "second:tag"


def test_translation_profile_tracks_generation_inputs_not_keep_alive(monkeypatch):
    base = OllamaOptionsPayload(num_ctx=512, num_predict=64, keep_alive="5m")
    same_output = OllamaOptionsPayload(num_ctx=512, num_predict=64, keep_alive="1h")
    changed = OllamaOptionsPayload(num_ctx=1024, num_predict=64, keep_alive="5m")

    assert get_translation_profile("model:latest", base) == get_translation_profile(
        "model:latest", same_output
    )
    assert get_translation_profile("model:latest", base) != get_translation_profile(
        "model:latest", changed
    )

    original = get_translation_profile("model:latest", base)
    monkeypatch.setattr("app.services.profile_service.PROMPT_VERSION", "changed")
    assert get_translation_profile("model:latest", base) != original


@pytest.mark.asyncio
async def test_cache_separates_translation_profiles():
    cache = TranslationCacheService()
    await cache.set("US", "translate", "Amerika Serikat", "profile-a")
    assert await cache.get("US", "translate", "profile-a") == "Amerika Serikat"
    assert await cache.get("US", "translate", "profile-b") is None
    assert await cache.get("us", "translate", "profile-a") is None


@pytest.mark.asyncio
async def test_cache_v1_is_deleted_during_migration(tmp_path, monkeypatch):
    await TranslationCacheService.close()
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        "CREATE TABLE translation_cache (id INTEGER PRIMARY KEY, text_hash TEXT, mode TEXT, model TEXT, original_text TEXT, translated_text TEXT)"
    )
    connection.execute(
        "INSERT INTO translation_cache VALUES (1, 'hash', 'translate', 'old', 'Hello', 'Halo')"
    )
    connection.execute("PRAGMA user_version=1")
    connection.commit()
    connection.close()
    monkeypatch.setattr("app.services.cache_service._DB_PATH", db_path)

    await TranslationCacheService.initialize()
    stats = await TranslationCacheService().get_stats()
    cursor = await TranslationCacheService._conn().execute("PRAGMA user_version")
    version = (await cursor.fetchone())[0]
    await TranslationCacheService.close()

    assert stats["total_entries"] == 0
    assert version == 2


def test_health_reports_degraded_when_ollama_unavailable(test_client):
    with patch(
        "app.api.v1.endpoints.health.list_installed_models",
        new=AsyncMock(side_effect=OllamaUnavailableError("offline")),
    ):
        response = test_client.get("/api/v1/health/")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["ollama"]["status"] == "unavailable"


def test_health_includes_gpu_telemetry_when_available(test_client):
    active = get_active_model()
    with (
        patch(
            "app.api.v1.endpoints.health.list_installed_models",
            new=AsyncMock(return_value=[active]),
        ),
        patch("app.api.v1.endpoints.health.OllamaClient") as client_class,
    ):
        client_class.return_value.is_model_on_gpu = AsyncMock(return_value=True)
        client_class.return_value.get_model_gpu_info = AsyncMock(
            return_value={
                "on_gpu": True,
                "size_bytes": 6_000_000_000,
                "vram_bytes": 6_000_000_000,
                "gpu_percent": 100,
            }
        )
        response = test_client.get("/api/v1/health/")
    assert response.status_code == 200
    active_info = response.json()["active_model"]
    assert active_info["gpu"] is True
    assert active_info["gpu_percent"] == 100
    assert active_info["vram_bytes"] == 6_000_000_000
    assert active_info["size_bytes"] == 6_000_000_000
    client_class.return_value.get_model_gpu_info.assert_awaited_once_with(active)
    client_class.return_value.is_model_on_gpu.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_health_payload_avoids_duplicate_ps_call_when_gpu_info_has_on_gpu():
    from app.api.v1.endpoints.health import get_health_payload

    active = get_active_model()
    with (
        patch(
            "app.api.v1.endpoints.health.list_installed_models",
            new=AsyncMock(return_value=[active]),
        ),
        patch("app.api.v1.endpoints.health.OllamaClient") as client_class,
    ):
        client_class.return_value.get_model_gpu_info = AsyncMock(
            return_value={
                "on_gpu": True,
                "size_bytes": 6_000_000_000,
                "vram_bytes": 6_000_000_000,
                "gpu_percent": 100,
            }
        )
        client_class.return_value.is_model_on_gpu = AsyncMock(return_value=True)

        payload, healthy = await get_health_payload()

    assert healthy is True
    assert payload["active_model"]["gpu"] is True
    client_class.return_value.get_model_gpu_info.assert_awaited_once_with(active)
    client_class.return_value.is_model_on_gpu.assert_not_awaited()


class _FakeHttpClient:
    def __init__(self, side_effect):
        if isinstance(side_effect, (list, tuple, Exception)):
            self.request = AsyncMock(side_effect=side_effect)
        else:
            self.request = AsyncMock(return_value=side_effect)


def _response(status_code: int, payload=None) -> httpx.Response:
    return httpx.Response(
        status_code,
        request=httpx.Request("GET", "http://ollama.test/api"),
        json=payload or {},
    )


@pytest.mark.asyncio
async def test_ollama_retries_connect_errors_only_until_success(monkeypatch):
    request = httpx.Request("GET", "http://ollama.test/api")
    fake = _FakeHttpClient(
        [
            httpx.ConnectError("offline", request=request),
            httpx.ConnectError("offline", request=request),
            _response(200, {"models": []}),
        ]
    )
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    assert await client.list_models() == []
    assert fake.request.await_count == 3
    assert sleep.await_count == 2


@pytest.mark.asyncio
async def test_ollama_does_not_retry_read_timeout(monkeypatch):
    request = httpx.Request("GET", "http://ollama.test/api")
    fake = _FakeHttpClient(httpx.ReadTimeout("slow", request=request))
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    with pytest.raises(OllamaTimeoutError):
        await client.list_models()
    assert fake.request.await_count == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_ollama_does_not_retry_http_500(monkeypatch):
    fake = _FakeHttpClient(_response(500))
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    with pytest.raises(OllamaHTTPError):
        await client.list_models()
    assert fake.request.await_count == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_ollama_retry_has_no_sleep_after_final_attempt(monkeypatch):
    fake = _FakeHttpClient([_response(503), _response(503), _response(503)])
    sleep = AsyncMock()
    client = OllamaClient()
    monkeypatch.setattr(client, "client", lambda: fake)
    monkeypatch.setattr("app.clients.ollama_client.asyncio.sleep", sleep)

    with pytest.raises(OllamaHTTPError):
        await client.list_models()
    assert fake.request.await_count == 3
    assert sleep.await_count == 2


def test_security_token_trims_settings_and_rejects_non_string(monkeypatch):
    from app.core.security import _origin_allowed, _token_valid

    monkeypatch.setattr(
        "app.core.security.settings.MARS_API_TOKEN",
        f"  {TEST_API_TOKEN}  ",
    )
    assert _token_valid(TEST_API_TOKEN) is True
    assert _token_valid(f" {TEST_API_TOKEN} ") is True
    assert _token_valid(12345) is False
    assert _token_valid(["token"]) is False
    assert _token_valid(None) is False
    assert _origin_allowed("http://localhost:3000/") is True


@pytest.mark.asyncio
async def test_ollama_gpu_info_canonicalizes_latest_tag(monkeypatch):
    client = OllamaClient()

    fake_without_tag = _FakeHttpClient(
        _response(200, {"models": [{"name": "gemma4", "size": 1000, "size_vram": 1000}]})
    )
    monkeypatch.setattr(client, "client", lambda: fake_without_tag)
    info = await client.get_model_gpu_info("gemma4:latest")
    assert info["on_gpu"] is True
    assert info["gpu_percent"] == 100

    fake_with_tag = _FakeHttpClient(
        _response(200, {"models": [{"name": "gemma4:latest", "size": 1000, "size_vram": 500}]})
    )
    monkeypatch.setattr(client, "client", lambda: fake_with_tag)
    info2 = await client.get_model_gpu_info("gemma4")
    assert info2["on_gpu"] is True
    assert info2["gpu_percent"] == 50


@pytest.mark.asyncio
async def test_ollama_handles_protocol_error_and_malformed_json(monkeypatch):
    from app.clients.ollama_client import OllamaError

    request = httpx.Request("GET", "http://ollama.test/api")
    client = OllamaClient()

    fake_proto = _FakeHttpClient(httpx.RemoteProtocolError("peer closed", request=request))
    monkeypatch.setattr(client, "client", lambda: fake_proto)
    with pytest.raises(OllamaUnavailableError):
        await client.list_models()

    bad_json_resp = httpx.Response(200, request=request, content=b"not json")
    monkeypatch.setattr(client, "client", lambda: _FakeHttpClient(bad_json_resp))
    with pytest.raises(OllamaError):
        await client.list_models()

    null_models_resp = _response(200, {"models": None})
    monkeypatch.setattr(client, "client", lambda: _FakeHttpClient(null_models_resp))
    assert await client.list_models() == []
    assert await client.running_models() == []

    null_gen_resp = _response(200, {"response": None})
    monkeypatch.setattr(client, "client", lambda: _FakeHttpClient(null_gen_resp))
    assert await client.generate("hello") == ""


@pytest.mark.asyncio
async def test_ollama_client_recreates_closed_async_client():
    await OllamaClient.close()
    first = OllamaClient.client()
    await first.aclose()
    second = OllamaClient.client()
    assert second is not first
    assert not second.is_closed
    await OllamaClient.close()


@pytest.mark.asyncio
async def test_health_does_not_retry_ps_when_gpu_info_raises_ollama_error():
    from app.api.v1.endpoints.health import get_health_payload

    active = get_active_model()
    with (
        patch(
            "app.api.v1.endpoints.health.list_installed_models",
            new=AsyncMock(return_value=[active]),
        ),
        patch("app.api.v1.endpoints.health.OllamaClient") as client_class,
    ):
        client_class.return_value.get_model_gpu_info = AsyncMock(
            side_effect=OllamaUnavailableError("ps failed")
        )
        client_class.return_value.is_model_on_gpu = AsyncMock(return_value=True)

        payload, healthy = await get_health_payload()

    assert healthy is False
    assert payload["ollama"]["status"] == "unavailable"
    client_class.return_value.is_model_on_gpu.assert_not_awaited()


def test_get_active_model_handles_non_dict_json_on_disk(tmp_path, monkeypatch):
    active_file = tmp_path / "active_model.json"
    active_file.write_text('["corrupt"]', encoding="utf-8")
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)

    active = get_active_model()
    assert active.endswith(":latest") or ":" in active


def test_translation_profile_normalizes_numeric_option_types():
    assert get_translation_profile(
        "model:latest", {"temperature": 0, "top_p": 1}
    ) == get_translation_profile("model:latest", {"temperature": 0.0, "top_p": 1.0})


def test_batch_request_respects_configured_max_batch_items_above_20(monkeypatch):
    from app.schemas.translate import BatchTranslateRequest

    monkeypatch.setattr("app.schemas.translate.settings.MAX_BATCH_ITEMS", 25)
    req = BatchTranslateRequest(
        items=[{"id": f"i{i}", "text": "Hello"} for i in range(25)]
    )
    assert len(req.items) == 25


@pytest.mark.asyncio
async def test_lifespan_closes_resources_on_startup_failure():
    from app.main import app as fastapi_app, lifespan

    with (
        patch("app.main.validate_security_settings"),
        patch(
            "app.main.ensure_active_model_on_gpu",
            new=AsyncMock(side_effect=RuntimeError("gpu check failed")),
        ),
        patch.object(TranslationCacheService, "close", new=AsyncMock()) as close_cache,
        patch.object(OllamaClient, "close", new=AsyncMock()) as close_ollama,
    ):
        with pytest.raises(RuntimeError, match="gpu check failed"):
            async with lifespan(fastapi_app):
                pass

    close_cache.assert_awaited_once()
    close_ollama.assert_awaited_once()


@pytest.mark.asyncio
async def test_cache_initializes_with_wal_normal_sync_and_memory_temp_store():
    conn = TranslationCacheService._conn()
    async with conn.execute("PRAGMA synchronous") as cur:
        sync_val = (await cur.fetchone())[0]
    async with conn.execute("PRAGMA temp_store") as cur:
        temp_val = (await cur.fetchone())[0]
    # synchronous=NORMAL is 1, temp_store=MEMORY is 2
    assert sync_val == 1
    assert temp_val == 2


def test_active_model_cache_invalidates_on_persist(tmp_path, monkeypatch):
    from app.services.model_service import persist_active_model

    active_file = tmp_path / "active_model.json"
    monkeypatch.setattr("app.services.model_service._ACTIVE_MODEL_FILE", active_file)
    persist_active_model("alpha")
    assert get_active_model() == "alpha:latest"
    persist_active_model("bravo")
    assert get_active_model() == "bravo:latest"


def test_security_token_rejects_non_ascii_without_type_error(monkeypatch):
    from app.core.security import _token_valid

    monkeypatch.setattr("app.core.security.settings.MARS_API_TOKEN", TEST_API_TOKEN)
    assert _token_valid("t\u00f6k\u00e9n-\u4f60\u597d") is False
    assert _token_valid(TEST_API_TOKEN) is True


@pytest.mark.asyncio
async def test_ollama_load_model_includes_default_num_ctx(monkeypatch):
    from app.core.config import settings

    client = OllamaClient()
    fake_req = AsyncMock(return_value=_response(200, {}))
    monkeypatch.setattr(client, "_request", fake_req)

    await client.load_model("test-model:latest")

    fake_req.assert_awaited_once()
    sent_json = fake_req.call_args.kwargs["json"]
    assert sent_json["stream"] is False
    assert sent_json["options"]["num_predict"] == 1
    assert sent_json["options"]["num_ctx"] == settings.DEFAULT_NUM_CTX


@pytest.mark.asyncio
async def test_ollama_gpu_info_handles_malformed_size_values(monkeypatch):
    client = OllamaClient()
    fake = _FakeHttpClient(
        _response(
            200,
            {
                "models": [
                    {"name": "m:latest", "size": "not-a-number", "size_vram": True},
                ]
            },
        )
    )
    monkeypatch.setattr(client, "client", lambda: fake)
    info = await client.get_model_gpu_info("m:latest")
    assert info == {
        "on_gpu": False,
        "size_bytes": None,
        "vram_bytes": None,
        "gpu_percent": 0,
    }
