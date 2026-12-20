from functools import lru_cache
import hashlib
import json
from typing import Any

from app.core.config import settings
from app.core.prompts import PROMPT_VERSION
from app.services.glossary_service import GlossaryService

TRANSLATION_PROFILE_VERSION = "1"


def resolve_generation_options(options: Any = None) -> dict[str, int | float]:
    resolved: dict[str, int | float] = {
        "num_ctx": int(settings.DEFAULT_NUM_CTX),
        "num_predict": int(settings.DEFAULT_NUM_PREDICT),
        "temperature": 0.1,
        "top_p": 0.9,
    }
    if options is None:
        return resolved

    for field in resolved:
        value = options.get(field) if isinstance(options, dict) else getattr(options, field, None)
        if value is not None:
            resolved[field] = int(value) if field in ("num_ctx", "num_predict") else float(value)
    return resolved


@lru_cache(maxsize=256)
def _compute_profile_hash(
    profile_version: str,
    prompt_version: str,
    glossary_digest: str,
    model: str,
    num_ctx: int,
    num_predict: int,
    temperature: float,
    top_p: float,
) -> str:
    payload = {
        "version": profile_version,
        "prompt_version": prompt_version,
        "glossary_digest": glossary_digest,
        "model": model,
        "options": {
            "num_ctx": num_ctx,
            "num_predict": num_predict,
            "temperature": temperature,
            "top_p": top_p,
        },
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def get_translation_profile(model: str, options: Any = None) -> str:
    resolved = resolve_generation_options(options)
    return _compute_profile_hash(
        TRANSLATION_PROFILE_VERSION,
        PROMPT_VERSION,
        GlossaryService.digest(),
        model,
        int(resolved["num_ctx"]),
        int(resolved["num_predict"]),
        float(resolved["temperature"]),
        float(resolved["top_p"]),
    )
