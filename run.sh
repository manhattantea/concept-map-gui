#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

usage() {
	cat <<'EOF'
Usage: ./run.sh [command] [args...]

Commands:
  dev (default)   Start Go dev server with live local web/ assets (http://127.0.0.1:8765)
  live            Start Go dev server + Div Inspector bridge (http://127.0.0.1:8766)
  build           Build native binary to dist/concept-map-studio[.exe]
  build-win       Cross-compile Windows binary to dist/concept-map-studio.exe
  build-all       Build all release artifacts (Windows, macOS arm64/amd64, Linux amd64, sample zip)
  test            Run Go test suite
  release <tag>   Validate tests & git status, then create local annotated SemVer tag (e.g. v0.1.0)
  static          Rebuild standalone web/data.js via web/build.py
  -h, --help      Show this help

Examples:
  ./run.sh                    # Start dev server and open browser
  ./run.sh live               # Start dev server + Div Inspector bridge and open :8766
  ./run.sh build-all          # Build full release matrix into dist/
  ./run.sh release v0.1.0     # Run tests and create local release tag v0.1.0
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

package_macos_zip() {
	local arch="$1"
	local bin_name="concept-map-studio"
	local stage_root="dist/.stage-macos-${arch}"
	local stage_dir="${stage_root}/${bin_name}"
	local out_zip="dist/concept-map-studio-macos-${arch}.zip"

	rm -rf "$stage_root" "$out_zip"
	mkdir -p "$stage_dir"

	GOOS=darwin GOARCH="$arch" CGO_ENABLED=0 \
		go build -trimpath -ldflags="-s -w" -o "${stage_dir}/${bin_name}" ./cmd/studio

	cat > "${stage_dir}/Launch Concept Map Studio.command" <<'EOF'
#!/usr/bin/env bash
cd "$(dirname "$0")"
exec ./concept-map-studio
EOF

	chmod +x "${stage_dir}/${bin_name}" "${stage_dir}/Launch Concept Map Studio.command"

	if command -v zip >/dev/null 2>&1; then
		(cd "$stage_root" && zip -rq "../$(basename "$out_zip")" "$bin_name")
	else
		resolve_python
		"${PYTHON_CMD[@]}" - "$stage_root" "$out_zip" <<'PY'
import os
import sys
import zipfile

stage_root, out_zip = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for root, _, files in os.walk(stage_root):
        for fname in sorted(files):
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, stage_root).replace("\\", "/")
            info = zipfile.ZipInfo(rel_path)
            info.compress_type = zipfile.ZIP_DEFLATED
            # Preserve execute permissions for macOS Finder extraction
            info.external_attr = 0o755 << 16
            with open(full_path, "rb") as f:
                zf.writestr(info, f.read())
PY
	fi

	rm -rf "$stage_root"
}

package_linux_tarball() {
	local arch="$1"
	local stage_root="dist/.stage-linux-${arch}"
	local out_tar="dist/concept-map-studio-linux-${arch}.tar.gz"

	rm -rf "$stage_root" "$out_tar"
	mkdir -p "$stage_root"

	GOOS=linux GOARCH="$arch" CGO_ENABLED=0 \
		go build -trimpath -ldflags="-s -w" -o "${stage_root}/concept-map-studio" ./cmd/studio
	chmod +x "${stage_root}/concept-map-studio"

	tar -czf "$out_tar" -C "$stage_root" concept-map-studio
	rm -rf "$stage_root"
}

package_sample_zip() {
	local out_zip="dist/concept-map-sample.zip"
	rm -f "$out_zip"

	if command -v zip >/dev/null 2>&1; then
		zip -rq "$out_zip" data-indexing-concept-map \
			-x "*/.*" "*/__pycache__/*" "*.pyc"
	else
		resolve_python
		"${PYTHON_CMD[@]}" - "$out_zip" <<'PY'
import os
import sys
import zipfile

out_zip = sys.argv[1]
src_root = "data-indexing-concept-map"
with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(src_root):
        dirs[:] = [d for d in sorted(dirs) if not d.startswith(".") and d != "__pycache__"]
        for fname in sorted(files):
            if fname.startswith(".") or fname.endswith(".pyc"):
                continue
            full_path = os.path.join(root, fname)
            rel_path = full_path.replace("\\", "/")
            zf.write(full_path, rel_path)
PY
	fi
}

cmd_dev() {
	if command -v go >/dev/null 2>&1; then
		exec go run ./cmd/studio -web-dir web -port 8765 "$@"
	else
		resolve_python
		echo "Warning: Go is not installed; falling back to Python static server (native file picker and zip upload require Go)." >&2
		local no_open=0
		for arg in "$@"; do
			if [[ "$arg" == "-no-open" || "$arg" == "--no-open" ]]; then
				no_open=1
			fi
		done
		if [[ "$no_open" -eq 0 ]]; then
			(sleep 1 && open_url "http://127.0.0.1:8765") &
		fi
		exec "${PYTHON_CMD[@]}" -m http.server 8765 --bind 127.0.0.1 --directory web
	fi
}

cmd_live() {
	local dev_port=8765
	local bridge_port=8766
	local no_open=0

	while [[ $# -gt 0 ]]; do
		case "$1" in
			-port)
				dev_port="$2"
				shift 2
				;;
			-bridge-port)
				bridge_port="$2"
				shift 2
				;;
			-no-open)
				no_open=1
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
		echo "Starting Go dev server on http://127.0.0.1:${dev_port} ..."
		go run ./cmd/studio -web-dir web -port "$dev_port" -no-open &
		DEV_PID=$!
	else
		echo "Go not found; starting Python static server on http://127.0.0.1:${dev_port} ..."
		"${PYTHON_CMD[@]}" -m http.server "$dev_port" --bind 127.0.0.1 --directory web &
		DEV_PID=$!
	fi

	echo "Starting Div Inspector bridge on http://127.0.0.1:${bridge_port} ..."
	"${PYTHON_CMD[@]}" openidea-div-inspector/bridge/bridge.py \
		--target "http://127.0.0.1:${dev_port}" \
		--port "$bridge_port" \
		--watch web &
	BRIDGE_PID=$!

	if [[ "$no_open" -eq 0 ]]; then
		sleep 2
		local bridge_url="http://127.0.0.1:${bridge_port}"
		echo "Opening ${bridge_url} ..."
		open_url "$bridge_url"
	fi

	wait
}

cmd_build() {
	mkdir -p dist
	local suffix=""
	case "$(uname -s 2>/dev/null || echo "")" in
		MINGW*|MSYS*|CYGWIN*)
			suffix=".exe"
			;;
	esac
	local out_path="dist/concept-map-studio${suffix}"
	go build -trimpath -ldflags="-s -w" -o "$out_path" ./cmd/studio
	echo "Built $out_path"
}

cmd_build_win() {
	mkdir -p dist
	GOOS=windows GOARCH=amd64 CGO_ENABLED=0 \
		go build -trimpath -ldflags="-s -w" -o dist/concept-map-studio.exe ./cmd/studio
	echo "Built dist/concept-map-studio.exe"
}

cmd_build_all() {
	if ! command -v go >/dev/null 2>&1; then
		echo "Error: Go is required for build-all." >&2
		exit 1
	fi
	mkdir -p dist

	echo "Building Windows amd64 executable..."
	GOOS=windows GOARCH=amd64 CGO_ENABLED=0 \
		go build -trimpath -ldflags="-s -w" -o dist/concept-map-studio.exe ./cmd/studio

	echo "Building macOS arm64 package..."
	package_macos_zip arm64

	echo "Building macOS amd64 package..."
	package_macos_zip amd64

	echo "Building Linux amd64 tarball..."
	package_linux_tarball amd64

	echo "Packaging sample concept map..."
	package_sample_zip

	echo "Release artifacts in dist/:"
	ls -lh dist/concept-map-studio.exe \
		dist/concept-map-studio-macos-arm64.zip \
		dist/concept-map-studio-macos-amd64.zip \
		dist/concept-map-studio-linux-amd64.tar.gz \
		dist/concept-map-sample.zip
}

cmd_test() {
	go test -v ./... "$@"
}

cmd_release() {
	local tag="${1:-}"
	if [[ -z "$tag" || ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
		echo "Usage: ./run.sh release <vX.Y.Z> (example: ./run.sh release v0.1.0)" >&2
		exit 1
	fi

	if ! git diff --quiet || ! git diff --cached --quiet; then
		echo "Error: working tree has uncommitted tracked changes. Commit or stash them before releasing." >&2
		exit 1
	fi

	if git rev-parse -q --verify "refs/tags/${tag}" >/dev/null 2>&1; then
		echo "Error: git tag '${tag}' already exists locally." >&2
		exit 1
	fi

	go test ./...
	git tag -a "$tag" -m "Release $tag"
	echo "Created local annotated tag ${tag}."
	echo "Run this command to publish the release:"
	echo "  git push origin ${tag}"
}

cmd_static() {
	resolve_python
	"${PYTHON_CMD[@]}" web/build.py "$@"
}

CMD="${1:-dev}"
case "$CMD" in
	dev|live|build|build-win|build-all|test|release|static|-h|--help)
		shift || true
		;;
	-*)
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
		cmd_dev "$@"
		;;
	live)
		cmd_live "$@"
		;;
	build)
		cmd_build "$@"
		;;
	build-win)
		cmd_build_win "$@"
		;;
	build-all)
		cmd_build_all "$@"
		;;
	test)
		cmd_test "$@"
		;;
	release)
		cmd_release "$@"
		;;
	static)
		cmd_static "$@"
		;;
esac
