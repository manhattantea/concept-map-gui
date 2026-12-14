Aliases: web viewer, html prototype, fast launch, android portable, movable panes, web/build.py, run-web.sh

Map:
- run-web.sh -> one-command builder + native host browser launcher (--build-only, --serve)
- web/
  - Offline JSON-to-JS compiler -> build.py :: serialize_lesson_block, serialize_tree_graph, compile_concept_map, build_bundle
  - 3-pane studio shell -> index.html :: #top-bar, #font-popover, #studio-workspace, #mobile-tabs, #status-bar
  - Themes & responsive layout -> style.css :: [data-theme="dark"], [data-theme="paper"], .studio-workspace, .mobile-tabs
  - Zero-dependency viewer -> js/ :: state.js, layout.js, browser.js, widgets.js, reader.js, tree.js, loader.js, main.js

Active:
- Optimize for fastest possible launch time to read text, lowest runtime overhead, minimal code liability, and future Android portability without Electron or heavy runtimes.
- Keep the 3-pane Concept Map Studio style: movable/resizable panes, customizable fonts/sizes, Editorial Dark & Warm Paper palettes, Tier-sorted File Browser, Lesson Reader with interactive diagram/stepper/quiz widgets, and pan/zoom root-to-leaf Prerequisite Tree.
- Offline Python compiler (`web/build.py`) reuses `app/loader.py`, `app/prereq_tree.py`, and `app/lesson_blocks.py` to emit `web/data.js` (`window.CONCEPT_MAP_DATA`) so `web/index.html` opens directly over `file://` with zero server and zero launch-time graph parsing.
- Zero extra dependencies required: runs with existing Python 3 + host browser via `./run-web.sh`.

Tentative:
- Future LLM-safe lesson authoring format (Markdown + YAML frontmatter + validated widget blocks) and deterministic validation gate to prevent broken links or invalid animations.

Ruled Out:
- Electron / bundled Chromium desktop shell — too much overhead and launch latency [USER]; re-open only if OS-level features impossible in a browser or OS WebView are required.
