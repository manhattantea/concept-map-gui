Aliases: web viewer, html prototype, fast launch, android portable, movable panes, web/build.py, run-web.sh, focus mode, section jump bar, hex-grid, ch reading width, latex renderer

Map:
- run-web.sh -> one-command builder + native host browser launcher (--build-only, --serve)
- web/
  - Offline JSON-to-JS compiler -> build.py :: serialize_lesson_block, serialize_tree_graph, compile_concept_map, build_bundle
  - 3-pane studio shell -> index.html :: #top-bar, #focus-mode-btn, #font-popover, #reader-section-bar, #studio-workspace, #mobile-tabs, #status-bar
  - Themes & responsive layout -> style.css :: [data-theme="dark"], [data-theme="paper"], body.focus-mode, .reader-section-bar, .reader-column, .stepper-timeline, .hex-grid-block
  - Zero-dependency viewer -> js/ :: state.js (LESSON_FONTS, applyThemeAndTypography), layout.js (toggleFocusMode), reader.js (renderLatexHtml, scrollReaderToAnchor, LESSON_TAG_LABELS), widgets.js (createStepperWidget, hex-grid), browser.js, tree.js, loader.js, main.js

Active:
- Optimize for fastest possible launch time to read text, lowest runtime overhead, minimal code liability, and future Android portability without Electron or heavy runtimes.
- Keep zero external CDN dependencies and preserve existing keyboard (`Escape`, `Alt+ArrowLeft/Right`, `/`) and 3-pane drag/resize behavior.
- Reading ergonomics: `ch`-based `--lesson-max-width` (`62ch`, range `50ch..78ch`, auto-migrating legacy px prefs), theme-default `--lesson-font` (high-x-height Inter/system sans on Dark, editorial serif on Paper, overridable in Font Settings), `1.58` adjustable line-height (`1.4..1.85`), `1.25em` paragraph spacing, `2.3em` `h2` top margin, softened inline `code` pills, and 1-click Focus Mode restoring prior pane layout on exit.
- In-card navigation: compact sticky `#reader-section-bar` pill strip for cards with `>= 2` `##` headings with scroll-synced active state, plus smooth `#references` / internal anchor scrolling inside `#reader-scroll`.
- Interactive widgets: keep main lesson prose restrained in color while using semantic state colors inside `.widget-card` for stepper milestone timelines, `kind` (`normal|attempt|failure|patch`), `.stepper-ptr.tone-found`, left-bordered `.stepper-note`, and `"hex-grid"` mode with clickable 8-bit binary breakdown.
- Offline Python compiler (`web/build.py`) reuses `app/loader.py`, `app/prereq_tree.py`, and `app/lesson_blocks.py` to emit `web/data.js`; clicking a concept in File Browser locks it as Prerequisite Tree root; File Browser has Collapse/Expand All; Prerequisite Tree exports Copy Prompt/Files/Paths.

Tentative:
- Future LLM-safe lesson authoring format (Markdown + YAML frontmatter + validated widget blocks) and deterministic validation gate to prevent broken links or invalid animations.

Ruled Out:
- Electron / bundled Chromium desktop shell — too much overhead and launch latency [USER]; re-open only if OS-level features impossible in a browser or OS WebView are required.
- Multi-color callout cards with colored left stripes in the main lesson view — feels AI-generated and visually noisy [USER]; re-open only for genuinely interactive widgets that need semantic state color.
- "Locked Root" toggle button in the Lesson Reader toolbar — no clear unlock flow; replaced by sidebar click + Prerequisite Tree "Lock as Root" button [USER]; re-open only if a dedicated unlock/free-graph mode is designed.
- Lessons / Skeleton / External status filter chips in File Browser — not useful for current workflow [USER]; re-open only when a better filtering taxonomy is defined.
