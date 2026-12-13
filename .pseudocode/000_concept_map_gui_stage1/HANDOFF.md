pseudocode(stage1): scaffold Jai ImGui concept-map visualizer with live YAML reload and Markdown/LaTeX cards

Goal: Build a Jai + ImGui desktop visualizer for concept-map YAML folders (`data-indexing-concept-map/concepts/*.yaml`) featuring real-time live reload, draggable/pannable/zoomable graph canvas, fold/unfold all controls, and resizable scrollable card windows with formatted Markdown and LaTeX math rendering.
Invariants:
- Workspace has no `.git` repo; checkpoints live in `.pseudocode/`.
- Live YAML reloads must preserve existing node positions (`pos`, `has_manual_pos`), selection, and open card window states (`card`).
- External referenced IDs (e.g. `tree`, `bit`, `file`) without local `.yaml` files are represented as lightweight ghost nodes (`is_external = true`) so edges stay valid.
- Card windows are independently resizable (min 320x220px, default 520x460px) with vertical scrolling and word-wrap to window width.
- LaTeX math uses an async cached rasterizer with a Unicode-styled fallback so rendering never blocks the 60fps UI loop.
Files:
- [NEW] src/model.jai — Core structs and enums for concept graph, canvas state, card windows, parsed Markdown blocks, and math texture cache
- [NEW] src/yaml_loader.jai — Concept-map YAML parser (scalars, lists, multiline `|`/`>`), folder loader, and debounced `File_Watcher` live reload
- [NEW] src/graph_canvas.jai — Interactive 2D graph canvas (pan/zoom, Fruchterman-Reingold initial layout, click-drag nodes, directed edges, fold/unfold)
- [NEW] src/card_renderer.jai — Markdown + LaTeX parser, async cached math texture resolver, and resizable scrollable ImGui card windows
- [NEW] src/main.jai — Window/OpenGL/ImGui bootstrap, top toolbar, folder switcher modal, and 60fps main loop
Verify: jai src/main.jai -output_path build
