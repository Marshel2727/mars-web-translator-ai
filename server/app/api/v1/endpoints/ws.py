"""Authenticated WebSocket endpoints with channel-isolated broadcasts."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from app.clients.ollama_client import (
    OllamaError,
    OllamaGPUError,
    OllamaModelError,
    OllamaTimeoutError,
)
from app.core.errors import MarsAPIError
from app.core.security import websocket_origin_allowed, websocket_token_valid
from app.api.v1.endpoints.health import get_health_payload
from app.schemas.models import SetActiveModelRequest
from app.schemas.translate import BatchTranslateRequest
from app.services.cache_service import TranslationCacheService
from app.services.model_service import (
    activate_model,
    canonicalize_model_name,
    get_active_model,
    list_installed_models,
)
from app.services.profile_service import get_translation_profile
from app.services.translator_service import TranslatorService

router = APIRouter()
logger = logging.getLogger(__name__)
_AUTH_TIMEOUT_SECONDS = 5
_SEND_TIMEOUT_SECONDS = 5


class ConnectionManager:
    def __init__(self) -> None:
        self.channels: dict[str, set[WebSocket]] = defaultdict(set)

    def register(self, channel: str, websocket: WebSocket) -> None:
        self.channels[channel].add(websocket)

    def disconnect(self, channel: str, websocket: WebSocket) -> None:
        self.channels[channel].discard(websocket)

    async def send_json(self, websocket: WebSocket, data: dict[str, Any]) -> None:
        await asyncio.wait_for(websocket.send_json(data), timeout=_SEND_TIMEOUT_SECONDS)

    async def broadcast(self, channel: str, data: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for connection in list(self.channels[channel]):
            try:
                await self.send_json(connection, data)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(channel, connection)


manager = ConnectionManager()


def _error(
    code: str, detail: str, request_id: str | None = None
) -> dict[str, str]:
    payload: dict[str, str] = {"event": "error", "code": code, "detail": detail}
    if request_id:
        payload["request_id"] = request_id
    return payload


async def _safe_close_with_error(
    websocket: WebSocket, code: str, detail: str, close_code: int
) -> None:
    try:
        await manager.send_json(websocket, _error(code, detail))
    except Exception:
        pass
    try:
        await websocket.close(code=close_code)
    except Exception:
        pass


async def _authenticate(websocket: WebSocket, channel: str) -> bool:
    await websocket.accept()
    if not websocket_origin_allowed(websocket):
        await _safe_close_with_error(
            websocket, "ORIGIN_FORBIDDEN", "Origin tidak diizinkan.", 4403
        )
        return False

    try:
        frame = await asyncio.wait_for(
            websocket.receive_json(), timeout=_AUTH_TIMEOUT_SECONDS
        )
    except WebSocketDisconnect:
        return False
    except (asyncio.TimeoutError, json.JSONDecodeError, ValueError, RuntimeError):
        await _safe_close_with_error(
            websocket,
            "AUTH_REQUIRED",
            "Frame autentikasi wajib dikirim dalam 5 detik.",
            4401,
        )
        return False

    if (
        not isinstance(frame, dict)
        or frame.get("action") != "auth"
        or not websocket_token_valid(frame.get("token"))
    ):
        await _safe_close_with_error(
            websocket, "AUTH_INVALID", "Token WebSocket tidak valid.", 4401
        )
        return False

    manager.register(channel, websocket)
    try:
        await manager.send_json(websocket, {"event": "authenticated", "channel": channel})
    except Exception:
        manager.disconnect(channel, websocket)
        return False
    return True


async def _send_exception(
    websocket: WebSocket,
    exc: Exception,
    *,
    request_id: str | None = None,
    send_fn: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
) -> None:
    if websocket.client_state == WebSocketState.DISCONNECTED:
        return
    sender = send_fn or (lambda data: manager.send_json(websocket, data))
    try:
        if isinstance(exc, ValidationError):
            await sender(
                _error("VALIDATION_ERROR", f"Payload tidak valid: {exc}", request_id=request_id)
            )
        elif isinstance(exc, MarsAPIError):
            await sender(_error(exc.code, exc.detail, request_id=request_id))
        elif isinstance(exc, OllamaTimeoutError):
            await sender(_error("OLLAMA_TIMEOUT", str(exc), request_id=request_id))
        elif isinstance(exc, OllamaModelError):
            await sender(_error("OLLAMA_MODEL_ERROR", str(exc), request_id=request_id))
        elif isinstance(exc, OllamaGPUError):
            await sender(_error("GPU_REQUIRED", str(exc), request_id=request_id))
        elif isinstance(exc, OllamaError):
            await sender(_error("OLLAMA_UNAVAILABLE", str(exc), request_id=request_id))
        elif isinstance(exc, (json.JSONDecodeError, ValueError, TypeError)):
            await sender(_error("VALIDATION_ERROR", str(exc), request_id=request_id))
        else:
            logger.exception("Unhandled WebSocket error (request_id=%s)", request_id)
            await sender(_error("INTERNAL_ERROR", str(exc), request_id=request_id))
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError):
        return


@router.websocket("/translate")
async def websocket_translate(websocket: WebSocket):
    channel = "translate"
    if not await _authenticate(websocket, channel):
        return

    active_tasks: dict[str, tuple[asyncio.Task[None], dict[str, bool]]] = {}
    send_lock = asyncio.Lock()

    async def _safe_send(data: dict[str, Any]) -> None:
        async with send_lock:
            await manager.send_json(websocket, data)

    async def _stream_translate(
        req_id: str | None,
        payload: BatchTranslateRequest,
        active: str,
        micro_batch_size: int | None,
        task_state: dict[str, bool] | None = None,
        include_timing: bool = False,
    ) -> None:
        try:
            service = TranslatorService(model=active)
            profile = get_translation_profile(active, payload.options)
            text_by_id = {item.id: item.text for item in payload.items}
            async for wave in service.translate_batch_stream(
                payload.items,
                payload.mode,
                payload.options,
                micro_batch_size=micro_batch_size,
            ):
                for item_id, translated_text, is_cached in wave:
                    frame: dict[str, Any] = {
                        "event": "translated_item",
                        "id": item_id,
                        "original_text": text_by_id.get(item_id, ""),
                        "translated_text": translated_text,
                        "cached": is_cached,
                        "model": active,
                        "translation_profile": profile,
                    }
                    if req_id:
                        frame["request_id"] = req_id
                    await _safe_send(frame)
            if service.last_timing is not None:
                logger.info(
                    "WS translate done req_id=%s mode=%s items=%d hits=%d chunks=%d llm_ms=%.2f total_ms=%.2f ttft_ms=%s first_item_ms=%s",
                    req_id or "-",
                    payload.mode,
                    service.last_timing.get("total_items", len(payload.items)),
                    service.last_timing.get("cache_hits", 0),
                    service.last_timing.get("chunks_count", 0),
                    service.last_timing.get("llm_ms", 0.0),
                    service.last_timing.get("total_ms", 0.0),
                    service.last_timing.get("ttft_ms"),
                    service.last_timing.get("first_item_ms"),
                )
            if req_id:
                done_frame: dict[str, Any] = {
                    "event": "batch_done",
                    "request_id": req_id,
                    "model": active,
                    "translation_profile": profile,
                    "count": len(payload.items),
                }
                if include_timing and service.last_timing is not None:
                    done_frame["timing"] = service.last_timing
                await _safe_send(done_frame)
                if task_state is not None:
                    task_state["terminal_sent"] = True
        except asyncio.CancelledError:
            if req_id and (task_state is None or not task_state["terminal_sent"]):
                try:
                    await _safe_send({"event": "cancelled", "request_id": req_id})
                    if task_state is not None:
                        task_state["terminal_sent"] = True
                except Exception:
                    pass
            raise
        except WebSocketDisconnect:
            if req_id is None:
                raise
        except Exception as exc:
            try:
                await _send_exception(
                    websocket, exc, request_id=req_id, send_fn=_safe_send
                )
                if task_state is not None:
                    task_state["terminal_sent"] = True
            except WebSocketDisconnect:
                if req_id is None:
                    raise
            except Exception:
                if req_id is None:
                    raise

    try:
        while True:
            req_id: str | None = None
            try:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    raise ValueError("Payload WebSocket harus berupa objek JSON.")

                raw_req_id = data.get("request_id")
                if raw_req_id is not None and not isinstance(raw_req_id, str):
                    raise ValueError("request_id harus berupa string.")
                req_id = (
                    raw_req_id
                    if isinstance(raw_req_id, str) and raw_req_id.strip()
                    else None
                )

                action = data.get("action", "translate")
                if action == "cancel":
                    entry = active_tasks.pop(req_id, None) if req_id else None
                    if entry is not None:
                        task, task_state = entry
                        if not task.done():
                            task.cancel()
                            try:
                                await task
                            except asyncio.CancelledError:
                                pass
                            except Exception:
                                pass
                        if req_id and not task_state["terminal_sent"]:
                            task_state["terminal_sent"] = True
                            await _safe_send({"event": "cancelled", "request_id": req_id})
                    elif req_id:
                        await _safe_send({"event": "cancelled", "request_id": req_id})
                    continue

                if action != "translate":
                    await _safe_send(
                        _error("UNKNOWN_ACTION", "Action tidak dikenal.", request_id=req_id)
                    )
                    continue

                raw_micro_batch_size = data.get("micro_batch_size")
                micro_batch_size: int | None = None
                if raw_micro_batch_size is not None:
                    if (
                        isinstance(raw_micro_batch_size, bool)
                        or not isinstance(raw_micro_batch_size, int)
                        or raw_micro_batch_size <= 0
                    ):
                        raise ValueError(
                            "micro_batch_size harus berupa bilangan bulat positif."
                        )
                    micro_batch_size = raw_micro_batch_size

                payload = BatchTranslateRequest(
                    mode=data.get("mode", "translate"),
                    items=data.get("items", []),
                    model=data.get("model"),
                    options=data.get("options"),
                )
                active = get_active_model()
                requested = (
                    canonicalize_model_name(payload.model) if payload.model else active
                )
                if requested != active:
                    raise MarsAPIError(
                        404, "MODEL_NOT_ACTIVE", f"Model aktif adalah '{active}'."
                    )

                include_timing = bool(data.get("include_timing", False))

                if req_id:
                    existing_entry = active_tasks.pop(req_id, None)
                    if existing_entry is not None:
                        existing, existing_state = existing_entry
                        existing_state["terminal_sent"] = True
                        if not existing.done():
                            existing.cancel()
                            try:
                                await existing
                            except asyncio.CancelledError:
                                pass
                            except Exception:
                                pass

                    task_state = {"terminal_sent": False}
                    task = asyncio.create_task(
                        _stream_translate(
                            req_id,
                            payload,
                            active,
                            micro_batch_size,
                            task_state,
                            include_timing,
                        )
                    )
                    active_tasks[req_id] = (task, task_state)

                    def _cleanup_task(
                        done_task: asyncio.Task[None], key: str = req_id
                    ) -> None:
                        current = active_tasks.get(key)
                        if current is not None and current[0] is done_task:
                            active_tasks.pop(key, None)

                    task.add_done_callback(_cleanup_task)
                else:
                    await _stream_translate(
                        None,
                        payload,
                        active,
                        micro_batch_size,
                        include_timing=include_timing,
                    )
            except WebSocketDisconnect:
                raise
            except asyncio.TimeoutError:
                raise
            except Exception as exc:
                if (
                    isinstance(exc, RuntimeError)
                    and websocket.client_state == WebSocketState.DISCONNECTED
                ):
                    break
                await _send_exception(
                    websocket, exc, request_id=req_id, send_fn=_safe_send
                )
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        pending = [task for task, _state in active_tasks.values()]
        active_tasks.clear()
        for task in pending:
            if not task.done():
                task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        manager.disconnect(channel, websocket)


@router.websocket("/cache")
async def websocket_cache(websocket: WebSocket):
    channel = "cache"
    if not await _authenticate(websocket, channel):
        return
    cache = TranslationCacheService()
    try:
        while True:
            try:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    raise ValueError("Payload WebSocket harus berupa objek JSON.")
                action = data.get("action", "get_stats")
                if action == "get_stats":
                    await manager.send_json(websocket, {"event": "cache_stats", "data": await cache.get_stats()})
                elif action == "clear":
                    await cache.clear()
                    await manager.broadcast(channel, {"event": "cache_cleared", "status": "ok"})
                else:
                    await manager.send_json(websocket, _error("UNKNOWN_ACTION", f"Action tidak dikenal: {action}"))
            except (WebSocketDisconnect, asyncio.TimeoutError):
                raise
            except Exception as exc:
                if (
                    isinstance(exc, RuntimeError)
                    and websocket.client_state == WebSocketState.DISCONNECTED
                ):
                    break
                await _send_exception(websocket, exc)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        manager.disconnect(channel, websocket)


@router.websocket("/models")
async def websocket_models(websocket: WebSocket):
    channel = "models"
    if not await _authenticate(websocket, channel):
        return
    try:
        while True:
            try:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    raise ValueError("Payload WebSocket harus berupa objek JSON.")
                action = data.get("action", "list")
                if action == "list":
                    await manager.send_json(
                        websocket,
                        {
                            "event": "models_list",
                            "active_model": get_active_model(),
                            "models": await list_installed_models(),
                        },
                    )
                elif action == "set_active":
                    payload = SetActiveModelRequest(model=data.get("model"))
                    active = await activate_model(payload.model)
                    await manager.broadcast(channel, {"event": "active_model_changed", "active_model": active})
                else:
                    await manager.send_json(websocket, _error("UNKNOWN_ACTION", f"Action tidak dikenal: {action}"))
            except (WebSocketDisconnect, asyncio.TimeoutError):
                raise
            except Exception as exc:
                if (
                    isinstance(exc, RuntimeError)
                    and websocket.client_state == WebSocketState.DISCONNECTED
                ):
                    break
                await _send_exception(websocket, exc)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        manager.disconnect(channel, websocket)


@router.websocket("/health")
async def websocket_health(websocket: WebSocket):
    channel = "health"
    if not await _authenticate(websocket, channel):
        return
    try:
        while True:
            try:
                data = await websocket.receive_json()
                if not isinstance(data, dict):
                    raise ValueError("Payload WebSocket harus berupa objek JSON.")
                if data.get("action", "ping") == "ping":
                    health, _healthy = await get_health_payload()
                    await manager.send_json(
                        websocket,
                        {
                            "event": "pong",
                            "status": health["status"],
                            "ollama": health["ollama"],
                            "active_model": health["active_model"],
                            "translation_profile": health["translation_profile"],
                            "timestamp": data.get("timestamp"),
                        },
                    )
                else:
                    await manager.send_json(websocket, _error("UNKNOWN_ACTION", "Action tidak dikenal."))
            except (WebSocketDisconnect, asyncio.TimeoutError):
                raise
            except Exception as exc:
                if (
                    isinstance(exc, RuntimeError)
                    and websocket.client_state == WebSocketState.DISCONNECTED
                ):
                    break
                await _send_exception(websocket, exc)
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    finally:
        manager.disconnect(channel, websocket)
