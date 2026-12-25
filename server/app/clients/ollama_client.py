import asyncio
import contextvars
import logging
import time
import weakref
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_MAX_ATTEMPTS = 3
_RETRY_DELAYS = (1.0, 2.0)
_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


class OllamaError(RuntimeError):
    """Base exception for predictable Ollama failures."""


class OllamaUnavailableError(OllamaError):
    pass


class OllamaTimeoutError(OllamaError):
    pass


class OllamaHTTPError(OllamaError):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        super().__init__(detail)


class OllamaModelError(OllamaHTTPError):
    pass


class OllamaGPUError(OllamaError):
    pass


def _canonicalize_model_name(model: str) -> str:
    normalized = model.strip()
    return normalized if ":" in normalized.rsplit("/", 1)[-1] else f"{normalized}:latest"


def _parse_json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise OllamaError("Respons JSON dari Ollama tidak valid.") from exc
    if not isinstance(data, dict):
        raise OllamaError("Respons Ollama tidak berbentuk objek JSON.")
    return data


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _to_nonneg_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, parsed)


_last_generate_stats_var: contextvars.ContextVar[dict[str, Any] | None] = (
    contextvars.ContextVar("ollama_last_generate_stats", default=None)
)
_last_retry_count_var: contextvars.ContextVar[int] = contextvars.ContextVar(
    "ollama_last_retry_count", default=0
)


class OllamaClient:
    _client: httpx.AsyncClient | None = None
    _semaphores: weakref.WeakKeyDictionary[
        asyncio.AbstractEventLoop, tuple[int, asyncio.Semaphore]
    ] = weakref.WeakKeyDictionary()

    def __init__(self, model: str | None = None):
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = model or settings.OLLAMA_MODEL
        self.last_generate_stats: dict[str, Any] | None = None

    @staticmethod
    def current_generate_stats() -> dict[str, Any] | None:
        return _last_generate_stats_var.get()

    @classmethod
    def _get_semaphore(cls) -> asyncio.Semaphore:
        limit = max(1, int(settings.OLLAMA_MAX_CONCURRENCY))
        loop = asyncio.get_running_loop()
        cached = cls._semaphores.get(loop)
        if cached is None or cached[0] != limit:
            sem = asyncio.Semaphore(limit)
            cls._semaphores[loop] = (limit, sem)
            return sem
        return cached[1]

    @classmethod
    def client(cls) -> httpx.AsyncClient:
        if cls._client is None or cls._client.is_closed:
            cls._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    connect=settings.OLLAMA_CONNECT_TIMEOUT,
                    read=settings.REQUEST_TIMEOUT,
                    write=settings.REQUEST_TIMEOUT,
                    pool=settings.OLLAMA_CONNECT_TIMEOUT,
                ),
                limits=httpx.Limits(
                    max_connections=10,
                    max_keepalive_connections=6,
                    keepalive_expiry=60.0,
                ),
            )
        return cls._client

    @classmethod
    async def close(cls) -> None:
        if cls._client is not None:
            await cls._client.aclose()
            cls._client = None
        cls._semaphores.clear()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = f"{self.base_url}{path}"
        last_error: Exception | None = None
        _last_retry_count_var.set(0)

        for attempt in range(_MAX_ATTEMPTS):
            _last_retry_count_var.set(attempt)
            try:
                response = await self.client().request(method, url, **kwargs)
                if response.status_code >= 400:
                    detail = response.text.strip() or f"HTTP {response.status_code}"
                    if response.status_code not in _RETRYABLE_STATUS_CODES:
                        if response.status_code == 404:
                            raise OllamaModelError(response.status_code, detail)
                        raise OllamaHTTPError(response.status_code, detail)
                    last_error = OllamaHTTPError(response.status_code, detail)
                else:
                    return response
            except httpx.ReadTimeout as exc:
                raise OllamaTimeoutError(
                    f"Ollama tidak merespons dalam {settings.REQUEST_TIMEOUT} detik."
                ) from exc
            except httpx.ConnectTimeout as exc:
                last_error = exc
            except httpx.ConnectError as exc:
                last_error = exc
            except httpx.TimeoutException as exc:
                raise OllamaTimeoutError("Operasi Ollama melewati batas waktu.") from exc
            except httpx.RequestError as exc:
                raise OllamaUnavailableError(
                    f"Koneksi ke Ollama di {self.base_url} terputus: {exc}"
                ) from exc

            if attempt < _MAX_ATTEMPTS - 1:
                delay = _RETRY_DELAYS[attempt]
                logger.warning(
                    "Ollama request failed (attempt %d/%d); retrying in %.1fs: %s",
                    attempt + 1,
                    _MAX_ATTEMPTS,
                    delay,
                    last_error,
                )
                await asyncio.sleep(delay)

        if isinstance(last_error, OllamaError):
            raise last_error
        raise OllamaUnavailableError(
            f"Tidak dapat terhubung ke Ollama di {self.base_url}."
        ) from last_error

    async def list_models(self) -> list[str]:
        response = await self._request("GET", "/api/tags")
        data = _parse_json_object(response)
        raw_models = data.get("models")
        if not isinstance(raw_models, list):
            return []
        return [
            item["name"]
            for item in raw_models
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()
        ]

    async def running_models(self) -> list[dict[str, Any]]:
        response = await self._request("GET", "/api/ps")
        data = _parse_json_object(response)
        raw_models = data.get("models")
        if not isinstance(raw_models, list):
            return []
        return [item for item in raw_models if isinstance(item, dict)]

    async def get_model_gpu_info(self, model: str) -> dict[str, int | bool | None]:
        target_model = _canonicalize_model_name(model)
        for item in await self.running_models():
            candidates = (item.get("name"), item.get("model"))
            if any(
                isinstance(candidate, str)
                and candidate.strip()
                and _canonicalize_model_name(candidate) == target_model
                for candidate in candidates
            ):
                size_bytes = _to_nonneg_int(item.get("size"))
                vram_bytes = _to_nonneg_int(item.get("size_vram"))
                if size_bytes > 0:
                    gpu_percent = min(100, max(0, round((vram_bytes / size_bytes) * 100)))
                else:
                    gpu_percent = 100 if vram_bytes > 0 else 0
                return {
                    "on_gpu": vram_bytes > 0,
                    "size_bytes": size_bytes or None,
                    "vram_bytes": vram_bytes if size_bytes > 0 or vram_bytes > 0 else None,
                    "gpu_percent": gpu_percent,
                }
        return {
            "on_gpu": False,
            "size_bytes": None,
            "vram_bytes": None,
            "gpu_percent": 0,
        }

    async def is_model_on_gpu(self, model: str) -> bool:
        info = await self.get_model_gpu_info(model)
        return bool(info["on_gpu"])

    async def load_model(self, model: str) -> None:
        await self._request(
            "POST",
            "/api/generate",
            json={
                "model": model,
                "prompt": "",
                "stream": False,
                "keep_alive": "30m",
                "options": {
                    "num_predict": 1,
                    "num_ctx": settings.DEFAULT_NUM_CTX,
                },
            },
        )

    async def unload_model(self, model: str) -> None:
        await self._request(
            "POST",
            "/api/generate",
            json={"model": model, "prompt": "", "stream": False, "keep_alive": 0},
        )

    async def generate(
        self,
        prompt: str,
        response_format: str | None = None,
        model: str | None = None,
        options: dict | None = None,
        keep_alive: str | None = None,
    ) -> str:
        target_model = model or self.model
        base_options: dict[str, Any] = {
            "temperature": 0.1,
            "top_p": 0.9,
            "num_ctx": settings.DEFAULT_NUM_CTX,
            "num_predict": settings.DEFAULT_NUM_PREDICT,
        }
        if options:
            for key in {
                "num_ctx",
                "num_predict",
                "temperature",
                "top_p",
                "repeat_penalty",
                "top_k",
                "stop",
            }:
                if options.get(key) is not None:
                    base_options[key] = options[key]

        payload: dict[str, Any] = {
            "model": target_model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": keep_alive if keep_alive is not None else "30m",
            "options": base_options,
        }
        if response_format:
            payload["format"] = response_format

        started = time.perf_counter()
        retry_token = _last_retry_count_var.set(0)
        try:
            semaphore = self._get_semaphore()
            async with semaphore:
                queue_wait_ms = (time.perf_counter() - started) * 1000.0
                http_started = time.perf_counter()
                response = await self._request("POST", "/api/generate", json=payload)
                http_elapsed_ms = (time.perf_counter() - http_started) * 1000.0
                retry_count = _last_retry_count_var.get()
        finally:
            _last_retry_count_var.reset(retry_token)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        data = _parse_json_object(response)
        eval_count = data.get("eval_count")
        eval_duration = data.get("eval_duration")
        prompt_eval_count = data.get("prompt_eval_count")
        prompt_eval_duration = data.get("prompt_eval_duration")
        load_duration = data.get("load_duration")
        total_duration = data.get("total_duration")
        done_reason = data.get("done_reason")
        tok_per_sec = (
            round(eval_count / (eval_duration / 1_000_000_000), 1)
            if _is_int(eval_count) and _is_int(eval_duration) and eval_duration > 0
            else None
        )
        logger.info(
            "Ollama generate model=%s elapsed_ms=%.1f queue_wait_ms=%.1f http_elapsed_ms=%.1f "
            "retries=%d prompt_tokens=%s eval_tokens=%s tok_per_sec=%s done_reason=%s",
            target_model,
            elapsed_ms,
            queue_wait_ms,
            http_elapsed_ms,
            retry_count,
            prompt_eval_count,
            eval_count,
            tok_per_sec,
            done_reason,
        )
        stats: dict[str, Any] = {
            "model": target_model,
            "elapsed_ms": round(elapsed_ms, 2),
            "queue_wait_ms": round(queue_wait_ms, 2),
            "http_elapsed_ms": round(http_elapsed_ms, 2),
            "retry_count": retry_count,
            "prompt_eval_count": prompt_eval_count if _is_int(prompt_eval_count) else None,
            "eval_count": eval_count if _is_int(eval_count) else None,
            "eval_duration_ns": eval_duration if _is_int(eval_duration) else None,
            "load_duration_ns": load_duration if _is_int(load_duration) else None,
            "prompt_eval_duration_ns": (
                prompt_eval_duration if _is_int(prompt_eval_duration) else None
            ),
            "total_duration_ns": total_duration if _is_int(total_duration) else None,
            "done_reason": done_reason if isinstance(done_reason, str) else None,
            "tok_per_sec": tok_per_sec,
        }
        _last_generate_stats_var.set(stats)
        self.last_generate_stats = stats
        raw_response = data.get("response")
        return raw_response.strip() if isinstance(raw_response, str) else ""
