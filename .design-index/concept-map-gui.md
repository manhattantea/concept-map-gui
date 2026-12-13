Aliases: concept map visualizer, python imgui, imgui-bundle, dockable windows, locked-root prerequisite tree, outermost basics layering, json concept cards, sidebar file browser, tier sorting, longest-path tier, lesson reader, font settings, gear button, performance, d3d12, manual reload

Map:
- pyproject.toml -> uv project manifest (imgui-bundle, concept-map-gui entrypoint)
- app/
  - Data model & UI state -> models.py :: CardStatus, TreeStyle, TreeDirection, SidebarSortMode, ConceptCard, TreeNodeLayout, PrereqTreeGraph, AppState
  - JSON loader & tier computation -> loader.py :: discover_concept_maps, parse_concept_json, synthesize_external_stubs, rebuild_used_by_links, compute_concept_tiers, load_concept_folder
  - Prerequisite tree & layering -> prereq_tree.py :: collect_reachable_dag, apply_transitive_reduction, assign_layers, order_nodes_within_layers, compute_tree_coordinates, build_prereq_tree
  - Dockable File Browser -> sidebar.py :: card_matches_filters, _sort_key_for_mode, _refresh_sidebar_cache, render_file_browser
  - Dockable Lesson Reader -> lesson_reader.py :: preprocess_lesson_markdown, render_concept_chip_row, render_lesson_reader
  - Dockable Prerequisite Tree -> tree_view.py :: _get_cached_highlight_paths, render_visual_tree_canvas, render_outline_tree, render_prereq_tree_window
  - Font registry & settings UI -> fonts.py :: FontFamilySpec, FontRegistry, discover_font_families, reset_font_prefs, render_font_settings_window
  - Docking host & WSL2 GPU setup -> main.py :: _configure_wsl_gpu_backend, ensure_tree_up_to_date, navigate_to_card, build_docking_params, load_user_prefs, save_user_prefs, main

Active:
- Written in Python using Dear ImGui (`imgui-bundle` via `uv`) with 3 freely reorganizable, dockable windows (`File Browser`, `Prerequisite Tree`, `Lesson Reader`) whose layout and app prefs persist across restarts in `concept_map_layout.ini` (`DockingLayoutCondition.first_use_ever`).
- One locked-in root concept spawns its prerequisite tree underneath it (`Layered Tree` top-down/bottom-up, `Radial Rings`, `Outline Tree`), keeping outermost basics aligned via Hasse transitive reduction + sink-aligned layering (`Pin Basics Outermost`).
- Primary and sole concept file format is 15-key `/concept-map` JSON (`.json`), loaded via Python stdlib `json` with synthesized clickable external stubs and manual reload (`Reload` button + `F5` / `Ctrl+R`, zero background polling).
- Under WSL2 (`/dev/dxg` present), `main.py` auto-sets `GALLIUM_DRIVER=d3d12` before importing `imgui_bundle` so Mesa uses hardware OpenGL (100+ FPS) instead of `llvmpipe` (~6 FPS), paired with pure-Python per-state frame caches for sidebar lists, preprocessed Markdown, and active tree highlight paths.
- Lesson Reader renders `lesson` via native `imgui_md` Markdown, rewriting `[[concept-id]]` wikilinks to clickable `concept://` links, alongside Back/Forward/Up trail navigation and `"Used By"` reverse chips.
- File Browser sorts and groups concepts by longest-path `tier` (hop count from card to leaf prerequisite, computed once on load/reload via reverse-graph Kahn DP) with `Tier (High -> Low)`, `Tier (Low -> High)`, and `Name (A-Z)` modes plus `T{tier}` row badges.

Tentative:
- Legacy Jai files (`src/*.jai`, `run.sh`, `build/`) remain untouched on disk until the Python app is verified.
- Potential `/concept-map` skill updates (minimal direct prerequisites, optional deterministic `scripts/compute_tiers.py` post-pass emitting derived `tiers.json`, soft cap on direct prerequisites) pending user confirmation.
- Stage 1 pseudocode drafted for menu-bar gear button opening a floating Font Settings window with per-area font sizes (`UI / Chrome`, `File Browser`, `Lesson Body`, `Tree Canvas`, `Code Scale`) and selectable `UI Font` / `Lesson Font` families persisted in `concept_map_layout.ini`.

Ruled Out:
- Cython rewrite for ~6–10 FPS lag — live profiling proved 93% of frame time (148–160ms) was `llvmpipe` software OpenGL vs 9.9ms on `d3d12` GPU while all Python totaled 3.2ms [USER, OBSERVED]; re-open only if graphs grow to thousands of nodes and Python layout exceeds 8ms/frame.
- 1-second UI-thread `Path.rglob` live-reload polling — caused 19–27.5ms periodic hitches; replaced by manual `Reload` / `F5` / `Ctrl+R` [USER, OBSERVED]; re-open only if a background file watcher is explicitly requested.
- Jai + Dear ImGui implementation (`src/*.jai`, `run.sh`) — too much effort compared to Python `imgui-bundle` [USER]; re-open only if a zero-runtime-dependency native binary is required.
- Free-floating whole-map node graph canvas — replaced by locked-root prerequisite tree [USER]; re-open only if global multi-root graph overview is requested.
- Markdown (`.md`) frontmatter / `.yaml` fallback as concept formats — reworked to `/concept-map` `.json` [USER]; re-open only if multi-format ingestion is explicitly requested again.
- Blocking selection of unmaterialized external stubs (`is_external`) — prevents drilling to base concepts on Mode A maps [USER]; re-open only if stubs become non-interactive.
