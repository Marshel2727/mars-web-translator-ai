"""Detached local server lifecycle controller for Mars Web Translator AI.

Uses Python standard library only so it can run reliably inside `server/venv`
without extra runtime dependencies or opening visible Windows console windows.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

NATIVE_DIR = Path(__file__).resolve().parent
if str(NATIVE_DIR) not in sys.path:
    sys.path.insert(0, str(NATIVE_DIR))

from controller import (  # noqa: E402
    BACKEND_HEALTH_URL,
    BACKEND_HOST,
    BACKEND_PORT,
    CREATE_NEW_PROCESS_GROUP,
    CREATE_NO_WINDOW,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_KEEP_ALIVE,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_NUM_CTX,
    DETACHED_FLAGS,
    EXTENSION_ID_RE,
    HOST_NAME,
    VALID_STATUSES,
    ControllerError,
    ControllerPaths,
    _append_server_log,
    _clean_stale_pids,
    _hidden_startupinfo,
    _response_from_state,
    _run_hidden_command,
    _spawn_ollama_serve,
    _spawn_uvicorn_backend,
    build_response,
    canonicalize_model_name,
    check_backend_health,
    default_paths,
    default_state,
    find_listening_pid,
    generate_manifest,
    get_ollama_installed_models,
    get_ollama_running_models,
    get_process_cmdline,
    get_status,
    http_request_json,
    is_mars_backend_cmdline,
    is_ollama_ready,
    is_pid_running,
    kill_ollama_processes,
    kill_pid_tree,
    load_ollama_model,
    parse_extension_ids,
    read_env_vars,
    read_state,
    resolve_active_model,
    resolve_ollama_base_url,
    resolve_ollama_keep_alive,
    resolve_ollama_num_ctx,
    run_start_worker,
    spawn_start_worker,
    start_server,
    stop_server,
    unload_ollama_model,
    utc_now_iso,
    verify_model_uses_gpu,
    write_state,
)

__all__ = [
    "BACKEND_HEALTH_URL",
    "BACKEND_HOST",
    "BACKEND_PORT",
    "CREATE_NEW_PROCESS_GROUP",
    "CREATE_NO_WINDOW",
    "ControllerError",
    "ControllerPaths",
    "DEFAULT_OLLAMA_BASE_URL",
    "DEFAULT_OLLAMA_KEEP_ALIVE",
    "DEFAULT_OLLAMA_MODEL",
    "DEFAULT_OLLAMA_NUM_CTX",
    "DETACHED_FLAGS",
    "EXTENSION_ID_RE",
    "HOST_NAME",
    "VALID_STATUSES",
    "_append_server_log",
    "_clean_stale_pids",
    "_hidden_startupinfo",
    "_response_from_state",
    "_run_hidden_command",
    "_spawn_ollama_serve",
    "_spawn_uvicorn_backend",
    "build_response",
    "canonicalize_model_name",
    "check_backend_health",
    "default_paths",
    "default_state",
    "find_listening_pid",
    "generate_manifest",
    "get_ollama_installed_models",
    "get_ollama_running_models",
    "get_process_cmdline",
    "get_status",
    "http_request_json",
    "is_mars_backend_cmdline",
    "is_ollama_ready",
    "is_pid_running",
    "kill_ollama_processes",
    "kill_pid_tree",
    "load_ollama_model",
    "main",
    "parse_extension_ids",
    "read_env_vars",
    "read_state",
    "resolve_active_model",
    "resolve_ollama_base_url",
    "resolve_ollama_keep_alive",
    "resolve_ollama_num_ctx",
    "run_start_worker",
    "spawn_start_worker",
    "start_server",
    "stop_server",
    "unload_ollama_model",
    "utc_now_iso",
    "verify_model_uses_gpu",
    "write_state",
]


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
