import json
import hashlib
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

_GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "glossary.json"


class GlossaryService:
    _corrections: list[dict] | None = None
    _compiled_corrections: list[tuple[re.Pattern, str]] | None = None
    _loaded_digest: str | None = None
    _cached_stat: tuple[int, int] | None = None
    _cached_digest: str | None = None

    @classmethod
    def _load(cls) -> list[dict]:
        current_digest = cls.digest()
        if (
            cls._corrections is not None
            and cls._compiled_corrections is not None
            and cls._loaded_digest == current_digest
        ):
            return cls._corrections
        try:
            with open(_GLOSSARY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            corrections = data.get("corrections") or []
            compiled: list[tuple[re.Pattern, str]] = []
            for entry in corrections:
                pattern = entry.get("pattern")
                replacement = entry.get("replacement")
                if not isinstance(pattern, str) or not isinstance(replacement, str):
                    logger.debug("Skipping invalid glossary entry: %r", entry)
                    continue
                try:
                    compiled.append((re.compile(pattern), replacement))
                except re.error as exc:
                    logger.debug("Skipping invalid glossary regex %r: %s", pattern, exc)
            cls._corrections = corrections
            cls._compiled_corrections = compiled
            cls._loaded_digest = current_digest
            logger.info("Loaded %d glossary corrections", len(cls._corrections))
        except Exception as exc:
            logger.warning("Failed to load glossary from %s: %s", _GLOSSARY_PATH, exc)
            cls._corrections = []
            cls._compiled_corrections = []
            cls._loaded_digest = current_digest
        return cls._corrections

    @classmethod
    def apply(cls, text: str) -> str:
        if not text:
            return text
        cls._load()
        result = text
        for pattern, replacement in cls._compiled_corrections or ():
            try:
                result = pattern.sub(replacement, result)
            except re.error as exc:
                logger.debug(
                    "Skipping invalid glossary replacement for %r: %s",
                    pattern.pattern,
                    exc,
                )
        if result != text:
            logger.debug("Glossary applied: %r -> %r", text[:60], result[:60])
        return result

    @classmethod
    def reload(cls) -> None:
        cls._corrections = None
        cls._compiled_corrections = None
        cls._loaded_digest = None
        cls._cached_stat = None
        cls._cached_digest = None
        cls._load()

    @classmethod
    def digest(cls) -> str:
        try:
            st = _GLOSSARY_PATH.stat()
            stat_key = (st.st_mtime_ns, st.st_size)
            if stat_key == cls._cached_stat and cls._cached_digest is not None:
                return cls._cached_digest
            content = _GLOSSARY_PATH.read_bytes()
            cls._cached_stat = stat_key
            cls._cached_digest = hashlib.sha256(content).hexdigest()
            return cls._cached_digest
        except OSError:
            cls._cached_stat = None
            cls._cached_digest = hashlib.sha256(b"").hexdigest()
            return cls._cached_digest
