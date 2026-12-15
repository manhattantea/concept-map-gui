Aliases: OpenIDEA plugin, div inspector, split preview, sidepanel preview, shadow dom, caret highlight, element isolation, folder tree, element explorer, openidea-plugin, live snapshot bridge, camera focus

Map:
- openidea-div-inspector/
  - Manifest & right tool window -> plugin.toml :: div-preview, preview, open-preview, toggle-isolate
  - Shared Shadow DOM web view, camera & folder tree -> web/index.html :: shadowRoot, scopeCssForShadow, sanitizePreviewHtml, indexTreeFromSnapshot, renderTree, selectNodeById, applyLiveSelectorFocus, focusCameraOnElement
  - Plugin lifecycle, snapshot loader & caret sync -> src/lib.rs :: DivInspectorPlugin, PANEL_VIEW, PREVIEW_VIEW, PreviewSnapshot, LiveDomSnapshot, load_live_snapshot
  - HTML/JSX cursor parser, tree builder & selectors -> src/html_cursor.rs :: parse_and_annotate, parse_html_fragment_at_offset, build_tree_nodes, build_selector_candidates, ElementSpan, TreeNode
  - JS DOM cursor parser -> src/js_dom_cursor.rs :: parse_and_annotate_js, extract_from_all_scopes
  - CSS rule cursor parser -> src/css_cursor.rs :: parse_and_annotate_css, extract_query_selectors
  - Zero-dep live DOM snapshot proxy -> bridge/bridge.py :: BridgeState, BridgeProxyHandler, run_file_watcher

Active:
- Uses OpenIDEA's native WASM plugin model (`openidea:plugin@1.23.0` pinned via `tag = "v0.1.60"`, `wasm32-wasip2`, `openidea-plugin`) with right tool window `div-preview` as the primary UI (`customEditors` `preview` kept at `priority = "option"` for Open With).
- Live full-page mode (Option 2): a companion zero-dep reverse-proxy (`bridge/bridge.py`) proxies any local dev server (`http://127.0.0.1:<port>`), injects a DOM/CSS observer + SSE file-watcher reload script, and atomically writes `.openidea/div-inspector.snapshot.json` (gitignored in `.openidea/.gitignore`).
- When a live snapshot exists, Div Inspector renders the full hydrated page inside `ShadowRoot` at the captured viewport size inside a pannable/zoomable camera (`Focus` | `Fit` | `Isolate`), moving the focal point and spotlight onto elements matching the caret's extracted CSS selector (HTML, JS/JSX, or CSS) with a `1 / N` multi-match stepper; falls back to per-file static preview when no snapshot exists.
- Live CSS editing: editing `.css` files overlays the unsaved CSS buffer into a dedicated `<style data-oi-live-css>` tag inside `ShadowRoot` in place without rebuilding the DOM.
- Displays a collapsible folder-style element tree mimicking the opened file's hierarchy (with filter, expand/collapse, keyboard nav, responsive split/stack at 560px); clicking any tree node focuses the matching live element and jumps the editor caret.
- Renders sanitized DOM inside an open `ShadowRoot` (`DOMParser` stripping scripts, iframes, `on*` attrs, `javascript:` URLs) with selector-scoped CSS (`:root`/`html` -> `:host`, `body` -> `.oi-preview-body`), syncing `htmlAttrs` (e.g. `data-theme`) onto `#stage-host`.
- Tracks caret via coalesced `CaretMoved` (`settled == true`), `EditorFocused`, `FileSaved`, and debounced `window.openidea.document.onChange` (180ms), pushing JSON snapshots via `host::post_view_message`.
- Requires `editor.read` and `events`; keeps `project.read` optional for reading `.openidea/div-inspector.snapshot.json`, `.openidea/div-inspector.json`, and local stylesheets.
- Bounds JS extraction (128 KiB whole-file multi-scope scan with per-scope `var_to_node` reset, 64 KiB cursor window above 128 KiB, 256 nodes, 64 fragments) and redirects Cargo `target-dir` via `.cargo/config.toml` to `/tmp/openidea-div-inspector-target`.

Tentative:
- Isolate mode dims non-ancestor elements while keeping ancestor CSS intact; may add a cloned-subtree box-model view if needed.
- JSX/TSX support uses lightweight tag scanning rather than a full JS evaluator, so dynamic `{expr}` children render literally in static fallback mode.

Ruled Out:
- Nested `srcdoc` iframe (`src/preview_html.rs :: build_shell_html`) — blocked by OpenIDEA plugin web CSP (`default-src 'none'`, `frame-src 'none'`, opaque origin) [OBSERVED]; re-open only if OpenIDEA relaxes `frame-src` for plugin webviews.
- Default-priority `layout = "split"` custom editor for `*.html`/`*.htm` — shadowed by OpenIDEA's built-in `web.html` text-editor wrapper (`src/features/web/index.ts:94` wins first-match in `textEditorWrapperFor`) [OBSERVED]; re-open only if OpenIDEA lets plugin wrappers take precedence over built-in `web.html`.
- Pure per-file static fragment preview as the only mode — lacks full page layout and runtime data (e.g. `data-indexing-concept-map` and SVG graph view) [USER]; kept only as automatic fallback when no live snapshot is present.
