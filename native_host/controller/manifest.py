"""Chrome/Chromium Native Messaging manifest validation and generation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from controller.config_state import (
    EXTENSION_ID_RE,
    HOST_NAME,
    ControllerPaths,
    default_paths,
    resolve_facade_attr,
)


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
    *,
    facade: Any = None,
) -> Path:
    paths = paths or resolve_facade_attr(facade, "default_paths", default_paths)()
    parse_fn = resolve_facade_attr(facade, "parse_extension_ids", parse_extension_ids)
    extension_ids = parse_fn(raw_extension_ids)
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
