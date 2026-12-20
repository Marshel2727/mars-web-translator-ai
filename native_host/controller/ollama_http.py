"""Stdlib HTTP helpers for backend health checks and Ollama model/GPU management."""

from __future__ import annotations

import json
from typing import Any
import urllib.error
import urllib.request

from controller.config_state import (
    BACKEND_HEALTH_URL,
    DEFAULT_OLLAMA_KEEP_ALIVE,
    DEFAULT_OLLAMA_NUM_CTX,
    ControllerError,
    canonicalize_model_name,
    resolve_facade_attr,
)


def http_request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> tuple[int, Any]:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw_body = response.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw_body) if raw_body.strip() else None
        return response.status, parsed


def check_backend_health(
    token: str = "",
    timeout: float = 2.5,
    *,
    facade: Any = None,
) -> tuple[bool, int | None, Any]:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    headers = {"X-Mars-Token": token} if token else {}
    try:
        status_code, body = http_fn(
            BACKEND_HEALTH_URL,
            method="GET",
            headers=headers,
            timeout=timeout,
        )
        return status_code == 200, status_code, body
    except urllib.error.HTTPError as exc:
        body = None
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            if raw.strip():
                body = json.loads(raw)
        except Exception:
            body = None
        return False, exc.code, body
    except Exception:
        return False, None, None


def is_ollama_ready(
    ollama_base_url: str,
    timeout: float = 2.0,
    *,
    facade: Any = None,
) -> bool:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    try:
        status_code, _ = http_fn(
            f"{ollama_base_url.rstrip('/')}/api/tags",
            method="GET",
            timeout=timeout,
        )
        return status_code == 200
    except Exception:
        return False


def get_ollama_installed_models(
    ollama_base_url: str,
    timeout: float = 5.0,
    *,
    facade: Any = None,
) -> list[str]:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    try:
        _status, data = http_fn(
            f"{ollama_base_url.rstrip('/')}/api/tags",
            method="GET",
            timeout=timeout,
        )
    except Exception as exc:
        raise ControllerError(f"Gagal membaca daftar model Ollama: {exc}") from exc

    models = data.get("models", []) if isinstance(data, dict) else []
    result: list[str] = []
    for entry in models:
        if isinstance(entry, dict):
            name = entry.get("name") or entry.get("model")
            if isinstance(name, str) and name.strip():
                result.append(canonicalize_model_name(name))
    return result


def get_ollama_running_models(
    ollama_base_url: str,
    timeout: float = 10.0,
    *,
    facade: Any = None,
) -> list[dict[str, Any]]:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    _status, data = http_fn(
        f"{ollama_base_url.rstrip('/')}/api/ps",
        method="GET",
        timeout=timeout,
    )
    models = data.get("models", []) if isinstance(data, dict) else []
    return [entry for entry in models if isinstance(entry, dict)]


def load_ollama_model(
    ollama_base_url: str,
    model: str,
    timeout: float = 120.0,
    *,
    num_ctx: int | None = None,
    keep_alive: str | int | None = None,
    facade: Any = None,
) -> None:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    resolved_num_ctx = (
        num_ctx
        if isinstance(num_ctx, int) and not isinstance(num_ctx, bool) and num_ctx > 0
        else DEFAULT_OLLAMA_NUM_CTX
    )
    resolved_keep_alive = (
        keep_alive if keep_alive is not None else DEFAULT_OLLAMA_KEEP_ALIVE
    )
    payload = {
        "model": model,
        "prompt": "",
        "stream": False,
        "keep_alive": resolved_keep_alive,
        "options": {
            "num_predict": 1,
            "num_ctx": resolved_num_ctx,
        },
    }
    try:
        http_fn(
            f"{ollama_base_url.rstrip('/')}/api/generate",
            method="POST",
            payload=payload,
            timeout=timeout,
        )
    except Exception as exc:
        raise ControllerError(f"Model '{model}' gagal dimuat oleh Ollama: {exc}") from exc


def unload_ollama_model(
    ollama_base_url: str,
    model: str,
    timeout: float = 15.0,
    *,
    facade: Any = None,
) -> None:
    http_fn = resolve_facade_attr(facade, "http_request_json", http_request_json)
    http_fn(
        f"{ollama_base_url.rstrip('/')}/api/generate",
        method="POST",
        payload={"model": model, "prompt": "", "stream": False, "keep_alive": 0},
        timeout=timeout,
    )


def verify_model_uses_gpu(
    ollama_base_url: str,
    model: str,
    *,
    facade: Any = None,
) -> None:
    running_fn = resolve_facade_attr(
        facade, "get_ollama_running_models", get_ollama_running_models
    )
    try:
        if facade is not None and running_fn is get_ollama_running_models:
            running = running_fn(ollama_base_url, timeout=10.0, facade=facade)
        else:
            running = running_fn(ollama_base_url, timeout=10.0)
    except Exception as exc:
        raise ControllerError(f"Gagal membaca status GPU dari /api/ps: {exc}") from exc

    canonical_target = canonicalize_model_name(model)
    match: dict[str, Any] | None = None
    for entry in running:
        running_name = entry.get("name") or entry.get("model") or ""
        if (
            isinstance(running_name, str)
            and canonicalize_model_name(running_name) == canonical_target
        ):
            match = entry
            break

    if match is None:
        raise ControllerError(f"Model '{model}' tidak muncul di /api/ps setelah proses load.")

    raw_vram = match.get("size_vram")
    try:
        size_vram = int(raw_vram or 0)
    except (TypeError, ValueError):
        size_vram = 0

    if size_vram <= 0:
        raise ControllerError(
            f"Model '{model}' terpasang tetapi size_vram=0; GPU wajib digunakan sehingga backend dibatalkan."
        )
