pseudocode(stage1): auto wsl2 d3d12 gpu acceleration, frame caches, and manual reload

Goal: Fix the ~6–10 FPS bottleneck by auto-enabling Mesa D3D12 hardware OpenGL under WSL2 before imgui_bundle loads libGL, replacing 1s UI-thread rglob polling with manual reload (Reload button + F5 / Ctrl+R), and caching per-frame sidebar lists, preprocessed Markdown, and tree highlight paths in pure Python.

Invariants:
- `_configure_wsl_gpu_backend()` MUST run in `app/main.py` before `from imgui_bundle import ...` so Mesa picks `GALLIUM_DRIVER=d3d12` when `/dev/dxg` exists (skipping override if user explicitly set `GALLIUM_DRIVER`).
- No background polling or mtime scanning runs per frame; `load_concept_folder(root_dir)` returns `(cards, error_msg)` via `os.walk` with in-place hidden-directory pruning.
- `AppState.cards_version` increments on every folder open or manual reload (clearing `cached_sidebar_key` and `cached_md_key`); `AppState.tree_version` increments on every `cached_tree` rebuild (clearing `cached_highlight_key`).
- External stub nodes in `tree_view.py` draw a single rounded amber `add_rect` border + `" · ext"` subtitle instead of multi-segment `_draw_dashed_rect` line loops.
- Reload hotkeys: `imgui.is_key_pressed(imgui.Key.f5)` anytime, or `io.key_ctrl and imgui.is_key_pressed(imgui.Key.r) and not io.want_text_input`.

Files:
- [MODIFIED] app/models.py — replace mtime polling fields with revision counters and sidebar/markdown/highlight cache fields on AppState
- [MODIFIED] app/loader.py — replace rglob/mtime polling with manual os.walk load_concept_folder returning (cards, error_msg)
- [MODIFIED] app/sidebar.py — add _refresh_sidebar_cache and Reload button tooltip ("F5 / Ctrl+R")
- [MODIFIED] app/lesson_reader.py — cache preprocess_lesson_markdown output per (cards_version, card.id)
- [MODIFIED] app/tree_view.py — replace _draw_dashed_rect with single rounded border + " · ext", add _get_cached_highlight_paths, hoist palette u32 colors
- [MODIFIED] app/main.py — add pre-import _configure_wsl_gpu_backend(), remove polling, add F5/Ctrl+R reload hotkeys, bump revision counters on reload/rebuild

Refs:
- .design-index/concept-map-gui.md:1-34 — updated active performance/manual-reload decisions and ruled-out Cython/polling notes

Verify: uv run python -m py_compile app/*.py && uv run python -c "from pathlib import Path; from app.loader import load_concept_folder; from app.prereq_tree import build_prereq_tree; from app.models import TreeStyle, TreeDirection; cards, err = load_concept_folder(Path('data-indexing-concept-map')); assert not err and 'b-tree-index' in cards; g = build_prereq_tree('b-tree-index', cards, TreeStyle.LAYERED_TREE, TreeDirection.ROOT_TOP_BASICS_BOTTOM, True, True); assert g and g.nodes['byte'].layer == g.max_layer; print('OK:', len(cards), 'cards,', len(g.nodes), 'tree nodes')"
