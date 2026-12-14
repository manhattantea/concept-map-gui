Aliases: OpenIDEA plugin, div inspector, sidepanel preview, caret highlight, element isolation, openidea-plugin
Map:
- openidea-div-inspector/
  - Manifest & right sidepanel view -> plugin.toml :: div-preview, open-preview, toggle-isolate
  - Plugin lifecycle & caret sync -> src/lib.rs :: DivInspectorPlugin, Plugin, Views
  - HTML/JSX cursor parser & tag annotator -> src/html_cursor.rs :: parse_and_annotate, ElementSpan, ParsedPreview
  - Sandboxed sidepanel shell -> src/preview_html.rs :: build_shell_html

Active:
- Uses OpenIDEA's native WASM plugin model (`openidea:plugin@1.15+`, `wasm32-wasip2`) with a right-docked `[[contributes.views]]` tool window (`Body::Html`).
- Tracks caret via `EventKind::CaretMoved` (`settled == true` filter) and pushes JSON snapshots with `host::post_view_message` to avoid reloading the iframe on every keystroke.
- Clicking any rendered element in the sidepanel jumps back to its source tag via `host::open_location`.
- Requires `editor.read` and `events`; keeps `project.read` optional for loading local `<link rel="stylesheet">` files so inline-only HTML still works if denied.
- Strips `<script>` tags in preview HTML and renders inside a nested `srcdoc` iframe so page CSS cannot leak into inspector chrome.

Tentative:
- Isolate mode currently dims/hides non-ancestor elements while keeping ancestor CSS rules intact; may add a dedicated cloned-subtree box-model view if needed.
- JSX/TSX support uses lightweight tag scanning rather than a full JS evaluator, so dynamic `{expr}` children render literally.
