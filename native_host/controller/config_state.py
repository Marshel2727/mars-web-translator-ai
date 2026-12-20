"""Configuration, paths, environment/model resolution, and state JSON I/O."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any, TypeVar
import urllib.parse

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "mars-translator-gemma4-text:latest"
DEFAULT_OLLAMA_NUM_CTX = 4096
DEFAULT_OLLAMA_KEEP_ALIVE = "30m"
BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8000
BACKEND_HEALTH_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/v1/health/"
HOST_NAME = "com.mars.translator"

VALID_STATUSES = {"running", "starting", "stopping", "stopped", "error"}
EXTENSION_ID_RE = re.compile(r"^[a-p]{32}$")

_T = TypeVar("_T")


class ControllerError(RuntimeError):
    """Predictable lifecycle error with a user-facing message."""


@dataclass(frozen=True)
class ControllerPaths:
    root_dir: Path
    server_dir: Path
    env_file: Path
    active_model_file: Path
    server_python: Path
    runtime_dir: Path
    state_file: Path
    server_log_file: Path
    native_host_log_file: Path
    controller_script: Path
    native_host_bat: Path
    manifest_file: Path
    native_host_exe: Path | None = None


def resolve_facade_attr(facade: Any, name: str, default: _T) -> _T:
    """Resolve an attribute through an optional facade or loaded server_controller module."""
    target = facade
    if target is None:
        target = sys.modules.get("server_controller") or sys.modules.get(
            "native_host.server_controller"
        )
    if target is not None:
        return getattr(target, name, default)
    return default


def default_paths() -> ControllerPaths:
    native_dir = Path(__file__).resolve().parent.parent
    root_dir = native_dir.parent
    server_dir = root_dir / "server"
    runtime_dir = root_dir / ".runtime"
    return ControllerPaths(
        root_dir=root_dir,
        server_dir=server_dir,
        env_file=server_dir / ".env",
        active_model_file=server_dir / "app" / "data" / "active_model.json",
        server_python=server_dir / "venv" / "Scripts" / "python.exe",
        runtime_dir=runtime_dir,
        state_file=runtime_dir / "server_state.json",
        server_log_file=runtime_dir / "server.log",
        native_host_log_file=runtime_dir / "native_host.log",
        controller_script=native_dir / "server_controller.py",
        native_host_bat=native_dir / "native_host.bat",
        manifest_file=native_dir / f"{HOST_NAME}.json",
        native_host_exe=native_dir / "native_host.exe",
    )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonicalize_model_name(name: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        return ""
    leaf = trimmed.split("/")[-1]
    if ":" not in leaf:
        return f"{trimmed}:latest"
    return trimmed


def read_env_vars(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_file.exists():
        return values
    try:
        content = env_file.read_text(encoding="utf-8-sig")
    except OSError:
        return values

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        val = raw_val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def resolve_ollama_base_url(env_vars: dict[str, str]) -> str:
    raw = env_vars.get("OLLAMA_BASE_URL", "").strip()
    if not raw:
        return DEFAULT_OLLAMA_BASE_URL
    normalized = raw.rstrip("/")
    # Avoid Windows IPv6 localhost resolution delays when Ollama binds IPv4.
    parsed = urllib.parse.urlsplit(normalized)
    if parsed.scheme.lower() == "http" and (parsed.hostname or "").lower() == "localhost":
        netloc = "127.0.0.1"
        if parsed.port is not None:
            netloc = f"{netloc}:{parsed.port}"
        if parsed.username is not None:
            auth = (
                parsed.username
                if parsed.password is None
                else f"{parsed.username}:{parsed.password}"
            )
            netloc = f"{auth}@{netloc}"
        normalized = urllib.parse.urlunsplit(
            (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
        ).rstrip("/")
    return normalized


def resolve_ollama_num_ctx(env_vars: dict[str, str]) -> int:
    for raw in (
        env_vars.get("OLLAMA_NUM_CTX"),
        env_vars.get("DEFAULT_NUM_CTX"),
        os.environ.get("OLLAMA_NUM_CTX"),
    ):
        if raw is None:
            continue
        trimmed = str(raw).strip()
        if not trimmed:
            continue
        try:
            parsed = int(trimmed)
        except ValueError:
            continue
        if parsed > 0:
            return parsed
    return DEFAULT_OLLAMA_NUM_CTX


def resolve_ollama_keep_alive(env_vars: dict[str, str]) -> str:
    for raw in (
        env_vars.get("OLLAMA_KEEP_ALIVE"),
        os.environ.get("OLLAMA_KEEP_ALIVE"),
    ):
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return DEFAULT_OLLAMA_KEEP_ALIVE


def resolve_active_model(
    env_vars: dict[str, str],
    active_model_file: Path,
) -> str:
    model = env_vars.get("OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL
    if active_model_file.exists():
        try:
            persisted = json.loads(active_model_file.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            raise ControllerError(
                f"File model aktif tidak valid: {active_model_file}. {exc}"
            ) from exc
        if isinstance(persisted, dict):
            persisted_model = persisted.get("model")
            if isinstance(persisted_model, str) and persisted_model.strip():
                model = persisted_model
    return canonicalize_model_name(model)


def default_state(model: str | None = None) -> dict[str, Any]:
    return {
        "status": "stopped",
        "phase": None,
        "backend_pid": None,
        "ollama_pid": None,
        "worker_pid": None,
        "started_ollama": False,
        "model": model,
        "message": "Server tidak aktif.",
        "updated_at": utc_now_iso(),
    }


def read_state(paths: ControllerPaths) -> dict[str, Any]:
    if not paths.state_file.exists():
        return default_state()

    for attempt in range(5):
        try:
            raw = paths.state_file.read_text(encoding="utf-8")
            data = json.loads(raw)
            if isinstance(data, dict):
                merged = default_state()
                merged.update(data)
                return merged
            return default_state()
        except PermissionError:
            if attempt < 4:
                time.sleep(0.02)
                continue
            return default_state()
        except Exception:
            return default_state()
    return default_state()


def write_state(paths: ControllerPaths, state: dict[str, Any]) -> dict[str, Any]:
    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    payload = default_state()
    payload.update(state)
    payload["updated_at"] = utc_now_iso()

    fd, tmp_name = tempfile.mkstemp(
        dir=str(paths.runtime_dir),
        prefix=".state_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp_path, paths.state_file)
                break
            except PermissionError:
                if attempt >= 4:
                    raise
                time.sleep(0.02)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return payload


def build_response(
    *,
    ok: bool,
    status: str,
    phase: str | None = None,
    backend_pid: int | None = None,
    ollama_pid: int | None = None,
    message: str = "",
) -> dict[str, Any]:
    normalized_status = status if status in VALID_STATUSES else "error"
    return {
        "ok": bool(ok),
        "status": normalized_status,
        "phase": phase,
        "backend_pid": backend_pid,
        "ollama_pid": ollama_pid,
        "message": message,
    }


def _response_from_state(state: dict[str, Any], *, ok: bool | None = None) -> dict[str, Any]:
    status = str(state.get("status") or "stopped")
    if ok is None:
        ok = status != "error"
    return build_response(
        ok=ok,
        status=status,
        phase=state.get("phase"),
        backend_pid=state.get("backend_pid"),
        ollama_pid=state.get("ollama_pid"),
        message=str(state.get("message") or ""),
    )


def _append_server_log(paths: ControllerPaths, message: str) -> None:
    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    line = f"[{utc_now_iso()}] {message}\n"
    with paths.server_log_file.open("a", encoding="utf-8") as handle:
        handle.write(line)
