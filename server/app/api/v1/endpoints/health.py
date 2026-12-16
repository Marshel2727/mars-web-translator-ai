import inspect

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.clients.ollama_client import OllamaClient, OllamaError
from app.core.config import settings
from app.services.model_service import get_active_model, list_installed_models
from app.services.profile_service import get_translation_profile

router = APIRouter()


async def get_health_payload() -> tuple[dict, bool]:
    active = get_active_model()
    client = OllamaClient()
    ollama_state: dict[str, str] = {"status": "ok"}
    installed = False
    on_gpu = False
    gpu_percent: int | None = None
    vram_bytes: int | None = None
    size_bytes: int | None = None

    try:
        models = await list_installed_models(client)
        installed = active in models
        if installed:
            gpu_info = None
            try:
                candidate = client.get_model_gpu_info(active)
                if inspect.isawaitable(candidate):
                    candidate = await candidate
                if isinstance(candidate, dict):
                    gpu_info = candidate
            except OllamaError:
                raise
            except Exception:
                gpu_info = None

            if gpu_info is not None:
                gpu_percent = gpu_info.get("gpu_percent")
                vram_bytes = gpu_info.get("vram_bytes")
                size_bytes = gpu_info.get("size_bytes")

            if gpu_info is not None and isinstance(gpu_info.get("on_gpu"), bool):
                on_gpu = bool(gpu_info["on_gpu"])
            else:
                on_gpu = await client.is_model_on_gpu(active)
    except OllamaError as exc:
        ollama_state = {"status": "unavailable", "detail": str(exc)}

    healthy = ollama_state["status"] == "ok" and installed and on_gpu
    payload = {
        "status": "ok" if healthy else "degraded",
        "message": (
            "Mars Web Translator AI siap digunakan"
            if healthy
            else "Backend aktif, tetapi dependensi terjemahan belum siap"
        ),
        "ollama": ollama_state,
        "active_model": {
            "name": active,
            "installed": installed,
            "gpu": on_gpu,
            "gpu_percent": gpu_percent,
            "vram_bytes": vram_bytes,
            "size_bytes": size_bytes,
        },
        "translation_profile": get_translation_profile(active),
        "app_name": settings.APP_NAME,
    }
    return payload, healthy


@router.get("/")
async def health_check():
    payload, healthy = await get_health_payload()
    return JSONResponse(status_code=200 if healthy else 503, content=payload)
