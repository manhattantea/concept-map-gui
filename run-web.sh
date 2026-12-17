#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

usage() {
  cat <<'EOF'
Usage: ./run-web.sh [command] [args...]

Commands:
  dev (default)   Start Go dev server with live local web/ assets (http://127.0.0.1:8765)
  live            Start Go dev server + Div Inspector bridge (http://127.0.0.1:8766) and open browser
  build           Build native binary to dist/concept-map-studio
  build-win       Cross-compile Windows binary to dist/concept-map-studio.exe
  test            Run Go test suite
  static          Rebuild standalone web/data.js via web/build.py
  -h, --help      Show this help

Examples:
  ./run-web.sh                    # Start dev server and open browser
  ./run-web.sh live               # Start dev server + Div Inspector bridge and open :8766
  ./run-web.sh live -no-open      # Start dev server + bridge without opening browser
  ./run-web.sh dev -no-open       # Start dev server without opening browser
  ./run-web.sh dev -port 9000     # Start dev server on port 9000
  ./run-web.sh build              # Build local binary
  ./run-web.sh build-win          # Build Windows .exe
  ./run-web.sh test               # Run tests
EOF
}

resolve_python() {
  if [[ -x ".venv/bin/python" ]]; then
    PYTHON_CMD=(.venv/bin/python)
  elif [[ -x ".venv/Scripts/python.exe" ]]; then
    PYTHON_CMD=(.venv/Scripts/python.exe)
  elif command -v uv >/dev/null 2>&1; then
    PYTHON_CMD=(uv run python)
  elif command -v python3 >/dev/null 2>&1; then
    PYTHON_CMD=(python3)
  elif command -v python >/dev/null 2>&1; then
    PYTHON_CMD=(python)
  else
    echo "Error: Python not found (.venv, uv, python3, or python)." >&2
    exit 1
  fi
}

open_url() {
  local url="$1"
  case "$(uname -s 2>/dev/null || echo "")" in
    MINGW*|MSYS*|CYGWIN*)
      cmd.exe /c start "" "$url" >/dev/null 2>&1 || true
      ;;
    Darwin)
      open "$url" >/dev/null 2>&1 || true
      ;;
    *)
      if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$url" >/dev/null 2>&1 || true
      elif command -v cmd.exe >/dev/null 2>&1; then
        cmd.exe /c start "" "$url" >/dev/null 2>&1 || true
      fi
      ;;
  esac
}

CMD="${1:-dev}"
case "$CMD" in
  dev|live|build|build-win|test|static|-h|--help)
    shift || true
    ;;
  -*)
    # Allow passing studio flags directly (e.g., `./run-web.sh -no-open`)
    CMD="dev"
    ;;
  *)
    echo "Unknown command: $CMD" >&2
    usage >&2
    exit 1
    ;;
esac

case "$CMD" in
  -h|--help)
    usage
    ;;
  dev)
    if command -v go >/dev/null 2>&1; then
      exec go run ./cmd/studio -web-dir web -port 8765 "$@"
    else
      resolve_python
      echo "Go not found; serving web/ via Python on http://127.0.0.1:8765 ..."
      exec "${PYTHON_CMD[@]}" -m http.server 8765 --bind 127.0.0.1 --directory web
    fi
    ;;
  live)
    DEV_PORT=8765
    BRIDGE_PORT=8766
    NO_OPEN=0
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -port)
          DEV_PORT="$2"
          shift 2
          ;;
        -bridge-port)
          BRIDGE_PORT="$2"
          shift 2
          ;;
        -no-open)
          NO_OPEN=1
          shift
          ;;
        *)
          echo "Unknown live option: $1" >&2
          exit 1
          ;;
      esac
    done

    resolve_python

    DEV_PID=""
    BRIDGE_PID=""
    cleanup() {
      if [[ -n "$BRIDGE_PID" ]]; then
        kill "$BRIDGE_PID" 2>/dev/null || true
      fi
      if [[ -n "$DEV_PID" ]]; then
        kill "$DEV_PID" 2>/dev/null || true
      fi
    }
    trap cleanup INT TERM EXIT

    if command -v go >/dev/null 2>&1; then
      echo "Starting Go dev server on http://127.0.0.1:${DEV_PORT} ..."
      go run ./cmd/studio -web-dir web -port "$DEV_PORT" -no-open &
      DEV_PID=$!
    else
      echo "Go not found; starting Python static server on http://127.0.0.1:${DEV_PORT} ..."
      "${PYTHON_CMD[@]}" -m http.server "$DEV_PORT" --bind 127.0.0.1 --directory web &
      DEV_PID=$!
    fi

    echo "Starting Div Inspector bridge on http://127.0.0.1:${BRIDGE_PORT} ..."
    "${PYTHON_CMD[@]}" openidea-div-inspector/bridge/bridge.py \
      --target "http://127.0.0.1:${DEV_PORT}" \
      --port "$BRIDGE_PORT" \
      --watch web &
    BRIDGE_PID=$!

    if [[ "$NO_OPEN" -eq 0 ]]; then
      sleep 2
      BRIDGE_URL="http://127.0.0.1:${BRIDGE_PORT}"
      echo "Opening ${BRIDGE_URL} ..."
      open_url "$BRIDGE_URL"
    fi

    wait
    ;;
  build)
    mkdir -p dist
    go build -trimpath -ldflags="-s -w" -o dist/concept-map-studio ./cmd/studio
    echo "Built dist/concept-map-studio"
    ;;
  build-win)
    mkdir -p dist
    GOOS=windows GOARCH=amd64 CGO_ENABLED=0 \
      go build -trimpath -ldflags="-s -w" -o dist/concept-map-studio.exe ./cmd/studio
    echo "Built dist/concept-map-studio.exe"
    ;;
  test)
    go test -v ./... "$@"
    ;;
  static)
    resolve_python
    "${PYTHON_CMD[@]}" web/build.py "$@"
    ;;
esac
