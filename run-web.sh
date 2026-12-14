#!/usr/bin/env bash
# <~>
# One-command launcher for the lightweight HTML/CSS/SVG Concept Map Studio prototype.
# Mirrors run.sh: rebuilds web/data.js in <100ms using existing Python (zero new
# dependencies) and opens web/index.html directly in the native host browser, with
# optional --build-only and --serve (LAN/Android access) flags.
# <~>
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# parse optional mode flag: default "open", "--build-only" skips browser launch, "--serve" starts a local HTTP server on 0.0.0.0:8765 for Android/LAN testing
# select Python executable without requiring extra installs: prefer .venv/bin/python, then uv run python, then python3
# run "<python> web/build.py" to regenerate web/data.js from workspace concept maps

# if mode is "build-only"
    # exit 0 cleanly

# if mode is "serve"
    # print local and LAN URLs (http://localhost:8765/ and http://<lan-ip>:8765/) for desktop and Android browser access
    # exec "<python> -m http.server 8765 --directory web --bind 0.0.0.0"

# open web/index.html natively in host browser with zero background server:
# if WSL2 (wslpath and explorer.exe or wslview available)
    # convert web/index.html to a Windows path via wslpath -w and launch via explorer.exe (or wslview)
# elif xdg-open is available (Linux desktop)
    # launch web/index.html via xdg-open in background
# elif open is available (macOS)
    # launch web/index.html via open
# else
    # print the file:// path to web/index.html so the user can open it in any browser
