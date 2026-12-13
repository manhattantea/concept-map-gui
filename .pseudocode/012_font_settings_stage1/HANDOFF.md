pseudocode(stage1): menu-bar gear button and per-area font size + font family settings

Goal: Add a right-aligned gear button in the top menu bar that opens a floating Font Settings window for resizing fonts per UI element (UI / Chrome, File Browser, Lesson Body, Tree Canvas, Code Scale) and selecting UI and Lesson font families, persisted in concept_map_layout.ini.
Invariants:
- Dear ImGui 1.93.1 (via imgui-bundle) removed set_window_font_scale; use imgui.push_font(font, size) / pop_font() and imgui.get_style().font_size_base for UI sizing, and draw_list.add_text(font, size, pos, col, text) for tree canvas text.
- imgui_md font family pointers are read once per Context; cache one imgui_md.Context per family via imgui_md.create_context + set_current_context, then mutate imgui_md.get_font_options().regular_size / code_size_factor / code_block_size_factor live before render.
- Merge FontAwesome 4 icons into every loaded UI font so icons_fontawesome_4.ICON_FA_COG renders regardless of selected UI font.
- Keep WSL2 GALLIUM_DRIVER=d3d12 setup before imgui_bundle import and preserve all existing working code and frame caches.
- Defaults: ui_font_family="roboto", lesson_font_family="roboto", ui_font_size=15.0 (12..24), sidebar_font_size=15.0 (12..24), lesson_font_size=16.0 (13..30), tree_font_size=14.0 (11..22), code_font_scale=0.95 (0.75..1.35).
Files:
- [NEW] app/fonts.py — FontFamilySpec, FontRegistry (asset + system font discovery, FA4 icon merge, cached imgui_md contexts), reset_font_prefs, and floating render_font_settings_window
- [MODIFIED] app/models.py — AppState font family, per-area font size, and show_font_settings fields
- [MODIFIED] app/main.py — load_additional_fonts hook, font pref persistence, pre-frame UI font/size application, menu-bar gear button + View menu toggle, show_gui floating window, and exit cleanup
- [MODIFIED] app/sidebar.py — push/pop ui_font at state.sidebar_font_size around File Browser
- [MODIFIED] app/lesson_reader.py — push/pop ui_font at state.ui_font_size for reader chrome and call on_prepare_markdown_font before imgui_md.render
- [MODIFIED] app/tree_view.py — push/pop ui_font for tree toolbar and Outline Tree, and draw scaled canvas node text via draw_list.add_text(font, size, ...)
Refs:
- imgui_bundle.imgui.push_font(font: ImFont | None, font_size_base_unscaled: float) -> None
- imgui_bundle.imgui.ImDrawList.add_text(font: ImFont, font_size: float, pos: ImVec2, col: int, text_begin: str) -> None
- imgui_bundle.hello_imgui.load_font(font_filename: str, font_size: float, params: FontLoadingParams | None = None) -> ImFont
- imgui_bundle.hello_imgui.FontLoadingParams (inside_assets, merge_to_last_font, font_config)
- imgui_bundle.icons_fontawesome_4.ICON_FA_COG ('\uf013')
- imgui_bundle.imgui_md.create_context / set_current_context / destroy_context / get_font_options
Verify: uv run ruff check app/ && uv run python -c "import app.fonts, app.models, app.main, app.sidebar, app.lesson_reader, app.tree_view"
