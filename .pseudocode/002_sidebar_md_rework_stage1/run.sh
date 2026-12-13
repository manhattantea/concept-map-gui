#!/usr/bin/env bash
# <~>
# Reworks the build-and-run wrapper so launching the app only recompiles when Jai
# sources changed, while offering explicit build, rebuild, and clean subcommands.
# Invoked from the workspace root and launches build/main with forwarded folder args.
# <~>
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# resolve_jai_bin()
	# check JAI_BIN env var first if set and executable
	# otherwise probe PATH via command -v jai, then /usr/local/bin/jai, then /home/linux/projects/jai/jai/bin/jai
	# if no executable jai compiler is found
		# print concise error message to stderr mentioning JAI_BIN override and exit 1

# needs_rebuild()
	# return true when build/main does not exist
	# scan all *.jai files under src/ and return true if any file is newer than build/main
	# otherwise return false

# clean_artifacts()
	# remove build/ and src/.build/ directories if present

# compile_app()
	# ensure build/ directory exists
	# resolve jai compiler path via resolve_jai_bin
	# run compiler on src/main.jai with -output_path ../build

# parse first CLI argument to pick mode
	# if first arg is -h or --help
		# print usage showing run (default), build, rebuild, clean, and optional folder path argument
		# exit 0
	# if first arg is clean
		# call clean_artifacts and exit 0
	# if first arg is build
		# shift argument; if --force is passed or needs_rebuild is true, call compile_app
		# exit 0
	# if first arg is rebuild
		# call clean_artifacts then compile_app and exit 0
	# if first arg is run
		# shift argument so remaining args forward to build/main

# default run path
	# if needs_rebuild is true
		# call compile_app
	# exec ./build/main forwarding all remaining arguments
