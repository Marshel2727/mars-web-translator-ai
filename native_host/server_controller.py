"""Detached local server lifecycle controller for Mars Web Translator AI.

Uses Python standard library only so it can run reliably inside `server/venv`
without extra runtime dependencies or opening visible Windows console windows.
"""

from __future__ import annotations

import argparse
import ctypes
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
import urllib.error
import urllib.request

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "mars-translator-gemma4:latest"
BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8000
BACKEND_HEALTH_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/v1/health/"
HOST_NAME = "com.mars.translator"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
DETACHED_FLAGS = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP


def _hidden_startupinfo() -> Any:
    if os.name != "nt":
        return None
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0  # SW_HIDE
    return startupinfo

VALID_STATUSES = {"running", "starting", "stopping", "stopped", "error"}
EXTENSION_ID_RE = re.compile(r"^[a-p]{32}$")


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


def default_paths() -> ControllerPaths:
    native_dir = Path(__file__).resolve().parent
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
        content = env_file.read_text(encoding="utf-8")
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
    if normalized.startswith("http://localhost"):
        normalized = "http://127.0.0.1" + normalized[len("http://localhost") :]
    return normalized


def resolve_active_model(
    env_vars: dict[str, str],
    active_model_file: Path,
) -> str:
    model = env_vars.get("OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL
    if active_model_file.exists():
        try:
            persisted = json.loads(active_model_file.read_text(encoding="utf-8"))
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


def is_pid_running(pid: int | None) -> bool:
    if pid is None or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False

    if os.name == "nt":
        process_query_limited_information = 0x1000
        still_active = 259
        error_access_denied = 5
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return ctypes.get_last_error() == error_access_denied
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) == 0:
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _run_hidden_command(args: list[str], *, timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
        kwargs["startupinfo"] = _hidden_startupinfo()
    return subprocess.run(args, **kwargs)


def kill_pid_tree(pid: int | None) -> bool:
    if pid is None or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        try:
            result = _run_hidden_command(["taskkill", "/F", "/T", "/PID", str(pid)])
            return result.returncode == 0
        except Exception:
            return False
    try:
        os.kill(pid, 15)
        return True
    except OSError:
        return False


def kill_ollama_processes() -> bool:
    if os.name == "nt":
        try:
            result = _run_hidden_command(["taskkill", "/F", "/IM", "ollama.exe"])
            return result.returncode == 0
        except Exception:
            return False
    return False


def find_listening_pid(port: int = BACKEND_PORT) -> int | None:
    if os.name != "nt":
        return None
    try:
        result = _run_hidden_command(["netstat", "-ano", "-p", "TCP"], timeout=5.0)
    except Exception:
        return None
    if result.returncode != 0:
        return None

    target_suffix = f":{port}"
    own_pid = os.getpid()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        proto, local_addr, _foreign_addr, state, pid_str = parts[:5]
        if proto.upper() != "TCP" or state.upper() != "LISTENING":
            continue
        if local_addr.endswith(target_suffix):
            try:
                pid = int(pid_str)
            except ValueError:
                continue
            if pid > 0 and pid != own_pid:
                return pid
    return None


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


def check_backend_health(token: str = "", timeout: float = 2.5) -> tuple[bool, int | None, Any]:
    headers = {"X-Mars-Token": token} if token else {}
    try:
        status_code, body = http_request_json(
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


def is_ollama_ready(ollama_base_url: str, timeout: float = 2.0) -> bool:
    try:
        status_code, _ = http_request_json(
            f"{ollama_base_url.rstrip('/')}/api/tags",
            method="GET",
            timeout=timeout,
        )
        return status_code == 200
    except Exception:
        return False


def get_ollama_installed_models(ollama_base_url: str, timeout: float = 5.0) -> list[str]:
    try:
        _status, data = http_request_json(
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


def get_ollama_running_models(ollama_base_url: str, timeout: float = 10.0) -> list[dict[str, Any]]:
    _status, data = http_request_json(
        f"{ollama_base_url.rstrip('/')}/api/ps",
        method="GET",
        timeout=timeout,
    )
    models = data.get("models", []) if isinstance(data, dict) else []
    return [entry for entry in models if isinstance(entry, dict)]


def load_ollama_model(ollama_base_url: str, model: str, timeout: float = 120.0) -> None:
    payload = {
        "model": model,
        "prompt": "",
        "stream": False,
        "keep_alive": "30m",
        "options": {"num_predict": 1},
    }
    try:
        http_request_json(
            f"{ollama_base_url.rstrip('/')}/api/generate",
            method="POST",
            payload=payload,
            timeout=timeout,
        )
    except Exception as exc:
        raise ControllerError(f"Model '{model}' gagal dimuat oleh Ollama: {exc}") from exc


def unload_ollama_model(ollama_base_url: str, model: str, timeout: float = 15.0) -> None:
    http_request_json(
        f"{ollama_base_url.rstrip('/')}/api/generate",
        method="POST",
        payload={"model": model, "keep_alive": 0},
        timeout=timeout,
    )


def verify_model_uses_gpu(ollama_base_url: str, model: str) -> None:
    try:
        running = get_ollama_running_models(ollama_base_url, timeout=10.0)
    except Exception as exc:
        raise ControllerError(f"Gagal membaca status GPU dari /api/ps: {exc}") from exc

    match: dict[str, Any] | None = None
    for entry in running:
        running_name = entry.get("name") or entry.get("model") or ""
        if isinstance(running_name, str) and canonicalize_model_name(running_name) == model:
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


def _append_server_log(paths: ControllerPaths, message: str) -> None:
    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    line = f"[{utc_now_iso()}] {message}\n"
    with paths.server_log_file.open("a", encoding="utf-8") as handle:
        handle.write(line)


def _clean_stale_pids(state: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    updated = dict(state)
    changed = False
    for key in ("worker_pid", "backend_pid", "ollama_pid"):
        pid = updated.get(key)
        if pid is not None and not is_pid_running(pid):
            updated[key] = None
            changed = True
    return updated, changed


def get_status(paths: ControllerPaths | None = None) -> dict[str, Any]:
    paths = paths or default_paths()
    env_vars = read_env_vars(paths.env_file)
    token = env_vars.get("MARS_API_TOKEN", "")

    state = read_state(paths)
    state, changed = _clean_stale_pids(state)

    current_status = state.get("status")
    worker_pid = state.get("worker_pid")

    # Active background startup/shutdown in progress.
    if current_status in ("starting", "stopping") and worker_pid is not None:
        if changed:
            write_state(paths, state)
        return _response_from_state(state, ok=True)

    healthy, _status_code, _health_body = check_backend_health(token)
    if healthy:
        if current_status != "running" or changed or state.get("phase") is not None:
            state = write_state(
                paths,
                {
                    **state,
                    "status": "running",
                    "phase": None,
                    "worker_pid": None,
                    "message": "Server aktif dan siap digunakan.",
                },
            )
        return _response_from_state(state, ok=True)

    if current_status in ("starting", "stopping") and worker_pid is None:
        state = write_state(
            paths,
            {
                **state,
                "status": "stopped",
                "phase": None,
                "backend_pid": None,
                "worker_pid": None,
                "started_ollama": False,
                "message": "Status dipulihkan dari proses yang berhenti tidak terduga.",
            },
        )
        return _response_from_state(state, ok=True)

    if current_status == "error":
        if changed:
            state = write_state(paths, state)
        return _response_from_state(state, ok=False)

    if current_status == "running" or changed:
        state = write_state(
            paths,
            {
                **state,
                "status": "stopped",
                "phase": None,
                "backend_pid": None,
                "worker_pid": None,
                "started_ollama": False,
                "message": "Server tidak aktif.",
            },
        )
        return _response_from_state(state, ok=True)

    return _response_from_state(state, ok=True)


def spawn_start_worker(paths: ControllerPaths) -> subprocess.Popen[bytes]:
    python_exe = paths.server_python if paths.server_python.exists() else Path(sys.executable)
    kwargs: dict[str, Any] = {
        "cwd": str(paths.root_dir),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = DETACHED_FLAGS
        kwargs["startupinfo"] = _hidden_startupinfo()
    return subprocess.Popen(
        [str(python_exe), str(paths.controller_script), "--run-start"],
        **kwargs,
    )


def start_server(paths: ControllerPaths | None = None) -> dict[str, Any]:
    paths = paths or default_paths()
    current = get_status(paths)

    if current["status"] == "running":
        return current
    if current["status"] == "starting":
        return current
    if current["status"] == "stopping":
        return current

    env_vars = read_env_vars(paths.env_file)
    try:
        model = resolve_active_model(env_vars, paths.active_model_file)
    except ControllerError as exc:
        err_state = write_state(
            paths,
            {
                "status": "error",
                "phase": None,
                "backend_pid": None,
                "ollama_pid": None,
                "worker_pid": None,
                "started_ollama": False,
                "model": None,
                "message": str(exc),
            },
        )
        return _response_from_state(err_state, ok=False)

    write_state(
        paths,
        {
            "status": "starting",
            "phase": "starting_ollama",
            "backend_pid": None,
            "ollama_pid": None,
            "worker_pid": None,
            "started_ollama": False,
            "model": model,
            "message": "Menyalakan Ollama...",
        },
    )

    try:
        worker = spawn_start_worker(paths)
    except Exception as exc:
        err_state = write_state(
            paths,
            {
                "status": "error",
                "phase": None,
                "backend_pid": None,
                "ollama_pid": None,
                "worker_pid": None,
                "started_ollama": False,
                "model": model,
                "message": f"Gagal menjalankan worker startup: {exc}",
            },
        )
        return _response_from_state(err_state, ok=False)

    latest = read_state(paths)
    if latest.get("status") == "starting" and latest.get("worker_pid") is None:
        write_state(paths, {**latest, "worker_pid": worker.pid})

    return build_response(
        ok=True,
        status="starting",
        phase="starting_ollama",
        backend_pid=None,
        ollama_pid=None,
        message="Menyalakan Ollama...",
    )


def _spawn_ollama_serve(paths: ControllerPaths) -> subprocess.Popen[bytes]:
    ollama_bin = shutil.which("ollama") or "ollama"
    env = os.environ.copy()
    env["OLLAMA_FLASH_ATTENTION"] = "1"
    env["OLLAMA_KV_CACHE_TYPE"] = "q8_0"

    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    log_handle = paths.server_log_file.open("ab")
    try:
        kwargs: dict[str, Any] = {
            "cwd": str(paths.root_dir),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if os.name == "nt":
            kwargs["creationflags"] = DETACHED_FLAGS
            kwargs["startupinfo"] = _hidden_startupinfo()
        return subprocess.Popen([ollama_bin, "serve"], **kwargs)
    finally:
        log_handle.close()


def _spawn_uvicorn_backend(paths: ControllerPaths) -> subprocess.Popen[bytes]:
    if not paths.server_python.exists():
        raise ControllerError(f"Python virtual environment tidak ditemukan: {paths.server_python}")

    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    log_handle = paths.server_log_file.open("ab")
    try:
        kwargs: dict[str, Any] = {
            "cwd": str(paths.server_dir),
            "stdin": subprocess.DEVNULL,
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if os.name == "nt":
            kwargs["creationflags"] = DETACHED_FLAGS
            kwargs["startupinfo"] = _hidden_startupinfo()
        return subprocess.Popen(
            [
                str(paths.server_python),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                BACKEND_HOST,
                "--port",
                str(BACKEND_PORT),
            ],
            **kwargs,
        )
    finally:
        log_handle.close()


def run_start_worker(
    paths: ControllerPaths | None = None,
    *,
    ollama_wait_attempts: int = 30,
    ollama_wait_interval: float = 1.0,
    backend_wait_attempts: int = 60,
    backend_wait_interval: float = 0.5,
) -> dict[str, Any]:
    paths = paths or default_paths()
    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    paths.server_log_file.write_text("", encoding="utf-8")

    worker_pid = os.getpid()
    env_vars = read_env_vars(paths.env_file)
    token = env_vars.get("MARS_API_TOKEN", "")
    ollama_base_url = resolve_ollama_base_url(env_vars)

    ollama_proc: subprocess.Popen[Any] | None = None
    ollama_pid: int | None = None
    started_ollama = False
    backend_proc: subprocess.Popen[Any] | None = None
    backend_pid: int | None = None
    model: str | None = None
    model_loaded = False

    try:
        model = resolve_active_model(env_vars, paths.active_model_file)
        _append_server_log(paths, f"Starting local stack (model={model})")

        write_state(
            paths,
            {
                "status": "starting",
                "phase": "starting_ollama",
                "backend_pid": None,
                "ollama_pid": None,
                "worker_pid": worker_pid,
                "started_ollama": False,
                "model": model,
                "message": "Menyalakan Ollama...",
            },
        )

        if not is_ollama_ready(ollama_base_url):
            _append_server_log(paths, "Ollama is not ready; spawning ollama serve")
            ollama_proc = _spawn_ollama_serve(paths)
            ollama_pid = ollama_proc.pid
            started_ollama = True
            write_state(
                paths,
                {
                    "status": "starting",
                    "phase": "starting_ollama",
                    "backend_pid": None,
                    "ollama_pid": ollama_pid,
                    "worker_pid": worker_pid,
                    "started_ollama": True,
                    "model": model,
                    "message": "Menunggu Ollama siap...",
                },
            )
            ready = False
            for _ in range(ollama_wait_attempts):
                if is_ollama_ready(ollama_base_url):
                    ready = True
                    break
                if ollama_proc.poll() is not None:
                    raise ControllerError(
                        f"Proses Ollama berhenti lebih awal (exit code {ollama_proc.returncode})."
                    )
                time.sleep(ollama_wait_interval)
            if not ready:
                raise ControllerError(
                    "Ollama tidak siap setelah 30 detik. Periksa instalasi Ollama dan .runtime/server.log."
                )
        else:
            _append_server_log(paths, "Ollama is already running")

        write_state(
            paths,
            {
                "status": "starting",
                "phase": "loading_model",
                "backend_pid": None,
                "ollama_pid": ollama_pid,
                "worker_pid": worker_pid,
                "started_ollama": started_ollama,
                "model": model,
                "message": f"Memuat model GPU ({model})...",
            },
        )

        installed = get_ollama_installed_models(ollama_base_url)
        if model not in installed:
            raise ControllerError(
                f"Model '{model}' tidak terpasang. Jalankan scripts\\create_model.ps1 terlebih dahulu."
            )

        load_ollama_model(ollama_base_url, model)
        model_loaded = True
        verify_model_uses_gpu(ollama_base_url, model)
        _append_server_log(paths, f"GPU verification passed for model {model}")

        write_state(
            paths,
            {
                "status": "starting",
                "phase": "starting_backend",
                "backend_pid": None,
                "ollama_pid": ollama_pid,
                "worker_pid": worker_pid,
                "started_ollama": started_ollama,
                "model": model,
                "message": "Menjalankan server backend...",
            },
        )

        backend_proc = _spawn_uvicorn_backend(paths)
        backend_pid = backend_proc.pid
        write_state(
            paths,
            {
                "status": "starting",
                "phase": "starting_backend",
                "backend_pid": backend_pid,
                "ollama_pid": ollama_pid,
                "worker_pid": worker_pid,
                "started_ollama": started_ollama,
                "model": model,
                "message": "Menunggu server backend siap...",
            },
        )

        backend_ready = False
        for _ in range(backend_wait_attempts):
            healthy, _code, _body = check_backend_health(token)
            if healthy:
                backend_ready = True
                break
            if backend_proc.poll() is not None:
                raise ControllerError(
                    f"Server backend berhenti lebih awal (exit code {backend_proc.returncode}). Periksa .runtime/server.log."
                )
            time.sleep(backend_wait_interval)

        if not backend_ready:
            raise ControllerError(
                "Server backend tidak merespons health 200 OK tepat waktu. Periksa .runtime/server.log."
            )

        _append_server_log(paths, f"Backend ready (backend_pid={backend_pid}, ollama_pid={ollama_pid})")
        final_state = write_state(
            paths,
            {
                "status": "running",
                "phase": None,
                "backend_pid": backend_pid,
                "ollama_pid": ollama_pid,
                "worker_pid": None,
                "started_ollama": started_ollama,
                "model": model,
                "message": "Server aktif dan siap digunakan.",
            },
        )
        return _response_from_state(final_state, ok=True)
    except Exception as exc:
        err_msg = str(exc) or "Gagal menjalankan server lokal."
        _append_server_log(paths, f"Startup failed: {err_msg}")

        if backend_pid is not None:
            kill_pid_tree(backend_pid)
        if model_loaded and model:
            try:
                unload_ollama_model(ollama_base_url, model)
            except Exception:
                pass
        if started_ollama and ollama_pid is not None:
            kill_pid_tree(ollama_pid)

        err_state = write_state(
            paths,
            {
                "status": "error",
                "phase": None,
                "backend_pid": None,
                "ollama_pid": None,
                "worker_pid": None,
                "started_ollama": False,
                "model": model,
                "message": err_msg,
            },
        )
        return _response_from_state(err_state, ok=False)


def stop_server(paths: ControllerPaths | None = None) -> dict[str, Any]:
    paths = paths or default_paths()
    env_vars = read_env_vars(paths.env_file)
    ollama_base_url = resolve_ollama_base_url(env_vars)

    state = read_state(paths)
    worker_pid = state.get("worker_pid")
    backend_pid = state.get("backend_pid")
    ollama_pid = state.get("ollama_pid")
    model = state.get("model")

    # Stop any in-flight startup worker before tearing down services.
    if worker_pid is not None and worker_pid != os.getpid() and is_pid_running(worker_pid):
        kill_pid_tree(worker_pid)

    write_state(
        paths,
        {
            "status": "stopping",
            "phase": "unloading_model",
            "backend_pid": backend_pid,
            "ollama_pid": ollama_pid,
            "worker_pid": None,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Melepas VRAM...",
        },
    )

    try:
        running_models = get_ollama_running_models(ollama_base_url, timeout=5.0)
    except Exception:
        running_models = []

    for entry in running_models:
        running_name = entry.get("name") or entry.get("model")
        if isinstance(running_name, str) and running_name.strip():
            try:
                unload_ollama_model(ollama_base_url, running_name.strip(), timeout=15.0)
            except Exception:
                pass

    write_state(
        paths,
        {
            "status": "stopping",
            "phase": "stopping_backend",
            "backend_pid": backend_pid,
            "ollama_pid": ollama_pid,
            "worker_pid": None,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Menghentikan server...",
        },
    )

    if backend_pid is not None and is_pid_running(backend_pid):
        kill_pid_tree(backend_pid)

    listening_pid = find_listening_pid(BACKEND_PORT)
    if listening_pid is not None and listening_pid != backend_pid:
        kill_pid_tree(listening_pid)

    write_state(
        paths,
        {
            "status": "stopping",
            "phase": "stopping_ollama",
            "backend_pid": None,
            "ollama_pid": ollama_pid,
            "worker_pid": None,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Mematikan Ollama...",
        },
    )

    if ollama_pid is not None and is_pid_running(ollama_pid):
        kill_pid_tree(ollama_pid)
    kill_ollama_processes()

    stopped_state = write_state(
        paths,
        {
            "status": "stopped",
            "phase": None,
            "backend_pid": None,
            "ollama_pid": None,
            "worker_pid": None,
            "started_ollama": False,
            "model": model,
            "message": "Server dihentikan.",
        },
    )
    return _response_from_state(stopped_state, ok=True)


def parse_extension_ids(raw_ids: str) -> list[str]:
    candidates = [item.strip() for item in raw_ids.split(",") if item.strip()]
    if not candidates:
        raise ValueError("Extension ID tidak boleh kosong.")

    unique_ids: list[str] = []
    seen: set[str] = set()
    invalid: list[str] = []
    for ext_id in candidates:
        if not EXTENSION_ID_RE.match(ext_id):
            invalid.append(ext_id)
            continue
        if ext_id not in seen:
            seen.add(ext_id)
            unique_ids.append(ext_id)

    if invalid:
        raise ValueError(
            "Extension ID tidak valid (harus 32 karakter huruf kecil a-p): "
            + ", ".join(invalid)
        )
    return unique_ids


def generate_manifest(
    raw_extension_ids: str,
    paths: ControllerPaths | None = None,
) -> Path:
    paths = paths or default_paths()
    extension_ids = parse_extension_ids(raw_extension_ids)
    exe_candidate = paths.native_host_exe or (paths.native_host_bat.parent / "native_host.exe")
    target_path = exe_candidate.resolve() if exe_candidate.exists() else paths.native_host_bat.resolve()
    manifest = {
        "name": HOST_NAME,
        "description": "Mars Web Translator AI Local Server Controller",
        "path": str(target_path),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{ext_id}/" for ext_id in extension_ids],
    }
    paths.manifest_file.parent.mkdir(parents=True, exist_ok=True)
    paths.manifest_file.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return paths.manifest_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mars Web Translator AI server controller")
    parser.add_argument(
        "action",
        nargs="?",
        choices=["status", "start", "stop"],
        help="Controller action to execute",
    )
    parser.add_argument(
        "--run-start",
        action="store_true",
        help="Internal flag for detached startup worker",
    )
    parser.add_argument(
        "--generate-manifest",
        metavar="EXTENSION_IDS",
        help="Generate native_host/com.mars.translator.json for comma-separated extension IDs",
    )
    args = parser.parse_args(argv)

    if args.generate_manifest is not None:
        try:
            out_path = generate_manifest(args.generate_manifest)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(str(out_path))
        return 0

    if args.run_start:
        result = run_start_worker()
        return 0 if result.get("ok") else 1

    if not args.action:
        parser.print_help()
        return 2

    if args.action == "status":
        result = get_status()
    elif args.action == "start":
        result = start_server()
    else:
        result = stop_server()

    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
