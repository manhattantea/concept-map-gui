#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

usage() {
  cat <<'EOF'
Usage: ./run-web.sh [command] [args...]

Commands:
  dev (default)   Start Go dev server with live local web/ assets (http://127.0.0.1:8765)
  build           Build native binary to dist/concept-map-studio
  build-win       Cross-compile Windows binary to dist/concept-map-studio.exe
  test            Run Go test suite
  static          Rebuild standalone web/data.js via web/build.py
  -h, --help      Show this help

Examples:
  ./run-web.sh                    # Start dev server and open browser
  ./run-web.sh dev -no-open       # Start dev server without opening browser
  ./run-web.sh dev -port 9000     # Start dev server on port 9000
  ./run-web.sh build              # Build local binary
  ./run-web.sh build-win          # Build Windows .exe
  ./run-web.sh test               # Run tests
EOF
}

CMD="${1:-dev}"
case "$CMD" in
  dev|build|build-win|test|static|-h|--help)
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
    exec go run ./cmd/studio -web-dir web -port 8765 "$@"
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
    if [[ -x ".venv/bin/python" ]]; then
      PYTHON_CMD=(.venv/bin/python)
    elif command -v uv >/dev/null 2>&1; then
      PYTHON_CMD=(uv run python)
    else
      PYTHON_CMD=(python3)
    fi
    "${PYTHON_CMD[@]}" web/build.py "$@"
    ;;
esac
