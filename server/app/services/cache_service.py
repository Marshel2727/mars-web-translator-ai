import asyncio
import hashlib
import logging
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)

_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "translation_cache.db"
_SCHEMA_VERSION = 2

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS translation_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text_hash TEXT NOT NULL,
    mode TEXT NOT NULL,
    translation_profile TEXT NOT NULL DEFAULT '',
    original_text TEXT NOT NULL,
    translated_text TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
)
"""

_CREATE_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_hash_mode_profile
ON translation_cache (text_hash, mode, translation_profile)
"""


_UPSERT_SQL = """
INSERT INTO translation_cache
    (text_hash, mode, translation_profile, original_text, translated_text)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(text_hash, mode, translation_profile) DO UPDATE SET
    original_text = excluded.original_text,
    translated_text = excluded.translated_text,
    created_at = CURRENT_TIMESTAMP
WHERE translated_text != excluded.translated_text
   OR original_text != excluded.original_text
"""


class TranslationCacheService:
    """Async SQLite cache keyed by exact text semantics and translation profile."""

    _connection: aiosqlite.Connection | None = None
    _init_lock: asyncio.Lock = asyncio.Lock()
    _write_lock: asyncio.Lock = asyncio.Lock()

    @staticmethod
    def _normalize_text(text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n")

    @classmethod
    def _hash(cls, text: str) -> str:
        normalized = cls._normalize_text(text)
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @classmethod
    async def initialize(cls) -> None:
        async with cls._init_lock:
            if cls._connection is not None:
                return

            _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            conn = await aiosqlite.connect(str(_DB_PATH))
            try:
                await conn.execute("PRAGMA journal_mode=WAL")
                await conn.execute("PRAGMA synchronous=NORMAL")
                await conn.execute("PRAGMA temp_store=MEMORY")
                await conn.execute("PRAGMA cache_size=-16000")
                await conn.execute("PRAGMA busy_timeout=5000")

                async with conn.execute("PRAGMA user_version") as cursor:
                    row = await cursor.fetchone()
                version = int(row[0] if row else 0)
                if version < _SCHEMA_VERSION:
                    logger.info(
                        "Migrating translation cache from schema %d to %d; old entries are removed.",
                        version,
                        _SCHEMA_VERSION,
                    )
                    await conn.execute("DROP TABLE IF EXISTS translation_cache")
                    await conn.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")

                await conn.execute(_CREATE_TABLE_SQL)
                await conn.execute(_CREATE_INDEX_SQL)
                await conn.commit()
            except Exception:
                await conn.close()
                raise
            cls._connection = conn

    @classmethod
    def _conn(cls) -> aiosqlite.Connection:
        if cls._connection is None:
            raise RuntimeError(
                "TranslationCacheService is not initialized. Call await initialize() first."
            )
        return cls._connection

    async def get(self, text: str, mode: str, translation_profile: str = "") -> str | None:
        async with self._conn().execute(
            "SELECT translated_text FROM translation_cache "
            "WHERE text_hash = ? AND mode = ? AND translation_profile = ?",
            (self._hash(text), mode, translation_profile),
        ) as cursor:
            row = await cursor.fetchone()
        return row[0] if row else None

    async def get_batch(
        self,
        texts: list[str],
        mode: str,
        translation_profile: str = "",
    ) -> dict[str, str]:
        if not texts:
            return {}

        hash_to_texts: dict[str, list[str]] = {}
        for t in texts:
            text_hash = self._hash(t)
            hash_to_texts.setdefault(text_hash, []).append(t)

        hashes = list(hash_to_texts.keys())
        results: dict[str, str] = {}
        chunk_size = 900
        conn = self._conn()
        for start in range(0, len(hashes), chunk_size):
            batch_hashes = hashes[start : start + chunk_size]
            placeholders = ", ".join("?" for _ in batch_hashes)
            query = (
                "SELECT text_hash, translated_text FROM translation_cache "
                "WHERE mode = ? AND translation_profile = ? "
                f"AND text_hash IN ({placeholders})"
            )
            async with conn.execute(
                query, (mode, translation_profile, *batch_hashes)
            ) as cursor:
                rows = await cursor.fetchall()
            for text_hash, translated_text in rows:
                for original_text in hash_to_texts.get(text_hash, ()):
                    results[original_text] = translated_text
        return results

    async def set(
        self,
        text: str,
        mode: str,
        translated_text: str,
        translation_profile: str = "",
    ) -> None:
        async with self._write_lock:
            conn = self._conn()
            await conn.execute(
                _UPSERT_SQL,
                (self._hash(text), mode, translation_profile, text, translated_text),
            )
            await conn.commit()

    async def set_batch(self, entries: list[tuple[str, str, str, str]]) -> None:
        if not entries:
            return
        async with self._write_lock:
            conn = self._conn()
            await conn.executemany(
                _UPSERT_SQL,
                [
                    (self._hash(text), mode, profile, text, translated_text)
                    for text, mode, translated_text, profile in entries
                ],
            )
            await conn.commit()

    async def commit(self) -> None:
        async with self._write_lock:
            await self._conn().commit()

    async def get_stats(self) -> dict:
        async with self._conn().execute("SELECT COUNT(*) FROM translation_cache") as cursor:
            row = await cursor.fetchone()
        try:
            db_size_bytes = _DB_PATH.stat().st_size
        except OSError:
            db_size_bytes = 0
        return {
            "total_entries": row[0] if row else 0,
            "db_size_bytes": db_size_bytes,
            "schema_version": _SCHEMA_VERSION,
        }

    async def clear(self) -> None:
        async with self._write_lock:
            conn = self._conn()
            await conn.execute("DELETE FROM translation_cache")
            await conn.commit()

    @classmethod
    async def close(cls) -> None:
        async with cls._init_lock:
            if cls._connection is not None:
                await cls._connection.close()
                cls._connection = None
