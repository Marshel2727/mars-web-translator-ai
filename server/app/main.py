from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1.api import api_router
from app.clients.ollama_client import OllamaClient, OllamaError
from app.core.config import settings
from app.core.errors import (
    MarsAPIError,
    mars_api_error_handler,
    ollama_error_handler,
    validation_error_handler,
)
from app.core.security import validate_security_settings
from app.services.cache_service import TranslationCacheService
from app.services.model_service import ensure_active_model_on_gpu


@asynccontextmanager
async def lifespan(app: FastAPI):
    cache = TranslationCacheService()
    try:
        validate_security_settings()
        await ensure_active_model_on_gpu()
        await cache.initialize()
        yield
    finally:
        await cache.close()
        await OllamaClient.close()


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
)

app.add_exception_handler(MarsAPIError, mars_api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(OllamaError, ollama_error_handler)

logger = logging.getLogger(__name__)


class RequestTimingMiddleware:
    """Lightweight pure-ASGI middleware adding X-Request-ID and Server-Timing headers."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        status_code = 0

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 0))
                dur_ms = (time.perf_counter() - started) * 1000.0
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                existing = headers.get("Server-Timing")
                timing_entry = f"total;dur={dur_ms:.2f}"
                headers["Server-Timing"] = (
                    f"{existing}, {timing_entry}" if existing else timing_entry
                )
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            total_ms = (time.perf_counter() - started) * 1000.0
            path = scope.get("path", "")
            method = scope.get("method", "")
            log_fn = logger.debug if path.endswith("/health") or path.endswith("/health/") else logger.info
            log_fn(
                "http_request id=%s method=%s path=%s status=%d total_ms=%.2f",
                request_id,
                method,
                path,
                status_code,
                total_ms,
            )


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_origin_regex=settings.MARS_EXTENSION_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Mars-Token"],
    expose_headers=["X-Request-ID", "Server-Timing"],
)
app.add_middleware(RequestTimingMiddleware)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)
