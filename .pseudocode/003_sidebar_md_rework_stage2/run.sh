#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

resolve_jai_bin() {
    if [[ -n "${JAI_BIN:-}" && -x "$JAI_BIN" ]]; then
        printf '%s\n' "$JAI_BIN"
        return 0
    fi
    if command -v jai >/dev/null 2>&1; then
        command -v jai
        return 0
    fi
    if [[ -x "/usr/local/bin/jai" ]]; then
        printf '%s\n' "/usr/local/bin/jai"
        return 0
    fi
    if [[ -x "/home/linux/projects/jai/jai/bin/jai" ]]; then
        printf '%s\n' "/home/linux/projects/jai/jai/bin/jai"
        return 0
    fi
    echo "Error: jai compiler not found. Add jai to PATH or set JAI_BIN=/path/to/jai." >&2
    exit 1
}

needs_rebuild() {
    if [[ ! -x "build/main" ]]; then
        return 0
    fi
    while IFS= read -r -d '' src_file; do
        if [[ "$src_file" -nt "build/main" ]]; then
            return 0
        fi
    done < <(find src -type f -name '*.jai' -print0)
    return 1
}

clean_artifacts() {
    rm -rf build src/.build
}

compile_app() {
    mkdir -p build
    local jai_bin
    jai_bin="$(resolve_jai_bin)"
    "$jai_bin" src/main.jai -output_path ../build
}

print_usage() {
    cat <<'EOF'
Usage: ./run.sh [command] [args...]

Commands:
  run [folder]     Build if sources changed, then launch app (default)
  build [--force]  Compile build/main if sources changed (or always with --force)
  rebuild          Clean build artifacts and compile from scratch
  clean            Remove build/ and src/.build/
  -h, --help       Show this help message
EOF
}

case "${1:-}" in
    -h|--help)
        print_usage
        exit 0
        ;;
    clean)
        clean_artifacts
        exit 0
        ;;
    build)
        shift
        if [[ "${1:-}" == "--force" ]] || needs_rebuild; then
            compile_app
        fi
        exit 0
        ;;
    rebuild)
        clean_artifacts
        compile_app
        exit 0
        ;;
    run)
        shift
        ;;
esac

if needs_rebuild; then
    compile_app
fi

exec ./build/main "$@"
