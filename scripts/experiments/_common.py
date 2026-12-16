"""Shared runner utilities for 1-to-1 reproducible Bab 3 experiment scripts."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
_VENV_CANDIDATE = REPO_ROOT / "server" / "venv" / "Scripts" / "python.exe"
VENV_PYTHON = str(_VENV_CANDIDATE) if _VENV_CANDIDATE.exists() else sys.executable
SYSTEM_PYTHON = shutil.which("python") or sys.executable


def _resolve_python(runner: str | None) -> str:
    if runner == "system":
        return SYSTEM_PYTHON
    return VENV_PYTHON


def _build_step_command(step: dict[str, Any], default_runner: str) -> list[str]:
    runner = str(step.get("runner") or default_runner)
    py_exe = _resolve_python(runner)
    script_rel = str(step["script"])
    args = [str(a) for a in step.get("args", [])]
    return [py_exe, script_rel, *args]


def _normalize_steps(spec: dict[str, Any]) -> list[dict[str, Any]]:
    default_runner = str(spec.get("runner") or "venv")
    raw_steps = spec.get("steps")
    if isinstance(raw_steps, list) and raw_steps:
        normalized: list[dict[str, Any]] = []
        for idx, step in enumerate(raw_steps, start=1):
            cmd = _build_step_command(step, default_runner)
            step_env = dict(spec.get("env") or {})
            step_env.update({str(k): str(v) for k, v in (step.get("env") or {}).items()})
            step_env.setdefault("NO_PROXY", "127.0.0.1,localhost")
            normalized.append(
                {
                    "name": step.get("name") or f"Step {idx}",
                    "runner": str(step.get("runner") or default_runner),
                    "script": str(step["script"]),
                    "args": [str(a) for a in step.get("args", [])],
                    "command": cmd,
                    "env": step_env,
                    "outputs": [str(o) for o in step.get("outputs", [])],
                    "lock_check": str(step["lock_check"]) if step.get("lock_check") else None,
                }
            )
        return normalized

    cmd = _build_step_command(spec, default_runner)
    step_env = {str(k): str(v) for k, v in (spec.get("env") or {}).items()}
    step_env.setdefault("NO_PROXY", "127.0.0.1,localhost")
    return [
        {
            "name": str(spec.get("title") or spec.get("code") or "Run"),
            "runner": default_runner,
            "script": str(spec["script"]),
            "args": [str(a) for a in spec.get("args", [])],
            "command": cmd,
            "env": step_env,
            "outputs": [str(o) for o in spec.get("outputs", [])],
            "lock_check": str(spec["lock_check"]) if spec.get("lock_check") else None,
        }
    ]


def build_dry_run_payload(spec: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-serializable summary of spec and full resolved commands."""
    steps = _normalize_steps(spec)
    return {
        "code": spec.get("code"),
        "title": spec.get("title"),
        "description": spec.get("description"),
        "dataset": spec.get("dataset"),
        "outputs": spec.get("outputs", []),
        "commands": [step["command"] for step in steps],
        "steps": steps,
        "spec": spec,
    }


def run_experiment_cli(
    spec: dict[str, Any],
    argv: Sequence[str] | None = None,
    *,
    extra_parser: argparse.ArgumentParser | None = None,
) -> int:
    """Standard CLI entrypoint for reproducible experiment scripts."""
    parents = [extra_parser] if extra_parser is not None else []
    parser = argparse.ArgumentParser(
        description=str(spec.get("title") or spec.get("code") or "MarsTranslator experiment"),
        parents=parents,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print experiment specification JSON and full commands without executing.",
    )
    parser.add_argument(
        "--print-json",
        action="store_true",
        help="Alias for --dry-run (print JSON spec and resolved commands, exit 0).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    payload = build_dry_run_payload(spec)
    if args.dry_run or args.print_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    for step in payload["steps"]:
        lock_rel = step.get("lock_check")
        if lock_rel:
            lock_path = REPO_ROOT / lock_rel
            if lock_path.exists():
                print(
                    f"[ERROR] Berkas kunci Excel terdeteksi ({lock_path}). "
                    "Tutup Artikel/Data_Evaluasi_Bab3_MarsTranslator.xlsx di Microsoft Excel terlebih dahulu.",
                    file=sys.stderr,
                )
                return 1

        env = os.environ.copy()
        env.setdefault("PYTHONUTF8", "1")
        env.update(step["env"])
        print(f"[{spec.get('code', 'EXP')}] Running {step['name']}: {' '.join(step['command'])}")
        completed = subprocess.run(
            step["command"],
            cwd=str(REPO_ROOT),
            env=env,
            check=False,
        )
        if completed.returncode != 0:
            print(
                f"[{spec.get('code', 'EXP')}] Step failed with exit code {completed.returncode}: {step['name']}",
                file=sys.stderr,
            )
            return int(completed.returncode)
    return 0
