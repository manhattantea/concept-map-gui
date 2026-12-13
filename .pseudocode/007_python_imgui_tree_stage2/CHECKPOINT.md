pseudocode(stage2): python imgui-bundle dockable reader & locked-root prerequisite tree

Files:
- [NEW] pyproject.toml
- [NEW] app/__init__.py
- [NEW] app/models.py
- [NEW] app/loader.py
- [NEW] app/prereq_tree.py
- [NEW] app/sidebar.py
- [NEW] app/lesson_reader.py
- [NEW] app/tree_view.py
- [NEW] app/main.py

Verify: uv sync && uv run python -m py_compile app/*.py && uv run python -c "from pathlib import Path; from app.loader import load_concept_folder; from app.prereq_tree import build_prereq_tree; from app.models import TreeStyle, TreeDirection; cards, _, err = load_concept_folder(Path('data-indexing-concept-map')); assert not err and 'b-tree-index' in cards; g = build_prereq_tree('b-tree-index', cards, TreeStyle.LAYERED_TREE, TreeDirection.ROOT_TOP_BASICS_BOTTOM, True, True); assert g and g.nodes['byte'].layer == g.max_layer; print('OK:', len(cards), 'cards,', len(g.nodes), 'tree nodes,', g.max_layer + 1, 'layers')" — passed (OK: 81 cards, 19 tree nodes, 6 layers)
