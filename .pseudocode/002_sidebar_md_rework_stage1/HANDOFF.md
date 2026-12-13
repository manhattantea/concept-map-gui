pseudocode(stage1): 3-pane sidebar + markdown frontmatter + run.sh rework

Goal: Rework run.sh and the Jai/ImGui concept map app into a 3-pane layout (left collapsible folder-navigation sidebar, center graph canvas, right docked Card Reader) with native .md (YAML frontmatter + Markdown body) support and read-only .yaml fallback.
Invariants:
- No floating ImGui card popup windows; all card reading happens in the docked right Card Reader pane with Back/Forward history.
- Primary format is .md with YAML frontmatter; .yaml/.yml loads read-only by synthesizing a unified Markdown body; .md wins when both share an id.
- Recursive folder walking and recursive File_Watcher skip hidden directories/files (leading ".") and preserve node positions, selection, and expanded sidebar directories on reload.
- Inline Markdown rendering uses word-by-word flow measurement against ImGui.GetContentRegionAvail().x and loaded DejaVu TTF font variants (graceful fallback to ImGui default font if missing) instead of SameLine + TextWrapped.
- Keep `#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";` in src/main.jai intact so compilation resolves ImGui SDL/GL backend without guessing Jai module paths.
- Keep legacy src/yaml_loader.jai untouched/unloaded during Stage 1 (can delete in Stage 2 once concept_loader.jai compiles).

Files:
- [MODIFIED] run.sh — incremental build-if-changed wrapper with build, rebuild, clean, run, and --help modes
- [MODIFIED] src/model.jai — Concept_Format, Folder_Tree_Node, Sidebar_State, Reader_State, Font_Set, unified Parsed_Card_Content.body_blocks
- [NEW] src/concept_loader.jai — recursive .md frontmatter + .yaml fallback parser, folder tree builder, and recursive live reload watcher
- [NEW] src/sidebar.jai — docked left folder-navigation sidebar (Folders/All tabs, live filter, drag splitter)
- [MODIFIED] src/card_renderer.jai — word-wrapped inline Markdown renderer, heading/mono fonts, and docked right Card Reader pane with history
- [MODIFIED] src/graph_canvas.jai — center-pane camera centering, selected-node edge highlighting, click-to-select into docked reader
- [MODIFIED] src/main.jai — DejaVu TTF font loading, dark theme styling, shared select_concept_card/history helpers, 3-pane layout loop

Refs:
- src/yaml_loader.jai:1-387 — legacy YAML parser & File_Watcher API usage (`init`, `add_directories`, `process_changes`, `deinit`, `visit_files`, `quick_sort`)
- src/main.jai:8 — `#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";`
- /usr/share/fonts/truetype/dejavu/ — DejaVuSans.ttf, DejaVuSans-Bold.ttf, DejaVuSansMono.ttf, DejaVuSansMono-Oblique.ttf

Verify: ./run.sh rebuild
