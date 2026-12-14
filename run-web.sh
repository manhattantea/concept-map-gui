#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

MODE="open"
case "${1:-}" in
  --build-only)
    MODE="build-only"
    ;;
  --serve)
    MODE="serve"
    ;;
  "")
    MODE="open"
    ;;
  *)
    echo "Usage: $0 [--build-only | --serve]" >&2
    exit 1
    ;;
esac

if [[ -x ".venv/bin/python" ]]; then
  PYTHON_CMD=(.venv/bin/python)
elif command -v uv >/dev/null 2>&1; then
  PYTHON_CMD=(uv run python)
else
  PYTHON_CMD=(python3)
fi

"${PYTHON_CMD[@]}" web/build.py

if [[ "$MODE" == "build-only" ]]; then
  exit 0
fi

if [[ "$MODE" == "serve" ]]; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  echo "Serving Concept Map Studio:"
  echo "  Local:   http://localhost:8765/"
  if [[ -n "$LAN_IP" ]]; then
    echo "  LAN/Android: http://${LAN_IP}:8765/"
  fi
  exec "${PYTHON_CMD[@]}" -m http.server 8765 --directory web --bind 0.0.0.0
fi

INDEX_PATH="$SCRIPT_DIR/web/index.html"
if command -v wslpath >/dev/null 2>&1 && command -v explorer.exe >/dev/null 2>&1; then
  WIN_PATH="$(wslpath -w "$INDEX_PATH")"
  explorer.exe "$WIN_PATH" >/dev/null 2>&1 || true
elif command -v wslview >/dev/null 2>&1; then
  wslview "$INDEX_PATH" >/dev/null 2>&1 || true
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$INDEX_PATH" >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then
  open "$INDEX_PATH"
else
  echo "Open in browser: file://${INDEX_PATH}"
fi
