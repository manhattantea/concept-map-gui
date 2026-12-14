Aliases: OpenIDEA plugin, div inspector, split preview, sidepanel preview, shadow dom, caret highlight, element isolation, openidea-plugin

Map:
- openidea-div-inspector/
  - Manifest & split/panel views -> plugin.toml :: preview, panel, open-preview, toggle-isolate
  - Shared Shadow DOM web view -> web/index.html :: shadowRoot, scopeCssForShadow, sanitizePreviewHtml, handleSnapshot
  - Plugin lifecycle & caret sync -> src/lib.rs :: DivInspectorPlugin, PREVIEW_VIEW, PANEL_VIEW, Plugin, Views
  - HTML/JSX cursor parser & annotator -> src/html_cursor.rs :: parse_and_annotate, parse_html_fragment_at_offset, ElementSpan
  - JS DOM cursor parser -> src/js_dom_cursor.rs :: parse_and_annotate_js

Active:
- Uses OpenIDEA's native WASM plugin model (`openidea:plugin@1.15+`, `wasm32-wasip2`, `openidea-plugin` v0.1.60) with both a split custom editor (`preview`, `layout = "split"`) and a right tool window (`panel`) serving packaged `web/index.html`.
- Renders sanitized static DOM previews inside an open `ShadowRoot` (`DOMParser` stripping scripts, iframes, `on*` attrs, `javascript:` URLs) with selector-scoped CSS (`:root`/`html` -> `:host`, `body` -> `.oi-preview-body`).
- Tracks caret via coalesced `CaretMoved` (`settled == true`), `EditorFocused`, `FileSaved`, and debounced `window.openidea.document.onChange` (180ms), pushing JSON snapshots via `host::post_view_message`.
- Clicking any rendered element jumps back to source via `host::open_location`.
- Requires `editor.read` and `events`; keeps `project.read` optional for resolving local `<link rel="stylesheet">` and JS project CSS.
- Bounds JS extraction (128 KiB whole-file cap, 64 KiB cursor window, 256 nodes, 64 fragments), skips regex literals in scope/statement scans, scans raw closing tags without allocation, and advances past unquoted `/` in `extract_attr` to stay within OpenIDEA's 5B WASM fuel budget.

Tentative:
- Isolate mode dims non-ancestor elements while keeping ancestor CSS intact; may add a cloned-subtree box-model view if needed.
- JSX/TSX support uses lightweight tag scanning rather than a full JS evaluator, so dynamic `{expr}` children render literally.

Ruled Out:
- Nested `srcdoc` iframe (`src/preview_html.rs :: build_shell_html`) — blocked by OpenIDEA plugin web CSP (`default-src 'none'`, `frame-src 'none'`, opaque origin) [OBSERVED]; re-open only if OpenIDEA relaxes `frame-src` for plugin webviews.
