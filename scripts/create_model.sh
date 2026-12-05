#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_NAME="mars-translator-gemma4:latest"

ollama pull gemma4:e4b-it-qat
ollama create "$MODEL_NAME" -f "$ROOT/Modelfile"
ollama show "$MODEL_NAME"
