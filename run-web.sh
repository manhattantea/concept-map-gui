#!/usr/bin/env bash
# <~>
# Thin compatibility wrapper delegating all invocations of `./run-web.sh` to the
# unified `./run.sh` entrypoint so existing muscle memory and scripts keep working.
# <~>
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# exec "$SCRIPT_DIR/run.sh" forwarding all arguments "$@" intact
