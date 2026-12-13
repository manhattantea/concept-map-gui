pseudocode(stage1): python imgui-bundle dockable reader & locked-root prerequisite tree

Goal: Replace the Jai implementation with a Python + imgui-bundle desktop app featuring 3 freely dockable/reorganizable windows with persistent .ini layout memory (`File Browser`, `Prerequisite Tree`, `Lesson Reader`), a single locked-in root concept spawning multi-style prerequisite trees (Layered Top-Down/Bottom-Up, Radial Rings, Outline Tree) with outermost basics pinned cleanly, and native Markdown lesson rendering with clickable `[[concept-id]]` links. Legacy Jai files stay untouched.

Invariants:
- Window layout memory uses `hello_imgui.DockingLayoutCondition.first_use_ever` + `ini_folder_type = hello_imgui.IniFolderType.current_folder` + `ini_filename = "concept_map_layout.ini"`, with `enable_viewports = False` for Linux/WSL stability and a `"Reset Window Layout"` menu action.
- App preferences (`last_folder`, `locked_root`, `tree_style`, `tree_direction`, `use_transitive_reduction`, `pin_basics_to_outer`) persist via `hello_imgui.save_user_pref` / `load_user_pref`.
- Only 15-key `/concept-map` `.json` files are loaded; missing prerequisite IDs synthesize clickable `CardStatus.EXTERNAL_STUB` cards (`foundational=True`, `is_external=True`).
- Clicking a card in `File Browser` locks it as `locked_root_id` and opens it in `Lesson Reader`; single-clicking a prerequisite in `Prerequisite Tree` or `Lesson Reader` changes `active_card_id` without losing `locked_root_id` (double-click or `"Lock as Tree Root"` re-roots).
- `prereq_tree.py` uses cycle-safe DFS + optional Hasse transitive reduction (default ON) + bottom-up sink-aligned layering (`Pin Basics Outermost`, default ON) + 2-pass barycenter crossing reduction so outermost basic concepts stay on `max_layer`.
- `imgui_md` (check `rich_md` alias / `MarkdownOptions.callbacks.on_open_link` vs `on_open_url` dynamically against installed `imgui-bundle` wheel) intercepts `concept://<id>` links rewritten from `[[concept-id]]` outside fenced code blocks.

Files:
- [NEW] pyproject.toml — uv package manifest declaring imgui-bundle>=1.5.0 and concept-map-gui script
- [NEW] app/__init__.py — package init
- [NEW] app/models.py — CardStatus, TreeStyle, TreeDirection, ConceptCard, TreeNodeLayout, PrereqTreeGraph, AppState
- [NEW] app/loader.py — recursive /concept-map JSON loader, external stub synthesizer, Used By indexer, mtime live-reload
- [NEW] app/prereq_tree.py — cycle-safe DAG extraction, Hasse transitive reduction, sink-aligned basic layering, barycenter sort, Layered & Radial coordinates
- [NEW] app/sidebar.py — dockable File Browser window with map switcher, filters, and folder/flat views
- [NEW] app/lesson_reader.py — dockable Lesson Reader with Back/Forward/Up trail, imgui_md Markdown + [[wikilink]] rewriting, and relationship chips
- [NEW] app/tree_view.py — dockable Prerequisite Tree window supporting Layered Tree (Top-Down/Bottom-Up), Radial Rings, and Outline Tree
- [NEW] app/main.py — imgui-bundle docking host, persistent .ini memory, Markdown link callback, menu/status bars, and app wiring

Refs:
- data-indexing-concept-map/concepts/b-tree-index.json:1-49 — canonical 15-key /concept-map JSON card shape
- .design-index/concept-map-gui.md:1-36 — active design decisions and ruled-out approaches

Verify: uv sync && uv run python -m py_compile app/*.py && uv run python -c "from pathlib import Path; from app.loader import load_concept_folder; from app.prereq_tree import build_prereq_tree; from app.models import TreeStyle, TreeDirection; cards, _, err = load_concept_folder(Path('data-indexing-concept-map')); assert not err and 'b-tree-index' in cards; g = build_prereq_tree('b-tree-index', cards, TreeStyle.LAYERED_TREE, TreeDirection.ROOT_TOP_BASICS_BOTTOM, True, True); assert g and g.nodes['byte'].layer == g.max_layer; print('OK:', len(cards), 'cards,', len(g.nodes), 'tree nodes,', g.max_layer + 1, 'layers')"
