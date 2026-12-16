// <~>
// Coordinates OpenIDEA editor/view events, cached source parsing and disk CSS lookups,
// authenticated split-channel Live Host sync (DOM vs CSS), and versioned delta updates
// to active webviews so caret movement avoids redundant parsing, disk I/O, and JSON traffic.
// <~>
mod css_cursor;
mod html_cursor;
mod js_dom_cursor;

use openidea_plugin::views::{View, ViewEvent, Viewport, Views};
use openidea_plugin::{
    Context, Error, Event, EventKind, HttpRequest, Invocation, Plugin, host, register_plugin,
};
use serde::{Deserialize, Serialize};

pub const PREVIEW_VIEW: &str = "preview";
pub const PANEL_VIEW: &str = "div-preview";
const HOST_SETTINGS_STORAGE_KEY: &str = "div-inspector.host-settings";
const EMBEDDED_CONNECTOR_SCRIPT: &str = include_str!("../bridge/host_connector.py");

fn is_supported_view(view: &str) -> bool {
    view == PREVIEW_VIEW || view == PANEL_VIEW
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "kebab-case")]
enum PreviewSourceMode {
    #[default]
    Auto,
    Live,
    Static,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "kebab-case")]
enum HostConnectionState {
    #[default]
    Disconnected,
    Connecting,
    Live,
    StaticBackup,
    Error,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
struct LiveHostSettings {
    app_url: String,
    #[serde(default)]
    mode: PreviewSourceMode,
    #[serde(default)]
    cdp_attach_port: Option<u16>,
}

impl Default for LiveHostSettings {
    fn default() -> Self {
        Self {
            app_url: "http://127.0.0.1:5173".to_string(),
            mode: PreviewSourceMode::Auto,
            cdp_attach_port: None,
        }
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct LiveHostStatus {
    state: HostConnectionState,
    mode: PreviewSourceMode,
    framework: String,
    has_hmr: bool,
    app_url: String,
    cdp_attach_port: Option<u16>,
    control_port: Option<u16>,
    attached: bool,
    capture_seq: u64,
    error: Option<String>,
    permission_needed: Option<String>,
}

// <~>
// Stores cached cursor-independent parse trees, resolved static CSS, and per-view revision
// watermarks so caret moves skip reparsing, skip disk CSS walks, and emit tiny delta payloads.
// <~>
enum CachedParsedKind {
    Html(html_cursor::ParsedHtmlDoc),
    Js(js_dom_cursor::ParsedJsDoc),
    Css(css_cursor::ParsedCssDoc),
}

struct CachedSourceDoc {
    path: String,
    content_hash: u64,
    content_len: usize,
    has_annotated_html: bool,
    tree_rev: u64,
    static_dom_rev: u64,
    kind: CachedParsedKind,
}

struct CachedDiskCss {
    path: String,
    css_rev: u64,
    linked_css: String,
    css_fallback: Option<(String, String, Vec<(String, String)>, String)>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
struct ViewSyncState {
    dom_rev: u64,
    css_rev: u64,
    tree_rev: u64,
    live_css_rev: u64,
    live_mode: bool,
    supported: bool,
    file_path: String,
}

#[derive(Default)]
pub struct DivInspectorPlugin {
    isolate_mode: bool,
    last_path: Option<String>,
    last_line: u32,
    last_col: u32,
    last_active_tag: Option<String>,
    last_payload_json: Option<String>,
    last_cursor_push_json: Option<String>,
    host_settings: LiveHostSettings,
    host_settings_loaded: bool,
    detected_framework: String,
    cached_framework_root: Option<String>,
    has_hmr: bool,
    connector_child: Option<host::Child>,
    connector_ws: Option<host::WebSocket>,
    control_port: Option<u16>,
    connector_token: Option<String>,
    connected_cdp_attach_port: Option<u16>,
    attached_browser: bool,
    capture_seq: u64,
    live_dom_seq: u64,
    live_css_seq: u64,
    live_dom_rev: u64,
    live_css_rev: u64,
    live_css_text: String,
    live_snapshot: Option<LiveDomSnapshot>,
    host_error: Option<String>,
    permission_needed: Option<String>,
    rev_counter: u64,
    doc_cache: Option<CachedSourceDoc>,
    disk_css_cache: Option<CachedDiskCss>,
    last_live_css_override_hash: u64,
    last_live_css_override_rev: u64,
    preview_view_ready: bool,
    panel_view_ready: bool,
    preview_sync: Option<ViewSyncState>,
    panel_sync: Option<ViewSyncState>,
}

#[derive(Debug, Deserialize)]
struct CaretMovedPayload {
    path: String,
    line: u32,
    col: u32,
    settled: bool,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct LiveCursorPayload {
    file_name: String,
    file_path: String,
    line: u32,
    col: u32,
    active_tag_summary: String,
    focus_selectors: Vec<String>,
    live_css_override: String,
    isolate_mode: bool,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LiveViewport {
    width: u32,
    height: u32,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LiveDomSnapshot {
    #[serde(default)]
    url: String,
    #[serde(default)]
    captured_at: u64,
    #[serde(default)]
    dom_seq: u64,
    #[serde(default)]
    css_seq: u64,
    #[serde(default)]
    framework: String,
    #[serde(default)]
    has_hmr: bool,
    viewport: Option<LiveViewport>,
    #[serde(default)]
    html_attrs: Vec<(String, String)>,
    #[serde(default)]
    body_class: String,
    #[serde(default)]
    body_html: String,
    #[serde(default)]
    css: Option<String>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct PreviewSnapshot {
    is_delta: bool,
    file_name: String,
    file_path: String,
    source_hint_path: String,
    active_line: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    annotated_html: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    inline_css: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    live_css_override: Option<String>,
    active_id: Option<usize>,
    breadcrumb: Vec<String>,
    active_tag_summary: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    tree: Option<Vec<html_cursor::TreeNode>>,
    focus_selectors: Vec<String>,
    live_mode: bool,
    live_url: String,
    live_captured_at: u64,
    viewport_width: u32,
    viewport_height: u32,
    html_attrs: Vec<(String, String)>,
    body_class: String,
    full_page: bool,
    isolate_mode: bool,
    supported: bool,
    static_fallback_reason: Option<String>,
    host_status: LiveHostStatus,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "kebab-case")]
enum WebViewMessage {
    Ready,
    Refresh {
        #[serde(default)]
        force: bool,
    },
    SelectElement { line: u32, col: u32 },
    SetIsolate { enabled: bool },
    SaveHostSettings {
        #[serde(rename = "appUrl")]
        app_url: String,
        #[serde(default)]
        mode: PreviewSourceMode,
        #[serde(rename = "cdpAttachPort", default)]
        cdp_attach_port: Option<u16>,
    },
    ConnectHost {
        #[serde(rename = "appUrl")]
        app_url: String,
        #[serde(default)]
        mode: PreviewSourceMode,
        #[serde(rename = "cdpAttachPort", default)]
        cdp_attach_port: Option<u16>,
    },
    DisconnectHost,
    DetectHost,
    SetPreviewMode {
        mode: PreviewSourceMode,
    },
    OpenAppBrowser,
    OpenPermissions,
}

impl Plugin for DivInspectorPlugin {
    fn activate(&mut self, _ctx: &Context) -> Result<(), Error> {
        let _ = host::subscribe(EventKind::CaretMoved);
        let _ = host::subscribe(EventKind::EditorFocused);
        let _ = host::subscribe(EventKind::FileSaved);
        let _ = host::subscribe(EventKind::WebsocketReady);
        Ok(())
    }

    // <~>
    // Tears down the managed Python connector and headless browser cleanly on plugin unload
    // so IDE shutdown or plugin reload never leaves orphaned processes behind.
    // <~>
    fn deactivate(&mut self) {
        // call self.disconnect_live_host()
    }

    fn run_command(
        &mut self,
        id: &str,
        ctx: &Invocation,
        _arg: Option<&str>,
    ) -> Result<Option<String>, Error> {
        match id {
            "open-preview" => {
                let _ = host::reveal_view(PANEL_VIEW);
                self.sync_from_editor(ctx, None, None);
                Ok(None)
            }
            "toggle-isolate" => {
                self.isolate_mode = !self.isolate_mode;
                self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                Ok(None)
            }
            _ => Err(Error::NotFound(format!("unknown command: {id}"))),
        }
    }

    // <~>
    // Coalesces bursts of caret, focus, save, and WebSocket wakeup events while ensuring
    // background saves of non-markup files never wipe the active preview and live HMR saves
    // do not double-sync stale DOM before the browser push arrives.
    // <~>
    fn handle_events(&mut self, events: &[Event], ctx: &Invocation) {
        // track latest PendingEventAction (SettledCaret, EditorFocused, FileSaved, LiveSnapshotPush) plus saved_path
        for event in events {
            // CaretMoved (settled == true) -> record SettledCaret
            // EditorFocused(Some(path)) -> record EditorFocused(path)
            // FileSaved(path) -> record saved_path, invalidate disk_css_cache (and framework cache if package.json/config changed), record FileSaved(path)
            // WebSocketReady matching connector_ws -> call drain_connector_websocket(); if snapshot or disconnect occurred and latest is None -> record LiveSnapshotPush
        }

        // if saved_path is Some and control_port is Some
            // notify host via self.notify_host_file_saved(saved_path)

        // dispatch latest:
            // SettledCaret: if unsupported -> clear active tag and post_unsupported; else update last_path/line/col and call sync_from_editor
            // EditorFocused(path): if supported -> call sync_from_editor; else post_unsupported
            // FileSaved(saved_path):
                // inspect active ctx.editor().path(); if active editor is unsupported or absent -> do NOT wipe preview for unrelated background file saves
                // if active editor is supported:
                    // if Live mode is active with connected WS and saved_path != active_editor_path -> skip redundant sync (wait for WS live push)
                    // else -> call sync_from_editor(ctx, None, None)
            // LiveSnapshotPush -> call sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
    }
}

impl Views for DivInspectorPlugin {
    fn render(
        &mut self,
        view: &str,
        _viewport: Option<Viewport>,
        _ctx: &Invocation,
    ) -> Result<View, Error> {
        if !is_supported_view(view) {
            return Err(Error::NotFound(format!("unknown view: {view}")));
        }
        Ok(View::message(
            "Div Inspector live preview is rendered by the plugin's web view.",
        ))
    }

    fn handle(&mut self, view: &str, event: ViewEvent, ctx: &Invocation) -> Result<(), Error> {
        if !is_supported_view(view) {
            return Err(Error::NotFound(format!("unknown view: {view}")));
        }

        match event {
            ViewEvent::Message(raw) => {
                let msg = match serde_json::from_str::<WebViewMessage>(&raw) {
                    Ok(parsed) => parsed,
                    Err(err) => {
                        self.host_error = Some(format!("Ignored malformed UI message: {err}"));
                        self.sync_from_editor(ctx, None, Some(view));
                        return Ok(());
                    }
                };
                match msg {
                    // <~>
                    // Tracks active views and prevents debounced auto-typing Refresh messages
                    // from triggering redundant blocking GET /snapshot fetches when WS push is live.
                    // <~>
                    WebViewMessage::Ready => {
                        // mark view ready (preview_view_ready or panel_view_ready) and reset its ViewSyncState to None so it receives a full initial snapshot
                        // call ensure_framework_detected(ctx)
                        // if control_port is Some and live_snapshot is None -> call fetch_live_snapshot(true)
                        // call sync_from_editor(ctx, None, Some(view))
                    }
                    WebViewMessage::Refresh { force } => {
                        // mark view ready
                        // if force is true -> reset view's ViewSyncState and invalidate disk_css_cache
                        // if control_port is Some and (force or live_snapshot is None or connector_ws is None)
                            // call fetch_live_snapshot(force)
                        // call sync_from_editor(ctx, None, Some(view))
                    }
                    WebViewMessage::SelectElement { line, col } => {
                        if let Some(path) = &self.last_path {
                            let _ = host::open_location(path, line, col);
                        }
                    }
                    WebViewMessage::SetIsolate { enabled } => {
                        self.isolate_mode = enabled;
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::SaveHostSettings {
                        app_url,
                        mode,
                        cdp_attach_port,
                    } => {
                        self.save_host_settings(app_url, mode, cdp_attach_port);
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::ConnectHost {
                        app_url,
                        mode,
                        cdp_attach_port,
                    } => {
                        self.save_host_settings(app_url, mode, cdp_attach_port);
                        self.connect_live_host(ctx);
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::DisconnectHost => {
                        self.disconnect_live_host();
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::DetectHost => {
                        self.detect_and_probe_host(ctx);
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::SetPreviewMode { mode } => {
                        self.ensure_host_settings_loaded();
                        self.host_settings.mode = mode;
                        self.persist_host_settings();
                        if mode == PreviewSourceMode::Static {
                            self.disconnect_live_host();
                        }
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::OpenAppBrowser => {
                        self.ensure_host_settings_loaded();
                        match normalize_loopback_app_url(&self.host_settings.app_url) {
                            Some(url) => {
                                if let Err(err) = host::open_url(&url) {
                                    self.host_error =
                                        Some(format!("Failed to open browser: {err}"));
                                    self.sync_from_editor(
                                        ctx,
                                        Some((self.last_line, self.last_col)),
                                        None,
                                    );
                                }
                            }
                            None => {
                                self.host_error = Some(
                                    "App URL must be a local http://127.0.0.1 or http://localhost address."
                                        .to_string(),
                                );
                                self.sync_from_editor(
                                    ctx,
                                    Some((self.last_line, self.last_col)),
                                    None,
                                );
                            }
                        }
                    }
                    WebViewMessage::OpenPermissions => {
                        if let Err(err) = host::open_permissions() {
                            self.host_error =
                                Some(format!("Unable to open plugin permissions: {err}"));
                            self.sync_from_editor(
                                ctx,
                                Some((self.last_line, self.last_col)),
                                None,
                            );
                        }
                    }
                }
            }
            _ => {}
        }

        Ok(())
    }
}

impl DivInspectorPlugin {
    // <~>
    // Synchronizes editor state to active webview(s) using cached source parses, cached static
    // CSS (skipped entirely in Live mode), and per-view revision watermarks so caret moves send
    // small delta payloads instead of re-serializing full HTML, CSS, and element trees.
    // <~>
    fn sync_from_editor(
        &mut self,
        ctx: &Invocation,
        caret: Option<(u32, u32)>,
        target_view: Option<&str>,
    ) {
        self.ensure_host_settings_loaded();
        self.ensure_framework_detected(ctx);
        self.poll_connector_child();
        let _ = self.drain_connector_websocket();

        let Some(editor) = ctx.editor() else {
            self.last_active_tag = None;
            self.post_unsupported("", target_view);
            return;
        };

        let path = editor.path();
        if !is_supported_markup_path(&path) {
            self.last_active_tag = None;
            self.post_unsupported(file_basename(&path), target_view);
            return;
        }

        let Ok(doc) = editor.document() else {
            self.last_active_tag = None;
            self.post_unsupported(file_basename(&path), target_view);
            return;
        };

        let (line, col) = caret.unwrap_or_else(|| {
            editor
                .selections()
                .ok()
                .and_then(|ranges| ranges.into_iter().next())
                .map(|range| (range.start.line, range.start.character))
                .unwrap_or((0, 0))
        });

        // determine live_mode BEFORE any static HTML/CSS extraction so Live mode never wastes work on disk CSS walks
        // if host_settings.mode != Static and control_port is Some and live_snapshot is None
            // fetch initial live snapshot via fetch_live_snapshot(true)
        // set live_mode = host_settings.mode != Static && live_snapshot has non-empty body_html

        // compute 64-bit FNV-1a content_hash of doc.text and reuse doc_cache when (path, content_hash, len) matches
        // for HTML: pass include_annotated_html = !live_mode; re-parse only on cache miss or upgrade from !has_annotated_html to Static mode
        // for JS: reuse cache when js_doc_covers_cursor is true; re-parse only on miss or caret leaving window
        // for CSS: reuse cache on hash match; track live_css_override_hash / live_css_override_rev so unchanged CSS text is not re-sent on caret moves
        // resolve (active_id, breadcrumb, active_tag_summary, focus_selectors) from cached doc in O(spans)

        // assemble DOM/CSS source metadata and revision IDs (dom_rev, css_rev, tree_rev, live_css_rev)
        // if live_mode:
            // read body_html, url, captured_at, viewport, html_attrs, body_class from live_snapshot and inline_css from live_css_text
            // use live_dom_rev and live_css_rev
        // else (Static backup mode):
            // resolve linked/project/fallback CSS through disk_css_cache (reading disk only on cache miss or after FileSaved)
            // read html_attrs, body_class, is_full_html directly from cached ParsedHtmlDoc (zero second scan or lowercase clone)
            // compute static_fallback_reason

        // post versioned delta (or full initial snapshot) to each target view via post_snapshot_to_views
            // omit annotated_html when view's synced dom_rev == current dom_rev and live_mode unchanged
            // omit inline_css when view's synced css_rev == current css_rev and live_mode unchanged
            // omit tree when view's synced tree_rev == current tree_rev and file_path unchanged
            // omit live_css_override when view's synced live_css_rev == current live_css_rev
            // record last_payload_json, last_path, last_line, last_col, last_active_tag

        // push cursor to connector ONLY when attached_browser is true OR (is_css and live_css_override_hash changed)
        // skip blocking HTTP POST /cursor completely during headless browsing when CSS did not change
    }

    // <~>
    // Allocates monotonically increasing revision IDs and posts per-view delta payloads only
    // to ready views (falling back to both views when no view has registered ready yet).
    // <~>
    fn next_rev(&mut self) -> u64 {
        // increment self.rev_counter (starting at 1) and return it
    }

    fn post_unsupported(&mut self, file_name: &str, target_view: Option<&str>) {
        // build unsupported PreviewSnapshot (is_delta: false, heavy fields set to Some(empty))
        // reset ViewSyncState for targeted views to supported: false
        // serialize once, save last_payload_json, and post only to active/targeted views
    }

    fn post_to_views(&self, target_view: Option<&str>, json: &str) {
        // if target_view is Some(view) -> host::post_view_message(view, json)
        // else if preview_view_ready or panel_view_ready -> post only to views marked ready
        // else -> post to both PREVIEW_VIEW and PANEL_VIEW (preserves unit test and pre-ready delivery)
    }

    fn ensure_host_settings_loaded(&mut self) {
        if self.host_settings_loaded {
            return;
        }
        self.host_settings_loaded = true;
        if let Ok(Some(raw)) = host::storage::get(HOST_SETTINGS_STORAGE_KEY)
            && let Ok(mut loaded) = serde_json::from_str::<LiveHostSettings>(&raw)
        {
            if let Some(url) = normalize_loopback_app_url(&loaded.app_url) {
                loaded.app_url = url;
            } else {
                loaded.app_url = LiveHostSettings::default().app_url;
            }
            loaded.cdp_attach_port = loaded.cdp_attach_port.filter(|&p| p > 0);
            self.host_settings = loaded;
        }
    }

    fn persist_host_settings(&self) {
        if let Ok(json) = serde_json::to_string(&self.host_settings) {
            let _ = host::storage::set(HOST_SETTINGS_STORAGE_KEY, &json);
        }
    }

    fn save_host_settings(
        &mut self,
        app_url: String,
        mode: PreviewSourceMode,
        cdp_attach_port: Option<u16>,
    ) {
        self.ensure_host_settings_loaded();
        if let Some(url) = normalize_loopback_app_url(&app_url) {
            self.host_settings.app_url = url;
        }
        self.host_settings.mode = mode;
        self.host_settings.cdp_attach_port = cdp_attach_port.filter(|&p| p > 0);
        self.persist_host_settings();
    }

    // <~>
    // Caches workspace framework detection per project root so repeated syncs and Detect
    // clicks do not re-run up to 22 filesystem existence checks.
    // <~>
    fn ensure_framework_detected(&mut self, ctx: &Invocation) {
        // read current project root (if any); if cached_framework_root matches and detected_framework is non-empty -> return
        // call detect_workspace_framework(ctx), store detected_framework and cached_framework_root
    }

    // <~>
    // Probes the saved app URL port first, then framework-ordered fallback ports using
    // lightweight HTTP HEAD requests (120ms timeout) instead of downloading full GET bodies.
    // <~>
    fn detect_and_probe_host(&mut self, ctx: &Invocation) {
        // load host settings, clear host_error/permission_needed, refresh framework detection
        // extract saved port from host_settings.app_url and prepend it to deduplicated framework port list
        for port in candidate_ports {
            // send HttpRequest { method: "HEAD", url: "http://127.0.0.1:{port}/", timeout_ms: Some(120), .. }
            // if Ok(resp) with status < 500 (or 405 Method Not Allowed, which still proves a live HTTP server!)
                // save http://127.0.0.1:{port}, persist_host_settings(), and return
            // if Err(Error::Denied(_)) -> set permission_needed = "net:127.0.0.1" and host_error, return
        }
        // set "No local dev server found..." error if no port responded
    }

    // <~>
    // Reuses an already-running live connector via authenticated POST /navigate when only
    // appUrl changed, avoiding cold-booting Python and Chromium. On fresh start, polls with
    // fast 40ms->100ms backoff, stores the handshake auth token, attaches X-OI-Token to the
    // WebSocket request, and lets the WS push deliver the first snapshot instead of polling 204.
    // <~>
    fn connect_live_host(&mut self, ctx: &Invocation) {
        #[derive(Deserialize)]
        #[serde(rename_all = "camelCase")]
        struct ConnectorHandshake {
            control_port: u16,
            #[serde(default)]
            attached: bool,
            #[serde(default)]
            token: String,
        }

        // ensure_host_settings_loaded, ensure_framework_detected, poll_connector_child
        // normalize host_settings.app_url (abort with loopback error if invalid)
        // clear host_error and permission_needed

        // warm-reuse fast path: if connector_child is Some, control_port is Some, connector_ws is Some,
        // and connected_cdp_attach_port == host_settings.cdp_attach_port
            // send authenticated POST /navigate with {"url": app_url} and X-OI-Token header (timeout 200ms)
            // if 2xx -> reset live_dom_seq/live_css_seq/live_snapshot so new page replaces cleanly and return

        // cold-start path: call disconnect_live_host(), start task banner, build script_args
        // iterate python / python3 / py candidates via host::start(&cmd, project.as_ref())
            // write EMBEDDED_CONNECTOR_SCRIPT to stdin and close_stdin()
            // poll child.wait(wait_ms) up to 6000ms total using 40ms intervals for first 15 iterations then 100ms
            // parse ConnectorHandshake JSON line (requiring control_port > 0)
            // store connector_child, control_port, connector_token, connected_cdp_attach_port, attached_browser
            // connect host::WebSocket to ws://127.0.0.1:{control_port}/ws with header ("X-OI-Token", token)
            // skip immediate GET /snapshot when WS connected (initial_wakeup / first snapshot push drives fetch);
            // only call fetch_live_snapshot(true) if WS failed to connect
    }

    fn disconnect_live_host(&mut self) {
        // if control_port is Some -> send authenticated POST /shutdown (with X-OI-Token, 150ms timeout)
        // drop connector_ws, kill connector_child
        // clear control_port, connector_token, connected_cdp_attach_port, attached_browser, capture_seq,
        // live_dom_seq, live_css_seq, live_css_text, live_snapshot, last_cursor_push_json, host_error, permission_needed
        // invalidate preview_sync and panel_sync so next sync sends a fresh full snapshot
    }

    fn poll_connector_child(&mut self) {
        let exited = if let Some(child) = self.connector_child.as_ref() {
            match child.wait(0) {
                Ok(chunk) if chunk.status.is_some() => Some((chunk.status.unwrap_or(-1), chunk.stderr)),
                _ => None,
            }
        } else {
            None
        };

        if let Some((code, stderr)) = exited {
            self.connector_child = None;
            self.connector_ws = None;
            self.control_port = None;
            self.connector_token = None;
            self.connected_cdp_attach_port = None;
            self.attached_browser = false;
            self.live_snapshot = None;
            self.live_dom_seq = 0;
            self.live_css_seq = 0;
            self.live_css_text.clear();
            self.host_error = Some(extract_connector_error(
                &stderr,
                format!("Live host connector exited unexpectedly (code {code})."),
            ));
        }
    }

    // <~>
    // Drains loopback WebSocket wakeups, fetches only the changed channel (DOM without CSS
    // when cssSeq matches, plus /snapshot/css only when cssSeq advances), and surfaces an
    // explicit error state if the WebSocket closes unexpectedly instead of staying green.
    // <~>
    fn drain_connector_websocket(&mut self) -> bool {
        #[derive(Deserialize)]
        #[serde(rename_all = "camelCase")]
        struct ConnectorWakeup {
            #[serde(rename = "type", default)]
            kind: String,
            #[serde(default)]
            seq: u64,
            #[serde(default)]
            dom_seq: u64,
            #[serde(default)]
            css_seq: u64,
            #[serde(default)]
            framework: String,
            #[serde(default)]
            has_hmr: Option<bool>,
            #[serde(default)]
            error: String,
        }

        // drain up to 32 messages from self.connector_ws
        // track latest newer_dom (dom_seq > live_dom_seq or seq > capture_seq) and newer_css (css_seq > live_css_seq)
        // update detected_framework, has_hmr, host_error from messages
        // if batch.closed is true:
            // clear connector_ws, control_port, connector_token, connected_cdp_attach_port, live_snapshot, live_dom_seq, live_css_seq, live_css_text
            // set host_error if none already set ("Live host connection closed. Reconnect or switch to Static backup.")
            // return true so UI immediately exits stale green "Live" state
        // if newer_css -> call fetch_live_css()
        // if newer_dom -> call fetch_live_snapshot(false) (requests /snapshot?excludeCss=1)
        // return newer_dom || newer_css
    }

    // <~>
    // Fetches live DOM snapshot (omitting CSS when excludeCss=1 is used) with X-OI-Token auth
    // and updates live_dom_rev / live_css_rev watermarks cleanly.
    // <~>
    fn fetch_live_snapshot(&mut self, include_css: bool) {
        // build GET http://127.0.0.1:{port}/snapshot or /snapshot?excludeCss=1 with X-OI-Token header (timeout 500ms)
        // on 200: parse LiveDomSnapshot, update detected_framework, has_hmr, live_dom_seq, live_dom_rev = next_rev()
        // if snap.css is Some(css) -> update live_css_text, live_css_seq = snap.css_seq, live_css_rev = next_rev()
        // elif snap.css_seq > live_css_seq -> call fetch_live_css()
        // store live_snapshot = Some(snap), clear host_error
        // on Error::Denied -> record permission_needed = "net:127.0.0.1" and host_error
    }

    fn fetch_live_css(&mut self) {
        // build GET http://127.0.0.1:{port}/snapshot/css with X-OI-Token header (timeout 500ms)
        // on 200: decode UTF-8 body into live_css_text, parse X-OI-Css-Seq response header into live_css_seq, bump live_css_rev = next_rev()
        // on Error::Denied -> record permission_needed = "net:127.0.0.1" and host_error
    }

    fn notify_host_file_saved(&self, file_path: &str) {
        // if control_port is Some -> send authenticated POST /reload with Content-Type: application/json, X-OI-Token, timeout 150ms
    }

    fn current_host_status(&self, live_mode: bool) -> LiveHostStatus {
        let state = if self.host_settings.mode == PreviewSourceMode::Static {
            HostConnectionState::StaticBackup
        } else if self.host_error.is_some() {
            HostConnectionState::Error
        } else if live_mode {
            HostConnectionState::Live
        } else if self.control_port.is_some() {
            HostConnectionState::Connecting
        } else if self.host_settings.mode == PreviewSourceMode::Auto {
            HostConnectionState::StaticBackup
        } else {
            HostConnectionState::Disconnected
        };

        LiveHostStatus {
            state,
            mode: self.host_settings.mode,
            framework: self.detected_framework.clone(),
            has_hmr: self.has_hmr,
            app_url: self.host_settings.app_url.clone(),
            cdp_attach_port: self.host_settings.cdp_attach_port,
            control_port: self.control_port,
            attached: self.attached_browser,
            capture_seq: self.capture_seq,
            error: self.host_error.clone(),
            permission_needed: self.permission_needed.clone(),
        }
    }
}

fn extract_connector_error(stderr: &str, fallback: String) -> String {
    for line in stderr.lines().rev() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if let Ok(val) = serde_json::from_str::<serde_json::Value>(trimmed)
            && let Some(err_str) = val.get("error").and_then(|v| v.as_str())
            && !err_str.trim().is_empty()
        {
            return err_str.trim().to_string();
        }
        return trimmed.to_string();
    }
    fallback
}

fn is_full_html_document(src: &str) -> bool {
    let lower = src.to_ascii_lowercase();
    lower.contains("<!doctype") || lower.contains("<html") || lower.contains("<body")
}

fn normalize_loopback_app_url(raw: &str) -> Option<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return None;
    }

    let lower = trimmed.to_ascii_lowercase();
    let with_scheme = if lower.starts_with("http://") {
        format!("http://{}", &trimmed[7..])
    } else if !trimmed.contains("://")
        && (lower.starts_with("localhost")
            || lower.starts_with("127.0.0.1")
            || lower.starts_with("[::1]"))
    {
        format!("http://{trimmed}")
    } else {
        return None;
    };

    let after_scheme = with_scheme.strip_prefix("http://")?;
    let authority_end = after_scheme
        .find(['/', '?', '#'])
        .unwrap_or(after_scheme.len());
    let authority = &after_scheme[..authority_end];
    let rest = &after_scheme[authority_end..];

    if authority.is_empty() || authority.contains('@') {
        return None;
    }

    let (host, port_opt) = if let Some(after_bracket) = authority.strip_prefix('[') {
        let close = after_bracket.find(']')?;
        let host = format!("[{}]", &after_bracket[..close]);
        let tail = &after_bracket[close + 1..];
        let port = if tail.is_empty() {
            None
        } else {
            Some(tail.strip_prefix(':')?)
        };
        (host, port)
    } else if let Some((h, p)) = authority.split_once(':') {
        (h.to_string(), Some(p))
    } else {
        (authority.to_string(), None)
    };

    let host_lower = host.to_ascii_lowercase();
    if !matches!(host_lower.as_str(), "127.0.0.1" | "localhost" | "[::1]") {
        return None;
    }

    let normalized_authority = if let Some(port_str) = port_opt {
        let port: u16 = port_str.parse().ok()?;
        if port == 0 {
            return None;
        }
        format!("{host_lower}:{port}")
    } else {
        host_lower
    };

    if rest.is_empty() || rest == "/" {
        Some(format!("http://{normalized_authority}"))
    } else {
        Some(format!("http://{normalized_authority}{rest}"))
    }
}

fn read_workspace_file(project: &host::Project, rel: &str) -> Option<String> {
    if let Ok(content) = project.read_file(rel) {
        return Some(content);
    }
    if let Ok(root) = project.root() {
        let abs = join_dir_file(&root, rel);
        if let Ok(content) = project.read_file(&abs) {
            return Some(content);
        }
    }
    None
}

fn workspace_file_exists(project: &host::Project, rel: &str) -> bool {
    if project.exists(rel).unwrap_or(false) {
        return true;
    }
    if let Ok(root) = project.root() {
        let abs = join_dir_file(&root, rel);
        if project.exists(&abs).unwrap_or(false) {
            return true;
        }
    }
    false
}

fn detect_workspace_framework(ctx: &Invocation) -> String {
    let Some(project) = ctx.project() else {
        return "vanilla".to_string();
    };

    if let Some(pkg_raw) = read_workspace_file(&project, "package.json")
        && let Ok(pkg) = serde_json::from_str::<serde_json::Value>(&pkg_raw)
    {
        let has_dep = |name: &str| {
            pkg.get("dependencies")
                .and_then(|d| d.get(name))
                .is_some()
                || pkg
                    .get("devDependencies")
                    .and_then(|d| d.get(name))
                    .is_some()
        };

        if has_dep("next") {
            return "next".to_string();
        }
        if has_dep("nuxt") {
            return "vue".to_string();
        }
        if has_dep("@sveltejs/kit") || has_dep("svelte") {
            return "svelte".to_string();
        }
        if has_dep("astro") {
            return "astro".to_string();
        }
        if has_dep("@angular/core") {
            return "angular".to_string();
        }
        if has_dep("react") && has_dep("vite") {
            return "react-vite".to_string();
        }
        if has_dep("react") {
            return "react".to_string();
        }
        if has_dep("vue") {
            return "vue".to_string();
        }
        if has_dep("vite") {
            return "vite".to_string();
        }
    }

    let config_probes: &[(&str, &str)] = &[
        ("next.config.mjs", "next"),
        ("next.config.js", "next"),
        ("next.config.ts", "next"),
        ("vite.config.ts", "vite"),
        ("vite.config.js", "vite"),
        ("vite.config.mjs", "vite"),
        ("svelte.config.js", "svelte"),
        ("svelte.config.ts", "svelte"),
        ("astro.config.mjs", "astro"),
        ("astro.config.ts", "astro"),
        ("angular.json", "angular"),
    ];
    for &(file, fw) in config_probes {
        if workspace_file_exists(&project, file) {
            return fw.to_string();
        }
    }

    "vanilla".to_string()
}

fn build_static_fallback_reason(
    path: &str,
    annotated_html: &str,
    mode: PreviewSourceMode,
    framework: &str,
) -> Option<String> {
    if annotated_html.trim().is_empty() {
        return Some(
            "Static backup could not extract markup from this file. Connect a running dev server for full live rendering."
                .to_string(),
        );
    }

    let lower = path.to_ascii_lowercase();
    let is_framework_source = matches!(
        lower.rsplit('.').next(),
        Some("jsx" | "tsx" | "vue" | "svelte" | "ts" | "js")
    );
    if is_framework_source && mode != PreviewSourceMode::Static {
        let label = if framework.is_empty() || framework == "unknown" {
            "this file"
        } else {
            framework
        };
        return Some(format!(
            "Showing local static backup for {label}. Connect your dev server for live runtime state and HMR."
        ));
    }

    None
}

fn file_basename(path: &str) -> &str {
    path.rsplit(['/', '\\']).next().unwrap_or(path)
}

fn is_supported_markup_path(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    matches!(
        lower.rsplit('.').next(),
        Some(
            "html" | "htm" | "jsx" | "tsx" | "vue" | "svelte" | "js" | "mjs" | "cjs" | "ts" | "css"
        )
    )
}

fn is_js_script_path(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    matches!(lower.rsplit('.').next(), Some("js" | "mjs" | "cjs" | "ts"))
}

fn is_css_path(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    matches!(lower.rsplit('.').next(), Some("css"))
}

// <~>
// Computes a 64-bit FNV-1a content digest for O(1) document cache validation across caret moves.
// <~>
fn fnv1a_64(bytes: &[u8]) -> u64 {
    // compute 64-bit FNV-1a hash over bytes (offset basis 0xcbf29ce484222325, prime 0x100000001b3)
}

fn push_live_cursor(control_port: u16, token: Option<&str>, payload_json: &str) {
    // build POST http://127.0.0.1:{control_port}/cursor with Content-Type: application/json, optional X-OI-Token header, timeout 150ms
    // call host::fetch ignoring errors so offline host never blocks caret movement
}

fn load_static_css_fallback(
    ctx: &Invocation,
    css_path: &str,
) -> Option<(String, String, Vec<(String, String)>, String)> {
    let project = ctx.project()?;

    let mut current = css_path
        .rfind(['/', '\\'])
        .map(|idx| if idx == 0 { "/" } else { &css_path[..idx] })
        .unwrap_or("");

    for _ in 0..4 {
        let index_path = join_dir_file(current, "index.html");
        if let Ok(index_src) = project.read_file(&index_path) {
            let parsed = html_cursor::parse_and_annotate(&index_src, 0, 0);
            let (doc_html_attrs, doc_body_class) =
                html_cursor::extract_document_root_meta(&index_src);
            let linked_css = collect_linked_css(ctx, &index_path, &parsed.stylesheet_hrefs);
            let mut combined_css = parsed.inline_css;
            if !linked_css.is_empty() {
                if !combined_css.is_empty() {
                    combined_css.push('\n');
                }
                combined_css.push_str(&linked_css);
            }
            return Some((
                parsed.annotated_html,
                combined_css,
                doc_html_attrs,
                doc_body_class,
            ));
        }

        if current.is_empty() || current == "/" {
            break;
        }
        current = current
            .rfind(['/', '\\'])
            .map(|idx| if idx == 0 { "/" } else { &current[..idx] })
            .unwrap_or("");
    }
    None
}

fn is_bare_tag_selector(sel: &str) -> bool {
    !sel.is_empty() && !sel.contains(['#', '.', '[', ':', ' '])
}

fn build_focus_selectors_for_tree(
    tree: &[html_cursor::TreeNode],
    active_id: Option<usize>,
) -> Vec<String> {
    let Some(target_id) = active_id else {
        return Vec::new();
    };
    let find_node = |id: usize| -> Option<&html_cursor::TreeNode> {
        tree.get(id)
            .filter(|node| node.id == id)
            .or_else(|| tree.iter().find(|node| node.id == id))
    };
    let Some(active) = find_node(target_id) else {
        return Vec::new();
    };

    let mut selectors: Vec<String> = Vec::new();
    let mut push_unique = |sel: String| {
        if !sel.is_empty() && !selectors.contains(&sel) {
            selectors.push(sel);
        }
    };

    let parent_selector = active
        .parent_id
        .and_then(&find_node)
        .and_then(|parent| parent.selector.as_deref());

    match (active.selector.as_deref(), parent_selector) {
        (Some(active_sel), Some(parent_sel)) if is_bare_tag_selector(active_sel) => {
            push_unique(format!("{parent_sel} {active_sel}"));
            push_unique(active_sel.to_string());
        }
        (Some(active_sel), Some(parent_sel)) => {
            push_unique(active_sel.to_string());
            if !active_sel.starts_with('#') {
                push_unique(format!("{parent_sel} {active_sel}"));
            }
        }
        (Some(active_sel), None) => {
            push_unique(active_sel.to_string());
        }
        (None, Some(parent_sel)) => {
            push_unique(parent_sel.to_string());
        }
        (None, None) => {
            let mut cur = active.parent_id;
            while let Some(pid) = cur {
                let Some(parent) = find_node(pid) else {
                    break;
                };
                if let Some(ref sel) = parent.selector {
                    push_unique(sel.clone());
                    break;
                }
                cur = parent.parent_id;
            }
        }
    }

    selectors
}

fn collect_js_project_css(ctx: &Invocation, js_path: &str) -> String {
    let Some(project) = ctx.project() else {
        return String::new();
    };

    let mut candidate_dirs: Vec<String> = Vec::new();
    let mut current = js_path
        .rfind(['/', '\\'])
        .map(|idx| if idx == 0 { "/" } else { &js_path[..idx] })
        .unwrap_or("");

    for _ in 0..3 {
        candidate_dirs.push(current.to_string());
        if current.is_empty() || current == "/" {
            break;
        }
        current = current
            .rfind(['/', '\\'])
            .map(|idx| if idx == 0 { "/" } else { &current[..idx] })
            .unwrap_or("");
    }

    for dir in candidate_dirs {
        let index_path = join_dir_file(&dir, "index.html");
        if let Ok(index_src) = project.read_file(&index_path) {
            let parsed = html_cursor::parse_and_annotate(&index_src, 0, 0);
            let linked_css = collect_linked_css(ctx, &index_path, &parsed.stylesheet_hrefs);
            let mut combined = parsed.inline_css;
            if !linked_css.is_empty() {
                if !combined.is_empty() {
                    combined.push('\n');
                }
                combined.push_str(&linked_css);
            }
            if !combined.trim().is_empty() {
                return combined;
            }
        }

        for css_file in ["style.css", "styles.css"] {
            let css_path = join_dir_file(&dir, css_file);
            if let Ok(css) = project.read_file(&css_path)
                && !css.trim().is_empty()
            {
                return css;
            }
        }
    }

    String::new()
}

fn join_dir_file(dir: &str, file: &str) -> String {
    if dir.is_empty() {
        file.to_string()
    } else if dir == "/" {
        format!("/{file}")
    } else {
        format!("{dir}/{file}")
    }
}

fn collect_linked_css(ctx: &Invocation, html_path: &str, hrefs: &[String]) -> String {
    let Some(project) = ctx.project() else {
        return String::new();
    };
    if hrefs.is_empty() {
        return String::new();
    }

    let parent_dir = html_path
        .rfind(['/', '\\'])
        .map(|idx| &html_path[..idx])
        .unwrap_or("");
    let mut combined = String::new();

    for href in hrefs {
        let trimmed = href.trim();
        let lower = trimmed.to_ascii_lowercase();
        if trimmed.is_empty()
            || lower.starts_with("http://")
            || lower.starts_with("https://")
            || lower.starts_with("//")
            || lower.starts_with("data:")
        {
            continue;
        }

        let resolved = resolve_relative_path(parent_dir, trimmed);
        if let Ok(css) = project.read_file(&resolved) {
            if !combined.is_empty() {
                combined.push('\n');
            }
            combined.push_str(&css);
        }
    }

    combined
}

fn resolve_relative_path(parent_dir: &str, href: &str) -> String {
    let clean_href = href.split(['?', '#']).next().unwrap_or(href);
    if clean_href.starts_with('/') {
        return clean_href.to_string();
    }
    let mut parts: Vec<&str> = parent_dir
        .split(['/', '\\'])
        .filter(|s| !s.is_empty())
        .collect();
    let leading_slash = parent_dir.starts_with('/');

    for segment in clean_href.split('/') {
        match segment {
            "" | "." => {}
            ".." => {
                parts.pop();
            }
            other => parts.push(other),
        }
    }

    if leading_slash {
        format!("/{}", parts.join("/"))
    } else {
        parts.join("/")
    }
}

register_plugin!(DivInspectorPlugin, views);

#[cfg(test)]
mod tests {
    use super::*;
    use openidea_plugin::mock::MockHost;

    #[test]
    fn caret_over_nested_div_highlights_inner_element() {
        let host = MockHost::install();
        host.open_editor(
            "/project/index.html",
            "html",
            r#"<div class="outer"><div class="inner">Hi</div></div>"#,
            &[(0, 39, 0, 39)],
        );
        let ctx = host.invocation();
        let mut plugin = DivInspectorPlugin::default();

        let event = Event::Other {
            kind: "caret-moved".to_string(),
            data: r#"{"path":"/project/index.html","line":0,"col":39,"settled":true}"#.to_string(),
        };
        plugin.handle_events(&[event], &ctx);

        let payload = plugin
            .last_payload_json
            .as_deref()
            .expect("expected cached preview payload");
        let parsed: serde_json::Value = serde_json::from_str(payload).expect("valid JSON");
        assert_eq!(parsed["activeId"], 1);
        assert_eq!(
            parsed["breadcrumb"],
            serde_json::json!(["div.outer", "div.inner"])
        );
    }

    #[test]
    fn toggle_isolate_command_flips_mode() {
        let host = MockHost::install();
        let ctx = host.invocation();
        let mut plugin = DivInspectorPlugin::default();

        assert!(!plugin.isolate_mode);
        plugin
            .run_command("toggle-isolate", &ctx, None)
            .expect("toggle-isolate should succeed");
        assert!(plugin.isolate_mode);

        plugin
            .run_command("toggle-isolate", &ctx, None)
            .expect("second toggle-isolate should succeed");
        assert!(!plugin.isolate_mode);
    }

    #[test]
    fn js_file_caret_previews_create_element_and_loads_parent_index_css() {
        let host = MockHost::install();
        host.add_file(
            "/project/web/index.html",
            r#"<!doctype html><html><head><link rel="stylesheet" href="style.css"></head><body></body></html>"#,
        );
        host.add_file("/project/web/style.css", ".card { color: red; }");
        let js_source = "function render() {\n  const card = document.createElement('div');\n  card.className = 'card';\n  card.textContent = 'Hi';\n  return card;\n}";
        host.open_editor(
            "/project/web/js/browser.js",
            "javascript",
            js_source,
            &[(2, 5, 2, 5)],
        );
        let ctx = host.invocation();
        let mut plugin = DivInspectorPlugin::default();

        let event = Event::Other {
            kind: "caret-moved".to_string(),
            data: r#"{"path":"/project/web/js/browser.js","line":2,"col":5,"settled":true}"#
                .to_string(),
        };
        plugin.handle_events(&[event], &ctx);

        let payload = plugin
            .last_payload_json
            .as_deref()
            .expect("expected cached preview payload");
        let parsed: serde_json::Value = serde_json::from_str(payload).expect("valid JSON");
        assert_eq!(parsed["supported"], true);
        assert_eq!(parsed["activeId"], 0);
        assert_eq!(parsed["breadcrumb"], serde_json::json!(["div.card"]));
        assert!(
            parsed["inlineCss"]
                .as_str()
                .unwrap_or_default()
                .contains(".card { color: red; }")
        );
    }

    #[test]
    fn split_preview_and_panel_views_handle_ready_and_refresh_messages() {
        let host = MockHost::install();
        host.open_editor(
            "/project/index.html",
            "html",
            r#"<main class="root"><section class="card">Hello</section></main>"#,
            &[(0, 42, 0, 42)],
        );
        let ctx = host.invocation();
        let mut plugin = DivInspectorPlugin::default();

        assert!(plugin.render(PREVIEW_VIEW, None, &ctx).is_ok());
        assert!(plugin.render(PANEL_VIEW, None, &ctx).is_ok());
        assert!(matches!(
            plugin.render("unknown-view", None, &ctx),
            Err(Error::NotFound(_))
        ));

        plugin
            .handle(
                PREVIEW_VIEW,
                ViewEvent::Message(r#"{"type":"ready"}"#.to_string()),
                &ctx,
            )
            .expect("preview ready should succeed");
        let preview_payload = plugin
            .last_payload_json
            .as_deref()
            .expect("expected preview snapshot");
        let parsed_preview: serde_json::Value =
            serde_json::from_str(preview_payload).expect("valid JSON");
        assert_eq!(parsed_preview["supported"], true);
        assert_eq!(parsed_preview["activeId"], 1);
        assert_eq!(
            parsed_preview["breadcrumb"],
            serde_json::json!(["main.root", "section.card"])
        );

        plugin
            .handle(
                PANEL_VIEW,
                ViewEvent::Message(r#"{"type":"refresh"}"#.to_string()),
                &ctx,
            )
            .expect("panel refresh should succeed");
        let panel_payload = plugin
            .last_payload_json
            .as_deref()
            .expect("expected panel snapshot");
        let parsed_panel: serde_json::Value =
            serde_json::from_str(panel_payload).expect("valid JSON");
        assert_eq!(parsed_panel["supported"], true);
        assert_eq!(parsed_panel["fileName"], "index.html");
        assert_eq!(parsed_panel["filePath"], "/project/index.html");
        let tree = parsed_panel["tree"]
            .as_array()
            .expect("expected tree array");
        assert_eq!(tree.len(), 2);
        assert_eq!(tree[0]["label"], "main.root");
        assert_eq!(tree[0]["parentId"], serde_json::Value::Null);
        assert_eq!(tree[0]["hasChildren"], true);
        assert_eq!(tree[1]["label"], "section.card");
        assert_eq!(tree[1]["parentId"], 0);
        assert_eq!(tree[1]["hasChildren"], false);
    }

    #[test]
    fn handle_events_coalesces_caret_burst_to_last_settled_event() {
        let host = MockHost::install();
        host.open_editor(
            "/project/index.html",
            "html",
            r#"<div class="a"><span>One</span><p class="final">Two</p></div>"#,
            &[(0, 0, 0, 0)],
        );
        let ctx = host.invocation();
        let mut plugin = DivInspectorPlugin::default();

        let events = vec![
            Event::Other {
                kind: "caret-moved".to_string(),
                data: r#"{"path":"/project/index.html","line":0,"col":22,"settled":true}"#
                    .to_string(),
            },
            Event::Other {
                kind: "caret-moved".to_string(),
                data: r#"{"path":"/project/index.html","line":0,"col":49,"settled":true}"#
                    .to_string(),
            },
            Event::Other {
                kind: "caret-moved".to_string(),
                data: r#"{"path":"/project/index.html","line":0,"col":22,"settled":false}"#
                    .to_string(),
            },
        ];
        plugin.handle_events(&events, &ctx);

        let payload = plugin
            .last_payload_json
            .as_deref()
            .expect("expected coalesced snapshot");
        let parsed: serde_json::Value = serde_json::from_str(payload).expect("valid JSON");
        assert_eq!(plugin.last_col, 49);
        assert_eq!(
            parsed["breadcrumb"],
            serde_json::json!(["div.a", "p.final"])
        );
    }

    #[test]
    fn normalize_loopback_app_url_accepts_only_loopback_http() {
        assert_eq!(
            normalize_loopback_app_url("localhost:5173/"),
            Some("http://localhost:5173".to_string())
        );
        assert_eq!(
            normalize_loopback_app_url("http://127.0.0.1:3000/app"),
            Some("http://127.0.0.1:3000/app".to_string())
        );
        assert_eq!(
            normalize_loopback_app_url("[::1]:4321"),
            Some("http://[::1]:4321".to_string())
        );
        assert_eq!(normalize_loopback_app_url("https://localhost:5173"), None);
        assert_eq!(normalize_loopback_app_url("http://example.com:5173"), None);
        assert_eq!(normalize_loopback_app_url("http://user@127.0.0.1:5173"), None);
    }

    #[test]
    fn detect_workspace_framework_identifies_react_vite_from_package_json() {
        let host = MockHost::install();
        host.add_file(
            "/project/package.json",
            r#"{"dependencies":{"react":"^19.0.0"},"devDependencies":{"vite":"^6.0.0"}}"#,
        );
        let ctx = host.invocation();
        assert_eq!(detect_workspace_framework(&ctx), "react-vite");
    }

    #[test]
    fn build_static_fallback_reason_reports_framework_and_empty_markup() {
        assert!(
            build_static_fallback_reason(
                "/project/src/App.tsx",
                "<div data-oi-id=\"0\"></div>",
                PreviewSourceMode::Auto,
                "react-vite"
            )
            .is_some_and(|msg| msg.contains("react-vite"))
        );
        assert_eq!(
            build_static_fallback_reason(
                "/project/src/App.tsx",
                "<div data-oi-id=\"0\"></div>",
                PreviewSourceMode::Static,
                "react-vite"
            ),
            None
        );
        assert!(
            build_static_fallback_reason(
                "/project/src/empty.tsx",
                "   ",
                PreviewSourceMode::Static,
                "react-vite"
            )
            .is_some()
        );
    }
}
