"""Windows/POSIX hidden process inspection and termination helpers."""

from __future__ import annotations

import ctypes
import os
import subprocess
from typing import Any

from controller.config_state import BACKEND_PORT, resolve_facade_attr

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


def _run_hidden_command(
    args: list[str],
    *,
    timeout: float = 10.0,
    facade: Any = None,
) -> subprocess.CompletedProcess[str]:
    startupinfo_fn = resolve_facade_attr(
        facade, "_hidden_startupinfo", _hidden_startupinfo
    )
    create_no_window = resolve_facade_attr(
        facade, "CREATE_NO_WINDOW", CREATE_NO_WINDOW
    )
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = create_no_window
        kwargs["startupinfo"] = startupinfo_fn()
    return subprocess.run(args, **kwargs)


def kill_pid_tree(pid: int | None, *, facade: Any = None) -> bool:
    if pid is None or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        run_cmd = resolve_facade_attr(
            facade, "_run_hidden_command", _run_hidden_command
        )
        try:
            result = run_cmd(["taskkill", "/F", "/T", "/PID", str(pid)])
            return result.returncode == 0
        except Exception:
            return False
    try:
        os.kill(pid, 15)
        return True
    except OSError:
        return False


def kill_ollama_processes(*, facade: Any = None) -> bool:
    if os.name == "nt":
        run_cmd = resolve_facade_attr(
            facade, "_run_hidden_command", _run_hidden_command
        )
        try:
            result = run_cmd(["taskkill", "/F", "/IM", "ollama.exe"])
            return result.returncode == 0
        except Exception:
            return False
    return False


def find_listening_pid(
    port: int = BACKEND_PORT,
    *,
    facade: Any = None,
) -> int | None:
    if os.name != "nt":
        return None
    run_cmd = resolve_facade_attr(
        facade, "_run_hidden_command", _run_hidden_command
    )
    try:
        result = run_cmd(["netstat", "-ano", "-p", "TCP"], timeout=5.0)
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


def get_process_cmdline(pid: int | None, *, facade: Any = None) -> str | None:
    if pid is None or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if os.name == "nt":
        run_cmd = resolve_facade_attr(
            facade, "_run_hidden_command", _run_hidden_command
        )
        try:
            result = run_cmd(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    (
                        f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' "
                        "-ErrorAction SilentlyContinue).CommandLine"
                    ),
                ],
                timeout=5.0,
            )
        except Exception:
            return None
        if result.returncode != 0:
            return None
        cmdline = (result.stdout or "").strip()
        return cmdline or None

    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            raw = handle.read()
        decoded = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
        return decoded or None
    except OSError:
        return None


def is_mars_backend_cmdline(cmdline: str | None) -> bool:
    if not isinstance(cmdline, str) or not cmdline.strip():
        return False
    lowered = cmdline.lower()
    if "app.main:app" in lowered:
        return True
    return "uvicorn" in lowered and (
        "app.main" in lowered or "mars-web-translator" in lowered
    )
