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
// <~>
// Replaces the legacy dual-port bridge.py CLI/proxy settings with a universal
// live-host model supporting Auto (Live + Static backup), Live, and Static modes,
// workspace framework detection, CDP attachment, and instant WebSocket push wakeups.
// <~>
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
    has_hmr: bool,
    connector_child: Option<host::Child>,
    connector_ws: Option<host::WebSocket>,
    control_port: Option<u16>,
    attached_browser: bool,
    capture_seq: u64,
    live_snapshot: Option<LiveDomSnapshot>,
    host_error: Option<String>,
    permission_needed: Option<String>,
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

#[derive(Debug, Deserialize)]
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
    css: String,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct PreviewSnapshot {
    file_name: String,
    file_path: String,
    source_hint_path: String,
    active_line: u32,
    annotated_html: String,
    inline_css: String,
    live_css_override: String,
    active_id: Option<usize>,
    breadcrumb: Vec<String>,
    active_tag_summary: String,
    tree: Vec<html_cursor::TreeNode>,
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
    Refresh,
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
        // subscribe to EventKind::WebsocketReady so live DOM pushes wake the plugin immediately
        Ok(())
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

    fn handle_events(&mut self, events: &[Event], ctx: &Invocation) {
        // <~>
        // Coalesces editor caret/focus/save events alongside live connector WebSocket
        // wakeups. FileSaved notifies the connector for CSS hot-reload or vanilla page
        // reload without fighting React/Vite/Next HMR; WebSocketReady pulls the fresh
        // in-memory DOM snapshot and pushes it straight to Div Inspector.
        // <~>
        enum PendingEventAction<'a> {
            SettledCaret { path: String, line: u32, col: u32 },
            RefreshPath(&'a str),
            LiveSnapshotPush,
        }

        let mut latest: Option<PendingEventAction<'_>> = None;
        let mut saved_path: Option<&str> = None;
        for event in events {
            match event {
                Event::Other { kind, data } if kind == "caret-moved" => {
                    if let Ok(payload) = serde_json::from_str::<CaretMovedPayload>(data)
                        && payload.settled
                    {
                        latest = Some(PendingEventAction::SettledCaret {
                            path: payload.path,
                            line: payload.line,
                            col: payload.col,
                        });
                    }
                }
                Event::EditorFocused(Some(path)) => {
                    latest = Some(PendingEventAction::RefreshPath(path.as_str()));
                }
                Event::FileSaved(path) => {
                    saved_path = Some(path.as_str());
                    latest = Some(PendingEventAction::RefreshPath(path.as_str()));
                }
                // if event is Event::WebSocketReady(ready) matching self.connector_ws.id()
                    // call self.drain_connector_websocket()
                    // if new snapshot sequence arrived and latest is None
                        // set latest = Some(PendingEventAction::LiveSnapshotPush)
                _ => {}
            }
        }

        // if saved_path is Some(path) and self.control_port is Some
            // call self.notify_host_file_saved(path) so CSS hot-reloads or non-HMR pages refresh

        match latest {
            Some(PendingEventAction::SettledCaret { path, line, col }) => {
                if !is_supported_markup_path(&path) {
                    self.last_active_tag = None;
                    self.post_unsupported(file_basename(&path), None);
                } else {
                    self.last_path = Some(path);
                    self.last_line = line;
                    self.last_col = col;
                    self.sync_from_editor(ctx, Some((line, col)), None);
                }
            }
            Some(PendingEventAction::RefreshPath(path)) => {
                if is_supported_markup_path(path) {
                    self.sync_from_editor(ctx, None, None);
                } else {
                    self.last_active_tag = None;
                    self.post_unsupported(file_basename(path), None);
                }
            }
            Some(PendingEventAction::LiveSnapshotPush) => {
                // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None) so the updated DOM renders immediately
            }
            None => {}
        }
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
                // <~>
                // Routes WebView actions for the unified Live Host panel, static backup
                // mode switching, auto-detection, browser launch, and permission prompts.
                // Surfaces JSON parse errors instead of silently ignoring button clicks.
                // <~>
                let msg = match serde_json::from_str::<WebViewMessage>(&raw) {
                    Ok(parsed) => parsed,
                    Err(err) => {
                        // set self.host_error to "Ignored malformed UI message: {err}" and call sync_from_editor(ctx, None, Some(view))
                        return Ok(());
                    }
                };
                match msg {
                    WebViewMessage::Ready | WebViewMessage::Refresh => {
                        // on Ready, run workspace framework detection once if detected_framework is empty
                        // if connected to live host, pull fresh snapshot from /snapshot before syncing
                        self.sync_from_editor(ctx, None, Some(view));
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
                        // call self.save_host_settings(app_url, mode, cdp_attach_port)
                        // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
                    }
                    WebViewMessage::ConnectHost {
                        app_url,
                        mode,
                        cdp_attach_port,
                    } => {
                        // call self.save_host_settings(app_url, mode, cdp_attach_port)
                        // call self.connect_live_host(ctx)
                        // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
                    }
                    WebViewMessage::DisconnectHost => {
                        // call self.disconnect_live_host()
                        // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
                    }
                    WebViewMessage::DetectHost => {
                        // call self.detect_and_probe_host(ctx)
                        // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
                    }
                    WebViewMessage::SetPreviewMode { mode } => {
                        // update self.host_settings.mode = mode and persist to host::storage
                        // if mode is PreviewSourceMode::Static -> disconnect_live_host() so live snapshot clears cleanly
                        // call self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None)
                    }
                    WebViewMessage::OpenAppBrowser => {
                        // call self.ensure_host_settings_loaded()
                        // validate loopback http:// URL from self.host_settings.app_url and call host::open_url(&url)
                        // on error, set self.host_error and call sync_from_editor
                    }
                    WebViewMessage::OpenPermissions => {
                        // call host::open_permissions() so the user can grant process:python or net:127.0.0.1 in one click
                    }
                }
            }
            _ => {}
        }

        Ok(())
    }
}

impl DivInspectorPlugin {
    fn sync_from_editor(
        &mut self,
        ctx: &Invocation,
        caret: Option<(u32, u32)>,
        target_view: Option<&str>,
    ) {
        // <~>
        // Synchronizes the active editor document and caret into a PreviewSnapshot,
        // choosing Live Host mode when connected (unless forced to Static Backup),
        // falling back cleanly to the hardened local static parser otherwise, and
        // pushing cursor/live-CSS state to the live browser over loopback HTTP.
        // <~>
        // call self.ensure_host_settings_loaded()
        // call self.ensure_framework_detected(ctx)
        // call self.poll_connector_child()
        // call self.drain_connector_websocket()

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

        let is_css = is_css_path(&path);
        let mut live_css_override = String::new();
        let (parsed, focus_selectors) = if is_css {
            live_css_override = doc.text.clone();
            css_cursor::parse_and_annotate_css(&doc.text, line, col)
        } else if is_js_script_path(&path) {
            let mut js_parsed = js_dom_cursor::parse_and_annotate_js(&doc.text, line, col);
            let project_css = collect_js_project_css(ctx, &path);
            if !project_css.is_empty() {
                js_parsed.inline_css.push_str(&project_css);
                js_parsed.inline_css.push('\n');
            }
            // Prevent app-level overflow/height rules from clipping isolated JS fragments.
            js_parsed.inline_css.push_str(
                "body { overflow: auto !important; height: auto !important; display: block !important; padding: 16px !important; }",
            );
            let selectors = build_focus_selectors_for_tree(&js_parsed.tree, js_parsed.active_id);
            (js_parsed, selectors)
        } else {
            let mut html_parsed = html_cursor::parse_and_annotate(&doc.text, line, col);
            let linked_css = collect_linked_css(ctx, &path, &html_parsed.stylesheet_hrefs);
            if !linked_css.is_empty() {
                if !html_parsed.inline_css.is_empty() {
                    html_parsed.inline_css.push('\n');
                }
                html_parsed.inline_css.push_str(&linked_css);
            }
            let selectors =
                build_focus_selectors_for_tree(&html_parsed.tree, html_parsed.active_id);
            (html_parsed, selectors)
        };

        let mut annotated_html = parsed.annotated_html;
        let mut inline_css = parsed.inline_css;
        let mut live_mode = false;
        let mut live_url = String::new();
        let mut live_captured_at = 0u64;
        let mut viewport_width = 1280u32;
        let mut viewport_height = 800u32;
        let mut html_attrs = Vec::new();
        let mut body_class = String::new();
        let mut full_page = false;
        let mut static_fallback_reason: Option<String> = None;

        // <~> Selects live in-memory CDP snapshot when enabled and available, or falls back to static preview with a clear diagnostic reason. <~>
        // if self.host_settings.mode != PreviewSourceMode::Static and self.control_port is Some
            // if self.live_snapshot is None -> call self.fetch_live_snapshot()
        // if self.host_settings.mode != PreviewSourceMode::Static and self.live_snapshot has non-empty body_html:
            // set live_mode = true, full_page = true
            // populate annotated_html, inline_css, live_url, live_captured_at, viewport_width/height, html_attrs, body_class from self.live_snapshot
        // else:
            // if is_css and load_static_css_fallback(ctx, &path) returns Some(...)
                // populate full_page static HTML + merged CSS with live_css_override
            // else if !is_js_script_path(&path) and !is_css
                // extract_document_root_meta(&doc.text) and detect full_page
            // compute static_fallback_reason via build_static_fallback_reason(&path, &annotated_html, self.host_settings.mode, &self.detected_framework)

        // normalize source_hint_path from path (forward slashes) for [data-oi-src] matching in React/Vue/Svelte
        let source_hint_path = path.replace('\\', "/");

        let snapshot = PreviewSnapshot {
            file_name: file_basename(&path).to_string(),
            file_path: path.clone(),
            source_hint_path,
            active_line: line + 1,
            annotated_html,
            inline_css,
            live_css_override: if is_css {
                live_css_override
            } else {
                String::new()
            },
            active_id: parsed.active_id,
            breadcrumb: parsed.breadcrumb,
            active_tag_summary: parsed.active_tag_summary.clone(),
            tree: parsed.tree,
            focus_selectors,
            live_mode,
            live_url,
            live_captured_at,
            viewport_width,
            viewport_height,
            html_attrs,
            body_class,
            full_page,
            isolate_mode: self.isolate_mode,
            supported: true,
            static_fallback_reason,
            host_status: self.current_host_status(live_mode),
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_path = Some(path.clone());
            self.last_line = line;
            self.last_col = col;
            self.last_active_tag = Some(snapshot.active_tag_summary.clone());
            self.last_payload_json = Some(json.clone());
            self.post_to_views(target_view, &json);
        }

        // if self.control_port is Some(port) and self.host_settings.mode != PreviewSourceMode::Static
            // serialize LiveCursorPayload and if changed from self.last_cursor_push_json
                // POST to http://127.0.0.1:{port}/cursor with 150ms timeout (ignore errors so typing never blocks)
    }

    fn post_unsupported(&mut self, file_name: &str, target_view: Option<&str>) {
        let snapshot = PreviewSnapshot {
            file_name: file_name.to_string(),
            file_path: String::new(),
            source_hint_path: String::new(),
            active_line: 0,
            annotated_html: String::new(),
            inline_css: String::new(),
            live_css_override: String::new(),
            active_id: None,
            breadcrumb: Vec::new(),
            active_tag_summary: String::new(),
            tree: Vec::new(),
            focus_selectors: Vec::new(),
            live_mode: false,
            live_url: String::new(),
            live_captured_at: 0,
            viewport_width: 1280,
            viewport_height: 800,
            html_attrs: Vec::new(),
            body_class: String::new(),
            full_page: false,
            isolate_mode: self.isolate_mode,
            supported: false,
            static_fallback_reason: None,
            host_status: self.current_host_status(false),
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_payload_json = Some(json.clone());
            self.post_to_views(target_view, &json);
        }
    }

    fn post_to_views(&self, target_view: Option<&str>, json: &str) {
        if let Some(view) = target_view {
            let _ = host::post_view_message(view, json);
        } else {
            let _ = host::post_view_message(PREVIEW_VIEW, json);
            let _ = host::post_view_message(PANEL_VIEW, json);
        }
    }

    // <~>
    // Persists LiveHostSettings in OpenIDEA storage, detects the workspace web
    // framework from project files, and probes common loopback dev server ports
    // so users never have to run CLI bridge scripts or guess proxy ports.
    // <~>
    fn ensure_host_settings_loaded(&mut self) {
        // return early if self.host_settings_loaded is already true
        // mark self.host_settings_loaded = true
        // load HOST_SETTINGS_STORAGE_KEY from host::storage::get and parse LiveHostSettings
        // validate app_url is loopback via normalize_loopback_app_url before applying
    }

    fn save_host_settings(
        &mut self,
        app_url: String,
        mode: PreviewSourceMode,
        cdp_attach_port: Option<u16>,
    ) {
        // call self.ensure_host_settings_loaded()
        // normalize app_url via normalize_loopback_app_url; keep previous if invalid
        // filter cdp_attach_port to Some(p) when p > 0 else None
        // update self.host_settings and write JSON to host::storage::set(HOST_SETTINGS_STORAGE_KEY, ...)
    }

    fn ensure_framework_detected(&mut self, ctx: &Invocation) {
        // if !self.detected_framework.is_empty() -> return
        // call detect_workspace_framework(ctx) and store into self.detected_framework
    }

    fn detect_and_probe_host(&mut self, ctx: &Invocation) {
        // call self.ensure_host_settings_loaded()
        // clear self.host_error and self.permission_needed
        // detect workspace framework via detect_workspace_framework(ctx) and update self.detected_framework
        // build prioritized loopback port list based on framework:
            // "react-vite" | "vite" | "vue" | "svelte" -> [5173, 4173, 3000, 8080, 8765]
            // "next" | "react" -> [3000, 3001, 5173, 8080, 8765]
            // "astro" -> [4321, 3000, 5173, 8765]
            // "angular" -> [4200, 3000, 8080]
            // _ (vanilla/unknown) -> [8765, 5173, 3000, 8080, 8000, 5500]
        // for each port in prioritized list:
            // issue host::fetch(HttpRequest::get("http://127.0.0.1:{port}/")) with 150ms timeout
            // if Error::Denied(_) -> set self.permission_needed = Some("net:127.0.0.1"), set descriptive self.host_error, return
            // if Ok(resp) with status < 500 -> set self.host_settings.app_url = "http://127.0.0.1:{port}", persist settings, return
        // if no running dev server responded:
            // set self.host_error = Some("No local dev server found on common ports. Start your app or switch to Static backup.")
    }

    // <~>
    // Launches or tears down the embedded host_connector.py helper via host::start,
    // reads its dynamic loopback control port from stdout, opens a host::WebSocket
    // wakeup stream on ws://127.0.0.1:{port}/ws, and pulls in-memory DOM snapshots.
    // <~>
    fn connect_live_host(&mut self, ctx: &Invocation) {
        // call self.ensure_host_settings_loaded()
        // call self.disconnect_live_host()
        // clear self.host_error and self.permission_needed
        // validate self.host_settings.app_url via normalize_loopback_app_url; if invalid set self.host_error and return
        // build CLI args for EMBEDDED_CONNECTOR_SCRIPT: ["--app-url", app_url, "--control-port", "0", "--framework", detected_framework] plus optional ["--cdp-port", port]
        // try Python launcher candidates [("python", &["-u", "-"]), ("python3", &["-u", "-"]), ("py", &["-3", "-u", "-"])] via host::start(&cmd, project.as_ref())
            // on Error::Denied(_) -> record permission_denied = true
            // on Ok(child):
                // stream EMBEDDED_CONNECTOR_SCRIPT via child.write(...) and child.close_stdin()
                // poll child.wait(150) up to 40 iterations (6 seconds max) accumulating stdout/stderr until a newline-terminated JSON handshake {"controlPort": ...} arrives or process exits
                // if process exits early -> surface last non-empty stderr/error JSON line in self.host_error, return
                // parse controlPort, cdpPort, attached; store self.connector_child = Some(child), self.control_port = Some(control_port), self.attached_browser = attached
                // open host::WebSocket::connect(project, ws://127.0.0.1:{control_port}/ws) if project available (on Error::Denied -> record self.permission_needed = Some("net:127.0.0.1"))
                // call self.fetch_live_snapshot() once immediately so initial render populates if already captured
                // return
        // if permission_denied -> set self.permission_needed = Some("process:python") and self.host_error = Some("Grant process:python in OpenIDEA plugin permissions to start the built-in live host.")
        // else -> set self.host_error from last_spawn_error
    }

    fn disconnect_live_host(&mut self) {
        // if self.control_port is Some(port) -> send best-effort 150ms POST to http://127.0.0.1:{port}/shutdown so headless browser exits cleanly
        // drop self.connector_ws = None
        // if let Some(child) = self.connector_child.take() -> call child.kill()
        // reset self.control_port = None, self.attached_browser = false, self.capture_seq = 0, self.live_snapshot = None, self.last_cursor_push_json = None
        // clear self.host_error and self.permission_needed
    }

    fn poll_connector_child(&mut self) {
        // check self.connector_child.wait(0) without blocking
        // if child exited -> clear connector_child, connector_ws, control_port, live_snapshot, and record stderr/exit status in self.host_error
    }

    fn drain_connector_websocket(&mut self) -> bool {
        // if self.connector_ws is None -> return false
        // drain up to 32 frames from self.connector_ws.drain(32)
        // track whether any frame carries a newer snapshot sequence or status update
        // for each frame: parse JSON {"type", "seq", "framework", "hasHmr", "error"}
            // update self.detected_framework, self.has_hmr, self.capture_seq, self.host_error
        // if batch.closed -> drop self.connector_ws = None
        // if newer snapshot sequence arrived -> call self.fetch_live_snapshot() and return true
        // return false
        false
    }

    fn fetch_live_snapshot(&mut self) {
        // if self.control_port is None -> return
        // send host::fetch(HttpRequest::get("http://127.0.0.1:{port}/snapshot")) with 500ms timeout
        // on 200 OK -> parse LiveDomSnapshot JSON, update self.detected_framework / self.has_hmr if present, store self.live_snapshot = Some(snap)
        // on Error::Denied(_) -> set self.permission_needed = Some("net:127.0.0.1") and self.host_error
    }

    fn notify_host_file_saved(&self, file_path: &str) {
        // if self.control_port is None -> return
        // send best-effort 150ms POST to http://127.0.0.1:{port}/reload with JSON {"filePath": file_path}
    }

    fn current_host_status(&self, live_mode: bool) -> LiveHostStatus {
        // derive HostConnectionState:
            // if self.host_settings.mode == PreviewSourceMode::Static -> StaticBackup
            // else if self.host_error.is_some() -> Error
            // else if live_mode -> Live
            // else if self.control_port.is_some() -> Connecting
            // else if self.host_settings.mode == PreviewSourceMode::Auto -> StaticBackup
            // else -> Disconnected
        // return populated LiveHostStatus
        LiveHostStatus {
            state: HostConnectionState::StaticBackup,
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

// <~>
// Validates loopback-only app URLs, detects workspace frameworks from config files,
// and produces clear static-backup diagnostic notices when local parsing is partial.
// <~>
fn normalize_loopback_app_url(raw: &str) -> Option<String> {
    // trim raw; if missing scheme and starts with "localhost" or "127.0.0.1" or "[::1]", prepend "http://"
    // accept only http:// URLs whose host is 127.0.0.1, localhost, or [::1]
    // strip trailing slash on bare origin and return normalized URL or None
    None
}

fn detect_workspace_framework(ctx: &Invocation) -> String {
    // inspect ctx.project(); return "vanilla" if no project
    // read package.json if present and check dependencies/devDependencies in priority order:
        // "next" -> "next"
        // "nuxt" -> "vue"
        // "@sveltejs/kit" or "svelte" -> "svelte"
        // "astro" -> "astro"
        // "@angular/core" -> "angular"
        // "react" + "vite" -> "react-vite"
        // "react" -> "react"
        // "vue" -> "vue"
        // "vite" -> "vite"
    // if no package.json match, check config files (next.config.mjs/js/ts, vite.config.ts/js, svelte.config.js, astro.config.mjs, angular.json)
    // fallback to "vanilla"
    "vanilla".to_string()
}

fn build_static_fallback_reason(
    path: &str,
    annotated_html: &str,
    mode: PreviewSourceMode,
    framework: &str,
) -> Option<String> {
    // if annotated_html.trim().is_empty()
        // return Some("Static backup could not extract markup from this file. Connect a running dev server for full live rendering.")
    // if path ends with .jsx, .tsx, .vue, .svelte, .ts, or .js and mode != PreviewSourceMode::Static
        // return Some("Showing local static backup for {framework}. Connect your dev server for live runtime state and HMR.")
    // return None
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
// Removes legacy disk-file snapshot loader and dual-port bridge origin resolver
// (replaced by in-memory host_connector.py control port + WebSocket wakeups).
// <~>
fn push_live_cursor(control_port: u16, payload_json: &str) {
    // send HTTP POST to http://127.0.0.1:{control_port}/cursor with Content-Type: application/json and 150ms timeout
    // ignore errors so an offline host or denied net capability never blocks caret movement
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
    let Some(active) = tree.iter().find(|node| node.id == target_id) else {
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
        .and_then(|pid| tree.iter().find(|node| node.id == pid))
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
                let Some(parent) = tree.iter().find(|node| node.id == pid) else {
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
}
