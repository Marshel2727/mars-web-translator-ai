import asyncio
import json
import logging
import os
from pathlib import Path
import tempfile

from app.clients.ollama_client import OllamaClient, OllamaGPUError, OllamaModelError
from app.core.config import settings
from app.core.errors import MarsAPIError

logger = logging.getLogger(__name__)

_ACTIVE_MODEL_FILE = Path(__file__).resolve().parent.parent / "data" / "active_model.json"
_ACTIVATE_LOCK = asyncio.Lock()
_ACTIVE_MODEL_CACHE: tuple[str, int, int, str] | None = None


def canonicalize_model_name(model: str) -> str:
    normalized = model.strip()
    return normalized if ":" in normalized.rsplit("/", 1)[-1] else f"{normalized}:latest"


def get_active_model() -> str:
    global _ACTIVE_MODEL_CACHE
    try:
        st = _ACTIVE_MODEL_FILE.stat()
        cache_key = (str(_ACTIVE_MODEL_FILE), st.st_mtime_ns, st.st_size)
        if _ACTIVE_MODEL_CACHE is not None and _ACTIVE_MODEL_CACHE[:3] == cache_key:
            return _ACTIVE_MODEL_CACHE[3]
        data = json.loads(_ACTIVE_MODEL_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            model = data.get("model")
            if isinstance(model, str) and model.strip():
                canonical = canonicalize_model_name(model)
                _ACTIVE_MODEL_CACHE = (*cache_key, canonical)
                return canonical
    except (OSError, ValueError, TypeError):
        pass
    _ACTIVE_MODEL_CACHE = None
    return canonicalize_model_name(settings.OLLAMA_MODEL)


def persist_active_model(model: str) -> None:
    global _ACTIVE_MODEL_CACHE
    canonical = canonicalize_model_name(model)
    _ACTIVE_MODEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=_ACTIVE_MODEL_FILE.parent,
            prefix=".active_model_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(json.dumps({"model": canonical}, ensure_ascii=False) + "\n")
        os.replace(tmp_path, _ACTIVE_MODEL_FILE)
        tmp_path = None
        _ACTIVE_MODEL_CACHE = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


async def list_installed_models(client: OllamaClient | None = None) -> list[str]:
    ollama = client or OllamaClient()
    return sorted({canonicalize_model_name(model) for model in await ollama.list_models()})


async def ensure_active_model_on_gpu(client: OllamaClient | None = None) -> str:
    """Load the persisted active model and fail unless Ollama reports VRAM use."""
    ollama = client or OllamaClient()
    active = get_active_model()
    available = await list_installed_models(ollama)
    if active not in available:
        raise OllamaModelError(404, f"Model aktif '{active}' tidak terpasang di Ollama.")

    await ollama.load_model(active)
    if not await ollama.is_model_on_gpu(active):
        try:
            await ollama.unload_model(active)
        except Exception:
            logger.warning("Gagal melepas model %s setelah gate GPU gagal.", active)
        raise OllamaGPUError(
            f"Model aktif '{active}' tidak menggunakan GPU (size_vram=0)."
        )
    return active


async def _rollback_model(ollama: OllamaClient, old_model: str) -> None:
    try:
        await ollama.load_model(old_model)
    except Exception as exc:
        logger.warning("Rollback model lama %s gagal: %s", old_model, exc)


async def activate_model(model: str, client: OllamaClient | None = None) -> str:
    async with _ACTIVATE_LOCK:
        ollama = client or OllamaClient()
        requested = canonicalize_model_name(model)
        available = await list_installed_models(ollama)
        if requested not in available:
            raise MarsAPIError(404, "MODEL_NOT_FOUND", f"Model '{requested}' tidak ditemukan di Ollama.")

        old_model = get_active_model()
        if old_model != requested:
            try:
                await ollama.unload_model(old_model)
            except Exception as exc:
                logger.warning("Model lama %s gagal dilepas sebelum switch: %s", old_model, exc)

        try:
            await ollama.load_model(requested)
            on_gpu = await ollama.is_model_on_gpu(requested)
        except Exception:
            if old_model != requested:
                await _rollback_model(ollama, old_model)
            raise

        if not on_gpu:
            try:
                await ollama.unload_model(requested)
            except Exception:
                logger.warning("Gagal melepas model %s setelah verifikasi GPU gagal.", requested)
            if old_model != requested:
                await _rollback_model(ollama, old_model)
            raise MarsAPIError(
                502,
                "GPU_REQUIRED",
                f"Model '{requested}' berhasil dimuat tetapi tidak menggunakan GPU.",
            )

        persist_active_model(requested)
        return requested
