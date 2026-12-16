"""Chrome/Chromium Native Messaging host for Mars Web Translator AI."""

from __future__ import annotations

import io
import json
import logging
import os
from pathlib import Path
import struct
import sys
from typing import Any, BinaryIO

NATIVE_DIR = Path(__file__).resolve().parent
if str(NATIVE_DIR) not in sys.path:
    sys.path.insert(0, str(NATIVE_DIR))

import server_controller  # noqa: E402

MAX_MESSAGE_BYTES = 1024 * 1024  # 1 MiB safety limit for Native Messaging stdin


class FramingOverflowError(ValueError):
    """Raised when a Native Messaging length prefix exceeds MAX_MESSAGE_BYTES."""


def configure_logging(log_file: Path | None = None) -> logging.Logger:
    paths = server_controller.default_paths()
    target = log_file or paths.native_host_log_file
    target.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("mars.native_host")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.FileHandler(target, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        logger.addHandler(handler)
    return logger


def enable_windows_binary_stdio(
    stdin_stream: BinaryIO | None = None,
    stdout_stream: BinaryIO | None = None,
) -> None:
    if sys.platform != "win32":
        return
    import msvcrt

    for stream in (stdin_stream or sys.stdin, stdout_stream or sys.stdout):
        try:
            fd = stream.fileno()
        except (AttributeError, io.UnsupportedOperation, OSError):
            continue
        msvcrt.setmode(fd, os.O_BINARY)


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_message(stream: BinaryIO) -> Any | None:
    raw_length = _read_exact(stream, 4)
    if not raw_length:
        return None
    if len(raw_length) < 4:
        raise EOFError("Truncated Native Messaging length prefix")

    (msg_length,) = struct.unpack("<I", raw_length)
    if msg_length == 0:
        raise ValueError("Empty Native Messaging payload")
    if msg_length > MAX_MESSAGE_BYTES:
        raise FramingOverflowError(
            f"Native Messaging payload exceeds limit: {msg_length} bytes"
        )

    raw_payload = _read_exact(stream, msg_length)
    if len(raw_payload) < msg_length:
        raise EOFError("Truncated Native Messaging JSON payload")

    return json.loads(raw_payload.decode("utf-8"))


def write_message(stream: BinaryIO, payload: dict[str, Any]) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    header = struct.pack("<I", len(encoded))
    stream.write(header)
    stream.write(encoded)
    stream.flush()


def handle_request(request: Any, *, paths: server_controller.ControllerPaths | None = None) -> dict[str, Any]:
    if not isinstance(request, dict):
        return server_controller.build_response(
            ok=False,
            status="error",
            message="Format request harus berupa objek JSON.",
        )

    action = request.get("action")
    if action == "status":
        return server_controller.get_status(paths)
    if action == "start":
        return server_controller.start_server(paths)
    if action == "stop":
        return server_controller.stop_server(paths)

    return server_controller.build_response(
        ok=False,
        status="error",
        message=f"Aksi tidak dikenal: {action!r}. Gunakan status, start, atau stop.",
    )


def serve_streams(
    stdin_stream: BinaryIO,
    stdout_stream: BinaryIO,
    *,
    logger: logging.Logger | None = None,
    paths: server_controller.ControllerPaths | None = None,
) -> int:
    log = logger or configure_logging()

    while True:
        try:
            request = read_message(stdin_stream)
        except EOFError as exc:
            log.warning("EOF while reading native message: %s", exc)
            return 0
        except FramingOverflowError as exc:
            log.error("Native message framing overflow; closing stream: %s", exc)
            write_message(
                stdout_stream,
                server_controller.build_response(
                    ok=False,
                    status="error",
                    message=f"Pesan Native Messaging tidak valid: {exc}",
                ),
            )
            return 1
        except Exception as exc:
            log.exception("Invalid native message input: %s", exc)
            write_message(
                stdout_stream,
                server_controller.build_response(
                    ok=False,
                    status="error",
                    message=f"Pesan Native Messaging tidak valid: {exc}",
                ),
            )
            continue

        if request is None:
            return 0

        action = request.get("action") if isinstance(request, dict) else None
        log.info("Received action=%r", action)
        try:
            response = handle_request(request, paths=paths)
        except Exception as exc:
            log.exception("Unhandled error handling action=%r", action)
            response = server_controller.build_response(
                ok=False,
                status="error",
                message=f"Kesalahan internal native host: {exc}",
            )

        write_message(stdout_stream, response)


def main() -> int:
    enable_windows_binary_stdio()
    logger = configure_logging()
    return serve_streams(sys.stdin.buffer, sys.stdout.buffer, logger=logger)


if __name__ == "__main__":
    raise SystemExit(main())
