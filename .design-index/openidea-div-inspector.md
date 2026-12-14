Aliases: OpenIDEA plugin, div inspector, split preview, sidepanel preview, shadow dom, caret highlight, element isolation, folder tree, element explorer, openidea-plugin

Map:
- openidea-div-inspector/
  - Manifest & right tool window -> plugin.toml :: div-preview, preview, open-preview, toggle-isolate
  - Shared Shadow DOM web view & folder tree -> web/index.html :: shadowRoot, scopeCssForShadow, sanitizePreviewHtml, indexTreeFromSnapshot, renderTree, selectNodeById
  - Plugin lifecycle & caret sync -> src/lib.rs :: DivInspectorPlugin, PANEL_VIEW, PREVIEW_VIEW, PreviewSnapshot, Plugin, Views
  - HTML/JSX cursor parser & tree builder -> src/html_cursor.rs :: parse_and_annotate, parse_html_fragment_at_offset, build_tree_nodes, ElementSpan, TreeNode
  - JS DOM cursor parser -> src/js_dom_cursor.rs :: parse_and_annotate_js, extract_from_all_scopes

Active:
- Uses OpenIDEA's native WASM plugin model (`openidea:plugin@1.15+`, `wasm32-wasip2`, `openidea-plugin`) with right tool window `div-preview` as the primary UI (`customEditors` `preview` kept at `priority = "option"` for Open With).
- Displays a collapsible folder-style DOM element tree mimicking the opened file's element hierarchy (with filter, expand/collapse, keyboard nav, responsive split/stack at 560px) alongside the ShadowRoot live preview; clicking any tree node or breadcrumb previews that sub-element immediately and jumps the editor caret.
- Renders sanitized static DOM previews inside an open `ShadowRoot` (`DOMParser` stripping scripts, iframes, `on*` attrs, `javascript:` URLs) with selector-scoped CSS (`:root`/`html` -> `:host`, `body` -> `.oi-preview-body`), skipping DOM rebuilds when HTML/CSS is unchanged.
- Tracks caret via coalesced `CaretMoved` (`settled == true`), `EditorFocused`, `FileSaved`, and debounced `window.openidea.document.onChange` (180ms), pushing JSON snapshots (`filePath`, `tree`, `annotatedHtml`, `inlineCss`, `activeId`) via `host::post_view_message`.
- Requires `editor.read` and `events`; keeps `project.read` optional for resolving local `<link rel="stylesheet">` and JS project CSS.
- Bounds JS extraction (128 KiB whole-file multi-scope scan with per-scope `var_to_node` reset, 64 KiB cursor window above 128 KiB, 256 nodes, 64 fragments) and redirects Cargo `target-dir` via `.cargo/config.toml` to `/tmp/openidea-div-inspector-target`.

Tentative:
- Isolate mode dims non-ancestor elements while keeping ancestor CSS intact; may add a cloned-subtree box-model view if needed.
- JSX/TSX support uses lightweight tag scanning rather than a full JS evaluator, so dynamic `{expr}` children render literally.

Ruled Out:
- Nested `srcdoc` iframe (`src/preview_html.rs :: build_shell_html`) — blocked by OpenIDEA plugin web CSP (`default-src 'none'`, `frame-src 'none'`, opaque origin) [OBSERVED]; re-open only if OpenIDEA relaxes `frame-src` for plugin webviews.
- Default-priority `layout = "split"` custom editor for `*.html`/`*.htm` — shadowed by OpenIDEA's built-in `web.html` text-editor wrapper (`src/features/web/index.ts:94` wins first-match in `textEditorWrapperFor`) [OBSERVED]; re-open only if OpenIDEA lets plugin wrappers take precedence over built-in `web.html`.
