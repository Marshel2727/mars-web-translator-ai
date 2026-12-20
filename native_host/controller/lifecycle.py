"""Detached local server startup, status reconciliation, and shutdown orchestration."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

from controller.config_state import (
    BACKEND_HOST,
    BACKEND_PORT,
    ControllerError,
    ControllerPaths,
    _append_server_log,
    _response_from_state,
    build_response,
    default_paths,
    read_env_vars,
    read_state,
    resolve_active_model,
    resolve_facade_attr,
    resolve_ollama_base_url,
    resolve_ollama_keep_alive,
    resolve_ollama_num_ctx,
    write_state,
)
from controller.ollama_http import (
    check_backend_health,
    get_ollama_installed_models,
    get_ollama_running_models,
    is_ollama_ready,
    load_ollama_model,
    unload_ollama_model,
    verify_model_uses_gpu,
)
from controller.process_win import (
    DETACHED_FLAGS,
    _hidden_startupinfo,
    find_listening_pid,
    get_process_cmdline,
    is_mars_backend_cmdline,
    is_pid_running,
    kill_ollama_processes,
    kill_pid_tree,
)


def _call(facade: Any, name: str, default: Any, *args: Any, **kwargs: Any) -> Any:
    fn = resolve_facade_attr(facade, name, default)
    if facade is not None and fn is default:
        return fn(*args, facade=facade, **kwargs)
    return fn(*args, **kwargs)


def _clean_stale_pids(
    state: dict[str, Any],
    *,
    facade: Any = None,
) -> tuple[dict[str, Any], bool]:
    is_running_fn = resolve_facade_attr(facade, "is_pid_running", is_pid_running)
    updated = dict(state)
    changed = False
    for key in ("worker_pid", "backend_pid", "ollama_pid"):
        pid = updated.get(key)
        if pid is not None and not is_running_fn(pid):
            updated[key] = None
            changed = True
    return updated, changed


def get_status(
    paths: ControllerPaths | None = None,
    *,
    facade: Any = None,
) -> dict[str, Any]:
    paths = paths or resolve_facade_attr(facade, "default_paths", default_paths)()
    env_vars = resolve_facade_attr(facade, "read_env_vars", read_env_vars)(paths.env_file)
    token = env_vars.get("MARS_API_TOKEN", "")

    read_state_fn = resolve_facade_attr(facade, "read_state", read_state)
    write_state_fn = resolve_facade_attr(facade, "write_state", write_state)
    resp_from_state_fn = resolve_facade_attr(
        facade, "_response_from_state", _response_from_state
    )

    state = read_state_fn(paths)
    state, changed = _call(facade, "_clean_stale_pids", _clean_stale_pids, state)

    current_status = state.get("status")
    worker_pid = state.get("worker_pid")

    # Active background startup/shutdown in progress.
    if current_status in ("starting", "stopping") and worker_pid is not None:
        if changed:
            write_state_fn(paths, state)
        return resp_from_state_fn(state, ok=True)

    healthy, _status_code, _health_body = _call(
        facade, "check_backend_health", check_backend_health, token
    )
    if healthy:
        if current_status != "running" or changed or state.get("phase") is not None:
            state = write_state_fn(
                paths,
                {
                    **state,
                    "status": "running",
                    "phase": None,
                    "worker_pid": None,
                    "message": "Server aktif dan siap digunakan.",
                },
            )
        return resp_from_state_fn(state, ok=True)

    if current_status in ("starting", "stopping") and worker_pid is None:
        state = write_state_fn(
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
        return resp_from_state_fn(state, ok=True)

    if current_status == "error":
        if changed:
            state = write_state_fn(paths, state)
        return resp_from_state_fn(state, ok=False)

    if current_status == "running" or changed:
        state = write_state_fn(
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
        return resp_from_state_fn(state, ok=True)

    return resp_from_state_fn(state, ok=True)


def spawn_start_worker(
    paths: ControllerPaths,
    *,
    facade: Any = None,
) -> subprocess.Popen[bytes]:
    python_exe = paths.server_python if paths.server_python.exists() else Path(sys.executable)
    startupinfo_fn = resolve_facade_attr(
        facade, "_hidden_startupinfo", _hidden_startupinfo
    )
    detached_flags = resolve_facade_attr(facade, "DETACHED_FLAGS", DETACHED_FLAGS)
    kwargs: dict[str, Any] = {
        "cwd": str(paths.root_dir),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = detached_flags
        kwargs["startupinfo"] = startupinfo_fn()
    return subprocess.Popen(
        [str(python_exe), str(paths.controller_script), "--run-start"],
        **kwargs,
    )


def start_server(
    paths: ControllerPaths | None = None,
    *,
    facade: Any = None,
) -> dict[str, Any]:
    paths = paths or resolve_facade_attr(facade, "default_paths", default_paths)()
    current = _call(facade, "get_status", get_status, paths)

    if current["status"] in ("running", "starting", "stopping"):
        return current

    read_env_fn = resolve_facade_attr(facade, "read_env_vars", read_env_vars)
    resolve_model_fn = resolve_facade_attr(
        facade, "resolve_active_model", resolve_active_model
    )
    write_state_fn = resolve_facade_attr(facade, "write_state", write_state)
    read_state_fn = resolve_facade_attr(facade, "read_state", read_state)
    build_resp_fn = resolve_facade_attr(facade, "build_response", build_response)
    resp_from_state_fn = resolve_facade_attr(
        facade, "_response_from_state", _response_from_state
    )

    env_vars = read_env_fn(paths.env_file)
    try:
        model = resolve_model_fn(env_vars, paths.active_model_file)
    except ControllerError as exc:
        err_state = write_state_fn(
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
        return resp_from_state_fn(err_state, ok=False)

    starter_pid = os.getpid()
    write_state_fn(
        paths,
        {
            "status": "starting",
            "phase": "starting_ollama",
            "backend_pid": None,
            "ollama_pid": None,
            "worker_pid": starter_pid,
            "started_ollama": False,
            "model": model,
            "message": "Menyalakan Ollama...",
        },
    )

    try:
        worker = _call(facade, "spawn_start_worker", spawn_start_worker, paths)
    except Exception as exc:
        err_state = write_state_fn(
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
        return resp_from_state_fn(err_state, ok=False)

    latest = read_state_fn(paths)
    if latest.get("status") == "starting" and latest.get("worker_pid") in (
        None,
        starter_pid,
    ):
        write_state_fn(paths, {**latest, "worker_pid": worker.pid})

    return build_resp_fn(
        ok=True,
        status="starting",
        phase="starting_ollama",
        backend_pid=None,
        ollama_pid=None,
        message="Menyalakan Ollama...",
    )


def _spawn_ollama_serve(
    paths: ControllerPaths,
    *,
    facade: Any = None,
) -> subprocess.Popen[bytes]:
    ollama_bin = shutil.which("ollama") or "ollama"
    env = os.environ.copy()
    env["OLLAMA_FLASH_ATTENTION"] = "1"
    env["OLLAMA_KV_CACHE_TYPE"] = "q8_0"
    if not env.get("OLLAMA_MAX_LOADED_MODELS"):
        env["OLLAMA_MAX_LOADED_MODELS"] = "1"
    if not env.get("OLLAMA_NUM_PARALLEL"):
        env["OLLAMA_NUM_PARALLEL"] = "1"

    startupinfo_fn = resolve_facade_attr(
        facade, "_hidden_startupinfo", _hidden_startupinfo
    )
    detached_flags = resolve_facade_attr(facade, "DETACHED_FLAGS", DETACHED_FLAGS)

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
            kwargs["creationflags"] = detached_flags
            kwargs["startupinfo"] = startupinfo_fn()
        return subprocess.Popen([ollama_bin, "serve"], **kwargs)
    finally:
        log_handle.close()


def _spawn_uvicorn_backend(
    paths: ControllerPaths,
    *,
    facade: Any = None,
) -> subprocess.Popen[bytes]:
    if not paths.server_python.exists():
        raise ControllerError(f"Python virtual environment tidak ditemukan: {paths.server_python}")

    startupinfo_fn = resolve_facade_attr(
        facade, "_hidden_startupinfo", _hidden_startupinfo
    )
    detached_flags = resolve_facade_attr(facade, "DETACHED_FLAGS", DETACHED_FLAGS)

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
            kwargs["creationflags"] = detached_flags
            kwargs["startupinfo"] = startupinfo_fn()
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
    port_release_attempts: int = 15,
    port_release_interval: float = 0.2,
    facade: Any = None,
) -> dict[str, Any]:
    paths = paths or resolve_facade_attr(facade, "default_paths", default_paths)()
    paths.runtime_dir.mkdir(parents=True, exist_ok=True)
    paths.server_log_file.write_text("", encoding="utf-8")

    read_env_fn = resolve_facade_attr(facade, "read_env_vars", read_env_vars)
    resolve_url_fn = resolve_facade_attr(
        facade, "resolve_ollama_base_url", resolve_ollama_base_url
    )
    resolve_num_ctx_fn = resolve_facade_attr(
        facade, "resolve_ollama_num_ctx", resolve_ollama_num_ctx
    )
    resolve_keep_alive_fn = resolve_facade_attr(
        facade, "resolve_ollama_keep_alive", resolve_ollama_keep_alive
    )
    resolve_model_fn = resolve_facade_attr(
        facade, "resolve_active_model", resolve_active_model
    )
    append_log_fn = resolve_facade_attr(facade, "_append_server_log", _append_server_log)
    write_state_fn = resolve_facade_attr(facade, "write_state", write_state)
    resp_from_state_fn = resolve_facade_attr(
        facade, "_response_from_state", _response_from_state
    )

    worker_pid = os.getpid()
    env_vars = read_env_fn(paths.env_file)
    token = env_vars.get("MARS_API_TOKEN", "")
    ollama_base_url = resolve_url_fn(env_vars)
    ollama_num_ctx = resolve_num_ctx_fn(env_vars)
    ollama_keep_alive = resolve_keep_alive_fn(env_vars)

    ollama_proc: subprocess.Popen[Any] | None = None
    ollama_pid: int | None = None
    started_ollama = False
    backend_proc: subprocess.Popen[Any] | None = None
    backend_pid: int | None = None
    adopted_backend = False
    model: str | None = None
    model_loaded = False

    try:
        model = resolve_model_fn(env_vars, paths.active_model_file)
        append_log_fn(paths, f"Starting local stack (model={model})")

        write_state_fn(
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

        if not _call(facade, "is_ollama_ready", is_ollama_ready, ollama_base_url):
            append_log_fn(paths, "Ollama is not ready; spawning ollama serve")
            ollama_proc = _call(facade, "_spawn_ollama_serve", _spawn_ollama_serve, paths)
            ollama_pid = ollama_proc.pid
            started_ollama = True
            write_state_fn(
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
                if _call(facade, "is_ollama_ready", is_ollama_ready, ollama_base_url):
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
            append_log_fn(paths, "Ollama is already running")

        write_state_fn(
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

        installed = _call(
            facade,
            "get_ollama_installed_models",
            get_ollama_installed_models,
            ollama_base_url,
        )
        if model not in installed:
            raise ControllerError(
                f"Model '{model}' tidak terpasang. Jalankan scripts\\create_model.ps1 terlebih dahulu."
            )

        _call(
            facade,
            "load_ollama_model",
            load_ollama_model,
            ollama_base_url,
            model,
            num_ctx=ollama_num_ctx,
            keep_alive=ollama_keep_alive,
        )
        model_loaded = True
        _call(facade, "verify_model_uses_gpu", verify_model_uses_gpu, ollama_base_url, model)
        append_log_fn(paths, f"GPU verification passed for model {model}")

        write_state_fn(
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

        existing_pid = _call(
            facade, "find_listening_pid", find_listening_pid, BACKEND_PORT
        )
        if existing_pid is not None:
            healthy, status_code, _body = _call(
                facade, "check_backend_health", check_backend_health, token
            )
            if healthy:
                backend_pid = existing_pid
                adopted_backend = True
                append_log_fn(
                    paths,
                    f"Adopted existing healthy backend on port {BACKEND_PORT} (backend_pid={backend_pid})",
                )
            else:
                cmdline = _call(
                    facade, "get_process_cmdline", get_process_cmdline, existing_pid
                )
                is_mars_fn = resolve_facade_attr(
                    facade, "is_mars_backend_cmdline", is_mars_backend_cmdline
                )
                if status_code in (401, 403, 503) or is_mars_fn(cmdline):
                    append_log_fn(
                        paths,
                        f"Terminating stale Mars backend on port {BACKEND_PORT} "
                        f"(pid={existing_pid}, status_code={status_code})",
                    )
                    _call(facade, "kill_pid_tree", kill_pid_tree, existing_pid)
                    port_freed = False
                    for _ in range(port_release_attempts):
                        if (
                            _call(
                                facade,
                                "find_listening_pid",
                                find_listening_pid,
                                BACKEND_PORT,
                            )
                            is None
                        ):
                            port_freed = True
                            break
                        time.sleep(port_release_interval)
                    if not port_freed:
                        raise ControllerError(
                            f"Port {BACKEND_PORT} masih digunakan setelah mencoba menghentikan "
                            f"backend lama (PID {existing_pid})."
                        )
                else:
                    raise ControllerError(
                        f"Port {BACKEND_PORT} sedang digunakan oleh proses lain (PID {existing_pid}). "
                        "Hentikan proses tersebut terlebih dahulu sebelum menyalakan server."
                    )

        if not adopted_backend:
            backend_proc = _call(
                facade, "_spawn_uvicorn_backend", _spawn_uvicorn_backend, paths
            )
            backend_pid = backend_proc.pid
            write_state_fn(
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
                healthy, _code, _body = _call(
                    facade, "check_backend_health", check_backend_health, token
                )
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

        append_log_fn(paths, f"Backend ready (backend_pid={backend_pid}, ollama_pid={ollama_pid})")
        final_state = write_state_fn(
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
        return resp_from_state_fn(final_state, ok=True)
    except Exception as exc:
        err_msg = str(exc) or "Gagal menjalankan server lokal."
        append_log_fn(paths, f"Startup failed: {err_msg}")

        if backend_pid is not None and not adopted_backend:
            _call(facade, "kill_pid_tree", kill_pid_tree, backend_pid)
        if model_loaded and model:
            try:
                _call(
                    facade,
                    "unload_ollama_model",
                    unload_ollama_model,
                    ollama_base_url,
                    model,
                )
            except Exception:
                pass
        if started_ollama and ollama_pid is not None:
            _call(facade, "kill_pid_tree", kill_pid_tree, ollama_pid)

        err_state = write_state_fn(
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
        return resp_from_state_fn(err_state, ok=False)


def stop_server(
    paths: ControllerPaths | None = None,
    *,
    facade: Any = None,
) -> dict[str, Any]:
    paths = paths or resolve_facade_attr(facade, "default_paths", default_paths)()
    read_env_fn = resolve_facade_attr(facade, "read_env_vars", read_env_vars)
    resolve_url_fn = resolve_facade_attr(
        facade, "resolve_ollama_base_url", resolve_ollama_base_url
    )
    read_state_fn = resolve_facade_attr(facade, "read_state", read_state)
    write_state_fn = resolve_facade_attr(facade, "write_state", write_state)
    is_running_fn = resolve_facade_attr(facade, "is_pid_running", is_pid_running)
    resp_from_state_fn = resolve_facade_attr(
        facade, "_response_from_state", _response_from_state
    )

    env_vars = read_env_fn(paths.env_file)
    ollama_base_url = resolve_url_fn(env_vars)

    state = read_state_fn(paths)
    worker_pid = state.get("worker_pid")
    backend_pid = state.get("backend_pid")
    ollama_pid = state.get("ollama_pid")
    model = state.get("model")

    stop_worker_pid = os.getpid()

    # Stop any in-flight startup worker before tearing down services.
    if worker_pid is not None and worker_pid != stop_worker_pid and is_running_fn(worker_pid):
        _call(facade, "kill_pid_tree", kill_pid_tree, worker_pid)

    write_state_fn(
        paths,
        {
            "status": "stopping",
            "phase": "unloading_model",
            "backend_pid": backend_pid,
            "ollama_pid": ollama_pid,
            "worker_pid": stop_worker_pid,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Melepas VRAM...",
        },
    )

    try:
        running_models = _call(
            facade,
            "get_ollama_running_models",
            get_ollama_running_models,
            ollama_base_url,
            timeout=5.0,
        )
    except Exception:
        running_models = []

    for entry in running_models:
        running_name = entry.get("name") or entry.get("model")
        if isinstance(running_name, str) and running_name.strip():
            try:
                _call(
                    facade,
                    "unload_ollama_model",
                    unload_ollama_model,
                    ollama_base_url,
                    running_name.strip(),
                    timeout=15.0,
                )
            except Exception:
                pass

    write_state_fn(
        paths,
        {
            "status": "stopping",
            "phase": "stopping_backend",
            "backend_pid": backend_pid,
            "ollama_pid": ollama_pid,
            "worker_pid": stop_worker_pid,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Menghentikan server...",
        },
    )

    if backend_pid is not None and is_running_fn(backend_pid):
        _call(facade, "kill_pid_tree", kill_pid_tree, backend_pid)

    listening_pid = _call(
        facade, "find_listening_pid", find_listening_pid, BACKEND_PORT
    )
    if listening_pid is not None and listening_pid != backend_pid:
        _call(facade, "kill_pid_tree", kill_pid_tree, listening_pid)

    write_state_fn(
        paths,
        {
            "status": "stopping",
            "phase": "stopping_ollama",
            "backend_pid": None,
            "ollama_pid": ollama_pid,
            "worker_pid": stop_worker_pid,
            "started_ollama": state.get("started_ollama", False),
            "model": model,
            "message": "Mematikan Ollama...",
        },
    )

    if ollama_pid is not None and is_running_fn(ollama_pid):
        _call(facade, "kill_pid_tree", kill_pid_tree, ollama_pid)
    _call(facade, "kill_ollama_processes", kill_ollama_processes)

    stopped_state = write_state_fn(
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
    return resp_from_state_fn(stopped_state, ok=True)
