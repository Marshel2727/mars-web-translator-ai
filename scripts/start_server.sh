#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_DIR="$ROOT/server"

if [ -x "$SERVER_DIR/venv/bin/python" ]; then
  PYTHON="$SERVER_DIR/venv/bin/python"
elif [ -x "$SERVER_DIR/venv/bin/python3" ]; then
  PYTHON="$SERVER_DIR/venv/bin/python3"
elif [ -x "$SERVER_DIR/venv/Scripts/python.exe" ]; then
  PYTHON="$SERVER_DIR/venv/Scripts/python.exe"
else
  echo "Error: Python virtual environment not found under $SERVER_DIR/venv" >&2
  exit 1
fi

cd "$SERVER_DIR"

exec "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
