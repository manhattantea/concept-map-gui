pseudocode(stage1): file browser longest-path tier sorting and grouping

Goal: Compute each concept card's global longest-path hop count (`tier`) to a leaf prerequisite once at folder load/reload time and add longest-path tier sorting (`Tier (High -> Low)`, `Tier (Low -> High)`, `Name (A-Z)`), collapsible `Tier N` groups, `T{tier}` row badges, tooltip tier metadata, and user-pref persistence in File Browser.

Invariants:
- `ConceptCard.tier` is computed once in `load_concept_folder()` via reverse-graph Kahn longest-path DP over all loaded cards and synthesized external stubs (`tier == 0` for leaves/stubs; `tier(u) = 1 + max(tier(p) for p in prereqs(u))`), breaking any accidental prerequisite cycles deterministically by `(out_degree, -tiers, card_id)` with zero recursion and zero per-frame graph work.
- For any acyclic concept map, `card.tier` equals `graph.nodes[card.id].height_to_leaf` (and `graph.max_layer`) when `card.id` is locked as root in `Prerequisite Tree`.
- `_refresh_sidebar_cache` keys on `(cards_version, sidebar_filter, sidebar_status_filter, sidebar_flat_mode, sidebar_sort_mode)` and precomputes `cached_sidebar_matching`, `cached_sidebar_folders`, `cached_sidebar_tiers`, and `cached_sidebar_external`.
- Grouped view renders `Tier N (count)` collapsible sections (default open) when `sidebar_sort_mode` is `TIER_DESC` or `TIER_ASC`, and preserves folder grouping when `sidebar_sort_mode` is `NAME_ASC`; `[External References]` uses `default_open` when `sidebar_status_filter == "external"` and collapsed (`none`) otherwise.
- Defaults: `sidebar_sort_mode = SidebarSortMode.TIER_DESC` (highest tier first, ties A-Z by `card.id`); checkbox label `"Flat list"`; both `sidebar_sort_mode` and `sidebar_flat_mode` persist via `hello_imgui.save_user_pref` / `load_user_pref`.

Files:
- [MODIFIED] app/models.py — add SidebarSortMode enum, ConceptCard.tier field, and AppState sidebar_sort_mode / cached_sidebar_tiers fields
- [MODIFIED] app/loader.py — add compute_concept_tiers(cards) reverse-Kahn longest-path DP and invoke it inside load_concept_folder
- [MODIFIED] app/sidebar.py — add sort dropdown, _sort_key_for_mode, T{tier} row badge, tooltip tier info, cached tier grouping, and Tier N sections
- [MODIFIED] app/main.py — persist sidebar_sort_mode and sidebar_flat_mode in load_user_prefs / save_user_prefs

Refs:
- .design-index/concept-map-gui.md:1-32 — updated active tier sorting design decision and symbol map
- app/prereq_tree.py:151-158 — existing height_to_leaf longest-path definition in build_prereq_tree

Verify: uv run python -m py_compile app/*.py && uv run python -c "from pathlib import Path; from app.loader import load_concept_folder; from app.prereq_tree import build_prereq_tree; from app.models import TreeStyle, TreeDirection, SidebarSortMode; from app.sidebar import _sort_key_for_mode; cards, err = load_concept_folder(Path('data-indexing-concept-map')); assert not err and cards['byte'].tier == 0 and cards['record'].tier == 1 and cards['b-tree-index'].tier == 5 and cards['lsm-tree-index'].tier == 6; g = build_prereq_tree('b-tree-index', cards, TreeStyle.LAYERED_TREE, TreeDirection.ROOT_TOP_BASICS_BOTTOM, True, True); assert g and g.max_layer == cards['b-tree-index'].tier; print('OK: tiers verified, max tier =', max(c.tier for c in cards.values()))"
