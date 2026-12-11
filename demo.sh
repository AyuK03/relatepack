#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ "${1:-}" == "--docker" ]]; then
  echo "Starting Docker demo (Ollama llama3.2:3b + RelatePack Chat UI)..."
  exec docker compose -f compose.demo.yaml up --build
fi

STORE="${RELATEPACK_STORE:-data/eng_vault.rl}"
WANTED_MODEL="${RELATEPACK_MODEL:-}"
DEFAULT_MODEL="llama3.2:3b"
PORT="${PORT:-8000}"

# Ensure dependencies are installed
if [[ ! -x ".venv/bin/relatepack" ]]; then
  if command -v uv >/dev/null 2>&1; then
    uv sync --frozen
  else
    echo "Error: .venv/bin/relatepack not found and 'uv' is not installed." >&2
    exit 1
  fi
fi

# Pick first free port starting at $PORT so it never fails with "Address already in use"
PORT=$(.venv/bin/python -c "
import socket, sys
p = int(sys.argv[1])
while p < 8100:
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1', p)) != 0:
            print(p)
            break
    p += 1
" "$PORT")

ARGS=(serve --store "$STORE" --host 127.0.0.1 --port "$PORT")

# Auto-detect Ollama if running locally and pick an available chat model
OLLAMA_URL="${OLLAMA_HOST:-http://127.0.0.1:11434}"
if TAGS=$(curl -fsS --max-time 2 "$OLLAMA_URL/api/tags" 2>/dev/null); then
  export OLLAMA_HOST="$OLLAMA_URL"
  MODEL=$(.venv/bin/python -c "
import json, sys
tags = json.loads(sys.argv[1]).get('models', [])
wanted = sys.argv[2]
default = sys.argv[3]
names = [m.get('name', '') for m in tags]
if wanted and wanted in names:
    print(wanted)
elif default in names:
    print(default)
else:
    chat = [m.get('name', '') for m in tags if 'embed' not in m.get('name', '').lower()]
    print(chat[0] if chat else '')
" "$TAGS" "$WANTED_MODEL" "$DEFAULT_MODEL")

  if [[ -z "$MODEL" ]]; then
    MODEL="${WANTED_MODEL:-$DEFAULT_MODEL}"
    echo "Pulling $MODEL from Ollama ($OLLAMA_URL)..."
    curl -fsS "$OLLAMA_URL/api/pull" -d "{\"name\":\"$MODEL\"}" >/dev/null
  fi
  ARGS+=(--model "$MODEL")
  echo "Ollama detected at $OLLAMA_HOST (model: $MODEL)"
else
  echo "Ollama not running — starting in offline graph-only mode (run './demo.sh --docker' for Llama 3.2)."
fi

echo "Open: http://127.0.0.1:$PORT"
exec .venv/bin/relatepack "${ARGS[@]}"
