#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

mkdir -p build
JAI_BIN="${JAI_BIN:-$(command -v jai || echo /usr/local/bin/jai)}"
"$JAI_BIN" src/main.jai -output_path ../build
exec ./build/main "$@"
