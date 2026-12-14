Aliases: web viewer, html prototype, fast launch, android portable, movable panes, web/build.py, run-web.sh

Map:
- run-web.sh -> one-command builder + native host browser launcher (--build-only, --serve)
- web/
  - Offline JSON-to-JS compiler -> build.py :: serialize_lesson_block, serialize_tree_graph, compile_concept_map, build_bundle
  - 3-pane studio shell -> index.html :: #top-bar, #font-popover, #studio-workspace, #mobile-tabs, #status-bar
  - Themes & responsive layout -> style.css :: [data-theme="dark"], [data-theme="paper"], .studio-workspace, .mobile-tabs, .reader-column, .lesson-callout
  - Zero-dependency viewer -> js/ :: state.js, layout.js, browser.js, widgets.js, reader.js, tree.js, loader.js, main.js

Active:
- Optimize for fastest possible launch time to read text, lowest runtime overhead, minimal code liability, and future Android portability without Electron or heavy runtimes.
- Keep the 3-pane Concept Map Studio style: movable/resizable panes, customizable fonts/sizes, Editorial Dark & Warm Paper palettes, Tier-sorted File Browser, Lesson Reader with interactive diagram/stepper/quiz widgets, and pan/zoom root-to-leaf Prerequisite Tree.
- Offline Python compiler (`web/build.py`) reuses `app/loader.py`, `app/prereq_tree.py`, and `app/lesson_blocks.py` to emit `web/data.js` (`window.CONCEPT_MAP_DATA`) so `web/index.html` opens directly over `file://` with zero server and zero launch-time graph parsing.
- Zero extra dependencies required: runs with existing Python 3 + host browser via `./run-web.sh`.
- Keep the main lesson reading view restrained in color: avoid multi-colored callout cards and AI-feeling bordered/left-stripe card boxes; reserve color accents for functional emphasis such as interactive lesson widgets.
- Clicking a concept in the left File Browser is the default root-locking mechanism (selects the lesson and locks it as the Prerequisite Tree root); the Prerequisite Tree pane also provides a "Lock as Root" button to promote the currently selected node.
- Left File Browser includes a "Collapse All" / "Expand All" toggle for tier folders.
- Prerequisite Tree toolbar provides "Copy Prompt", "Copy Files" (filenames), and "Copy Paths" (full paths) buttons exporting all reachable nodes root-to-leaf (deduplicated) for targeted lesson generation.

Tentative:
- Future LLM-safe lesson authoring format (Markdown + YAML frontmatter + validated widget blocks) and deterministic validation gate to prevent broken links or invalid animations.

Ruled Out:
- Electron / bundled Chromium desktop shell — too much overhead and launch latency [USER]; re-open only if OS-level features impossible in a browser or OS WebView are required.
- Multi-color callout cards with colored left stripes in the main lesson view — feels AI-generated and visually noisy [USER]; re-open only for genuinely interactive widgets that need semantic state color.
- "Locked Root" toggle button in the Lesson Reader toolbar — no clear unlock flow; replaced by sidebar click + Prerequisite Tree "Lock as Root" button [USER]; re-open only if a dedicated unlock/free-graph mode is designed.
- Lessons / Skeleton / External status filter chips in File Browser — not useful for current workflow [USER]; re-open only when a better filtering taxonomy is defined.
