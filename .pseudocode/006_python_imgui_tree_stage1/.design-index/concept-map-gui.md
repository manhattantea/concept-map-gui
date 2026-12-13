Aliases: concept map visualizer, python imgui, imgui-bundle, dockable windows, locked-root prerequisite tree, outermost basics layering, json concept cards, sidebar file browser, lesson reader

Map:
- pyproject.toml -> uv project manifest (imgui-bundle, concept-map-gui entrypoint)
- app/
  - Data model & UI state -> models.py :: CardStatus, TreeStyle, TreeDirection, ConceptCard, TreeNodeLayout, PrereqTreeGraph, AppState
  - JSON loader & live reload -> loader.py :: discover_concept_maps, parse_concept_json, synthesize_external_stubs, rebuild_used_by_links, load_concept_folder, poll_and_reload_if_changed
  - Prerequisite tree & layering -> prereq_tree.py :: collect_reachable_dag, apply_transitive_reduction, assign_layers, order_nodes_within_layers, compute_tree_coordinates, build_prereq_tree
  - Dockable File Browser -> sidebar.py :: card_matches_filters, render_file_browser
  - Dockable Lesson Reader -> lesson_reader.py :: preprocess_lesson_markdown, render_concept_chip_row, render_lesson_reader
  - Dockable Prerequisite Tree -> tree_view.py :: render_visual_tree_canvas, render_outline_tree, render_prereq_tree_window
  - Docking host & layout memory -> main.py :: ensure_tree_up_to_date, navigate_to_card, build_docking_params, load_user_prefs, save_user_prefs, main

Active:
- Written in Python using Dear ImGui (`imgui-bundle` via `uv`) with 3 freely reorganizable, dockable windows (`File Browser`, `Prerequisite Tree`, `Lesson Reader`) whose layout and app prefs persist across restarts in `concept_map_layout.ini` (`DockingLayoutCondition.first_use_ever`).
- One locked-in root concept spawns its prerequisite tree underneath it (multiple styles: `Layered Tree` top-down or bottom-up, `Radial Rings`, `Outline Tree`), while clicking prerequisites opens their lesson without losing the locked root.
- Outermost basic/foundational concepts stay cleanly aligned at the bottom/outermost tier via Hasse transitive reduction (removing redundant shortcut edges) + bottom-up sink-aligned layering (`Pin Basics Outermost`).
- Primary and sole concept file format is 15-key `/concept-map` JSON (`.json`), loaded via Python stdlib `json` with mtime live-reload and synthesized clickable external stubs.
- Lesson Reader renders `lesson` via native `imgui_md` Markdown, rewriting `[[concept-id]]` wikilinks to clickable `concept://` links, alongside Back/Forward/Up trail navigation and `"Used By"` reverse chips.

Tentative:
- Legacy Jai files (`src/*.jai`, `run.sh`, `build/`) remain untouched on disk until the Python app is verified.
- Potential `/concept-map` skill updates (minimal direct prerequisites without transitive shortcuts, optional `layer`/`abstraction_level` hint, and soft cap on direct prerequisites per card) pending user confirmation.

Ruled Out:
- Jai + Dear ImGui implementation (`src/*.jai`, custom JSON/Markdown parsers, `run.sh`) — too much effort compared to Python `imgui-bundle` [USER]; re-open only if a zero-runtime-dependency native binary is required.
- Free-floating whole-map node graph canvas — replaced by single locked-in root spawning a layered/multi-style prerequisite tree [USER]; re-open only if global multi-root graph overview is requested.
- Markdown (`.md`) frontmatter and `.yaml`/`.yml` fallback as concept formats — reworked to `/concept-map` `.json` schema [USER]; re-open only if multi-format ingestion is explicitly requested again.
- Blocking selection of unmaterialized external prerequisite stubs (`is_external`) — prevents drilling down to leaf base concepts on Mode A maps [USER]; re-open only if stubs become non-interactive.
