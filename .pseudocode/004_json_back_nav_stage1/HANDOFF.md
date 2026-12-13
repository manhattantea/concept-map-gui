pseudocode(stage1): rework concept-map-gui for .json cards and backward prerequisite navigation

Goal: Rework the Jai/ImGui concept map visualizer from .md/.yaml to 15-key /concept-map .json cards and support full backward prerequisite navigation down to the smallest concept (foundational stop-card or uncreated prerequisite stub) with cycle-safe breadcrumb trail, reverse "Used By" links, and canvas chain highlighting.
Invariants:
- Sole supported file format is .json matching the 15-key /concept-map schema (id, title, domain, description, role, depth_tier, in_scope, foundational, status, tags, lesson_tags, prerequisites, composed_of, related, lesson); parsed with a self-contained RFC 8259 parser using only Jai stdlib (no external JSON module).
- Selecting external prerequisite stubs (is_external == true) is allowed so Mode A maps let users drill all the way to unmaterialized leaf prerequisites; hot-reload upgrades a stub in place when its .json file appears on disk.
- All prerequisite graph traversals (canvas BFS chain cache, breadcrumb trail) guard against cycles via visited depth checks or trail truncation.
- Global External Refs checkbox stays off by default for clean initial layout, while external stubs inside the currently selected node's backward prerequisite chain remain visible on the canvas so clicking a stub never centers on empty space.
- Keep `#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";` in src/main.jai intact.
- Keep legacy src/yaml_loader.jai untouched/unloaded during Stage 1 (candidate for deletion in Stage 2).

Files:
- [MODIFIED] src/model.jai — Card_Status, Nav_Origin, 15-key JSON Concept_Node fields, node.dependents, Reader_State.prereq_trail, Canvas_State.prereq_chain_depth cache
- [MODIFIED] src/concept_loader.jai — self-contained RFC 8259 JSON parser, .json-only recursive loader/watcher, rebuild_dependent_links, live external-stub upgrade
- [MODIFIED] src/main.jai — Nav_Origin-aware select_concept_card (allowing external stubs + cycle-safe prereq_trail), step_up_prereq_trail, Backspace shortcut, .json modal prompt
- [MODIFIED] src/sidebar.jai — tag/description/role filtering and JSON status/foundational/scope badges ([F], [base], gen/edit/skel)
- [MODIFIED] src/graph_canvas.jai — cycle-safe BFS refresh_prereq_chain_cache, chain-aware external visibility, prerequisite chain edge/node highlighting, foundational & status styling, click-to-drill on canvas
- [MODIFIED] src/card_renderer.jai — lesson Markdown parsing, prerequisite breadcrumb bar, Up button, JSON header badges/description/tags/lesson_tags, foundational & stub stop banners, "Used By" reverse chips

Refs:
- src/main.jai:10 — `#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";`
- src/concept_loader.jai:283-345 — existing File_Watcher callback & recursive visit_files usage
- src/card_renderer.jai:213-588 — existing inline span & Markdown block parser/renderer (reused directly for node.lesson)
- data-indexing-concept-map/concepts/b-tree-index.json — real 15-key /concept-map JSON card sample in workspace

Verify: ./run.sh rebuild
