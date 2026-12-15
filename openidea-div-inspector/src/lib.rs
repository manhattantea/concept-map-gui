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
        let _ = host::subscribe(EventKind::WebsocketReady);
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
                Event::WebSocketReady(ready)
                    if self
                        .connector_ws
                        .as_ref()
                        .is_some_and(|ws| ws.id() == ready.connection) =>
                {
                    if self.drain_connector_websocket() && latest.is_none() {
                        latest = Some(PendingEventAction::LiveSnapshotPush);
                    }
                }
                _ => {}
            }
        }

        if let Some(path) = saved_path
            && self.control_port.is_some()
        {
            self.notify_host_file_saved(path);
        }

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
                self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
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
                let msg = match serde_json::from_str::<WebViewMessage>(&raw) {
                    Ok(parsed) => parsed,
                    Err(err) => {
                        self.host_error = Some(format!("Ignored malformed UI message: {err}"));
                        self.sync_from_editor(ctx, None, Some(view));
                        return Ok(());
                    }
                };
                match msg {
                    WebViewMessage::Ready | WebViewMessage::Refresh => {
                        if matches!(msg, WebViewMessage::Ready) && self.detected_framework.is_empty()
                        {
                            self.ensure_framework_detected(ctx);
                        }
                        if self.control_port.is_some() {
                            self.fetch_live_snapshot();
                        }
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

        if self.host_settings.mode != PreviewSourceMode::Static && self.control_port.is_some() {
            if self.live_snapshot.is_none() {
                self.fetch_live_snapshot();
            }
        }

        if self.host_settings.mode != PreviewSourceMode::Static
            && let Some(snap) = self.live_snapshot.as_ref()
            && !snap.body_html.trim().is_empty()
        {
            live_mode = true;
            full_page = true;
            annotated_html = snap.body_html.clone();
            inline_css = snap.css.clone();
            live_url = snap.url.clone();
            live_captured_at = snap.captured_at;
            if let Some(ref vp) = snap.viewport {
                if vp.width > 0 {
                    viewport_width = vp.width;
                }
                if vp.height > 0 {
                    viewport_height = vp.height;
                }
            }
            html_attrs = snap.html_attrs.clone();
            body_class = snap.body_class.clone();
        } else {
            if is_css {
                if let Some((fallback_html, fallback_css, doc_html_attrs, doc_body_class)) =
                    load_static_css_fallback(ctx, &path)
                {
                    annotated_html = fallback_html;
                    inline_css = fallback_css;
                    html_attrs = doc_html_attrs;
                    body_class = doc_body_class;
                    full_page = true;
                }
            } else if !is_js_script_path(&path) {
                let (doc_html_attrs, doc_body_class) =
                    html_cursor::extract_document_root_meta(&doc.text);
                html_attrs = doc_html_attrs;
                body_class = doc_body_class;
                full_page = is_full_html_document(&doc.text);
            }
            static_fallback_reason = build_static_fallback_reason(
                &path,
                &annotated_html,
                self.host_settings.mode,
                &self.detected_framework,
            );
        }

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

        if let Some(port) = self.control_port
            && self.host_settings.mode != PreviewSourceMode::Static
        {
            let cursor_payload = LiveCursorPayload {
                file_name: snapshot.file_name,
                file_path: snapshot.file_path,
                line,
                col,
                active_tag_summary: snapshot.active_tag_summary,
                focus_selectors: snapshot.focus_selectors,
                live_css_override: snapshot.live_css_override,
                isolate_mode: self.isolate_mode,
            };
            if let Ok(cursor_json) = serde_json::to_string(&cursor_payload)
                && self.last_cursor_push_json.as_deref() != Some(cursor_json.as_str())
            {
                self.last_cursor_push_json = Some(cursor_json.clone());
                push_live_cursor(port, &cursor_json);
            }
        }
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

    fn ensure_framework_detected(&mut self, ctx: &Invocation) {
        if !self.detected_framework.is_empty() {
            return;
        }
        self.detected_framework = detect_workspace_framework(ctx);
    }

    fn detect_and_probe_host(&mut self, ctx: &Invocation) {
        self.ensure_host_settings_loaded();
        self.host_error = None;
        self.permission_needed = None;
        self.detected_framework = detect_workspace_framework(ctx);

        let ports: &[u16] = match self.detected_framework.as_str() {
            "react-vite" | "vite" | "vue" | "svelte" => &[5173, 4173, 3000, 8080, 8765],
            "next" | "react" => &[3000, 3001, 5173, 8080, 8765],
            "astro" => &[4321, 3000, 5173, 8765],
            "angular" => &[4200, 3000, 8080],
            _ => &[8765, 5173, 3000, 8080, 8000, 5500],
        };

        for &port in ports {
            let url = format!("http://127.0.0.1:{port}/");
            let mut req = HttpRequest::get(&url);
            req.timeout_ms = Some(150);
            match host::fetch(&req) {
                Ok(resp) if resp.status < 500 => {
                    self.host_settings.app_url = format!("http://127.0.0.1:{port}");
                    self.persist_host_settings();
                    return;
                }
                Err(Error::Denied(_)) => {
                    self.permission_needed = Some("net:127.0.0.1".to_string());
                    self.host_error = Some(
                        "Grant net:127.0.0.1 in OpenIDEA plugin permissions to probe local dev servers."
                            .to_string(),
                    );
                    return;
                }
                _ => {}
            }
        }

        self.host_error = Some(
            "No local dev server found on common ports. Start your app or switch to Static backup."
                .to_string(),
        );
    }

    fn connect_live_host(&mut self, ctx: &Invocation) {
        #[derive(Deserialize)]
        #[serde(rename_all = "camelCase")]
        struct ConnectorHandshake {
            control_port: u16,
            #[serde(default)]
            attached: bool,
        }

        self.ensure_host_settings_loaded();
        self.ensure_framework_detected(ctx);
        self.disconnect_live_host();
        self.host_error = None;
        self.permission_needed = None;

        let Some(app_url) = normalize_loopback_app_url(&self.host_settings.app_url) else {
            self.host_error = Some(
                "App URL must be a local http://127.0.0.1 or http://localhost address.".to_string(),
            );
            return;
        };
        self.host_settings.app_url = app_url.clone();

        let _task = host::begin_task("Connecting Div Inspector live host...", false);
        let project = ctx.project().or_else(host::invoking_project);
        let framework_hint = if self.detected_framework.is_empty() {
            "unknown"
        } else {
            self.detected_framework.as_str()
        };

        let mut script_args: Vec<String> = vec![
            "--app-url".to_string(),
            app_url,
            "--control-port".to_string(),
            "0".to_string(),
            "--framework".to_string(),
            framework_hint.to_string(),
        ];
        if let Some(cdp_port) = self.host_settings.cdp_attach_port.filter(|&p| p > 0) {
            script_args.push("--cdp-port".to_string());
            script_args.push(cdp_port.to_string());
        }

        let candidates: [(&str, &[&str]); 3] = [
            ("python", &["-u", "-"]),
            ("python3", &["-u", "-"]),
            ("py", &["-3", "-u", "-"]),
        ];

        let mut permission_denied = false;
        let mut last_spawn_error: Option<String> = None;

        for (program, prefix_args) in candidates {
            let cmd = host::Command::new(program)
                .args(prefix_args.iter().copied())
                .args(script_args.iter().map(String::as_str));

            match host::start(&cmd, project.as_ref()) {
                Err(Error::Denied(_)) => {
                    permission_denied = true;
                }
                Err(err) => {
                    last_spawn_error = Some(format!("Failed to start {program}: {err}"));
                }
                Ok(child) => {
                    if let Err(err) = child.write(EMBEDDED_CONNECTOR_SCRIPT) {
                        let _ = child.kill();
                        self.host_error = Some(format!("Failed to send live host script: {err}"));
                        return;
                    }
                    let _ = child.close_stdin();

                    let mut stdout_buf = String::new();
                    let mut stderr_buf = String::new();
                    let mut handshake: Option<ConnectorHandshake> = None;

                    for _ in 0..40 {
                        match child.wait(150) {
                            Ok(chunk) => {
                                stdout_buf.push_str(&chunk.stdout);
                                stderr_buf.push_str(&chunk.stderr);

                                if let Some(newline_idx) = stdout_buf.find('\n') {
                                    for line in stdout_buf[..newline_idx].lines() {
                                        let trimmed = line.trim();
                                        if let Ok(parsed) =
                                            serde_json::from_str::<ConnectorHandshake>(trimmed)
                                            && parsed.control_port > 0
                                        {
                                            handshake = Some(parsed);
                                            break;
                                        }
                                    }
                                    if handshake.is_some() {
                                        break;
                                    }
                                }

                                if let Some(code) = chunk.status {
                                    self.host_error = Some(extract_connector_error(
                                        &stderr_buf,
                                        format!("Live host connector exited with code {code}."),
                                    ));
                                    return;
                                }
                            }
                            Err(err) => {
                                let _ = child.kill();
                                self.host_error =
                                    Some(format!("Live host connector error: {err}"));
                                return;
                            }
                        }
                    }

                    let Some(ready) = handshake else {
                        let _ = child.kill();
                        self.host_error = Some(extract_connector_error(
                            &stderr_buf,
                            "Timed out waiting for live host browser connection.".to_string(),
                        ));
                        return;
                    };

                    self.connector_child = Some(child);
                    self.control_port = Some(ready.control_port);
                    self.attached_browser = ready.attached;

                    if let Some(ref proj) = project {
                        let ws_req = host::WebSocketRequest {
                            url: format!("ws://127.0.0.1:{}/ws", ready.control_port),
                            ..Default::default()
                        };
                        match host::WebSocket::connect(proj, &ws_req) {
                            Ok(ws) => {
                                self.connector_ws = Some(ws);
                            }
                            Err(Error::Denied(_)) => {
                                self.permission_needed = Some("net:127.0.0.1".to_string());
                                self.host_error = Some(
                                    "Grant net:127.0.0.1 in OpenIDEA plugin permissions for live DOM push updates."
                                        .to_string(),
                                );
                            }
                            Err(_) => {}
                        }
                    }

                    self.fetch_live_snapshot();
                    return;
                }
            }
        }

        if permission_denied {
            self.permission_needed = Some("process:python".to_string());
            self.host_error = Some(
                "Grant process:python in OpenIDEA plugin permissions to start the built-in live host."
                    .to_string(),
            );
        } else {
            self.host_error = Some(last_spawn_error.unwrap_or_else(|| {
                "Unable to launch Python (python/python3/py) for the built-in live host."
                    .to_string()
            }));
        }
    }

    fn disconnect_live_host(&mut self) {
        if let Some(port) = self.control_port {
            let mut req = HttpRequest::post(&format!("http://127.0.0.1:{port}/shutdown"), Vec::new());
            req.timeout_ms = Some(150);
            let _ = host::fetch(&req);
        }
        self.connector_ws = None;
        if let Some(child) = self.connector_child.take() {
            let _ = child.kill();
        }
        self.control_port = None;
        self.attached_browser = false;
        self.capture_seq = 0;
        self.live_snapshot = None;
        self.last_cursor_push_json = None;
        self.host_error = None;
        self.permission_needed = None;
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
            self.attached_browser = false;
            self.live_snapshot = None;
            self.host_error = Some(extract_connector_error(
                &stderr,
                format!("Live host connector exited unexpectedly (code {code})."),
            ));
        }
    }

    fn drain_connector_websocket(&mut self) -> bool {
        #[derive(Deserialize)]
        #[serde(rename_all = "camelCase")]
        struct ConnectorWakeup {
            #[serde(rename = "type", default)]
            kind: String,
            #[serde(default)]
            seq: u64,
            #[serde(default)]
            framework: String,
            #[serde(default)]
            has_hmr: Option<bool>,
            #[serde(default)]
            error: String,
        }

        let Some(ws) = self.connector_ws.as_ref() else {
            return false;
        };
        let Ok(batch) = ws.drain(32) else {
            return false;
        };

        let mut newer_snapshot = false;
        for raw in batch.messages {
            let Ok(text) = String::from_utf8(raw) else {
                continue;
            };
            let Ok(msg) = serde_json::from_str::<ConnectorWakeup>(&text) else {
                continue;
            };
            if !msg.framework.trim().is_empty() {
                self.detected_framework = msg.framework.trim().to_string();
            }
            if let Some(hmr) = msg.has_hmr {
                self.has_hmr = hmr;
            }
            if msg.kind == "snapshot" {
                self.host_error = None;
                if msg.seq > self.capture_seq {
                    self.capture_seq = msg.seq;
                    newer_snapshot = true;
                }
            } else if !msg.error.trim().is_empty() {
                self.host_error = Some(msg.error.trim().to_string());
            }
        }

        if batch.closed {
            self.connector_ws = None;
        }
        if newer_snapshot {
            self.fetch_live_snapshot();
            return true;
        }
        false
    }

    fn fetch_live_snapshot(&mut self) {
        let Some(port) = self.control_port else {
            return;
        };
        let mut req = HttpRequest::get(&format!("http://127.0.0.1:{port}/snapshot"));
        req.timeout_ms = Some(500);
        match host::fetch(&req) {
            Ok(resp) if resp.status == 200 => {
                if let Ok(snap) = serde_json::from_slice::<LiveDomSnapshot>(&resp.body) {
                    if !snap.framework.trim().is_empty() {
                        self.detected_framework = snap.framework.trim().to_string();
                    }
                    self.has_hmr = snap.has_hmr;
                    self.live_snapshot = Some(snap);
                    self.host_error = None;
                }
            }
            Err(Error::Denied(_)) => {
                self.permission_needed = Some("net:127.0.0.1".to_string());
                self.host_error = Some(
                    "Grant net:127.0.0.1 in OpenIDEA plugin permissions to read live DOM snapshots."
                        .to_string(),
                );
            }
            _ => {}
        }
    }

    fn notify_host_file_saved(&self, file_path: &str) {
        let Some(port) = self.control_port else {
            return;
        };
        let body = serde_json::json!({ "filePath": file_path }).to_string();
        let mut req = HttpRequest::post(
            &format!("http://127.0.0.1:{port}/reload"),
            body.into_bytes(),
        )
        .header("Content-Type", "application/json");
        req.timeout_ms = Some(150);
        let _ = host::fetch(&req);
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

fn push_live_cursor(control_port: u16, payload_json: &str) {
    let mut req = HttpRequest::post(
        &format!("http://127.0.0.1:{control_port}/cursor"),
        payload_json.as_bytes().to_vec(),
    )
    .header("Content-Type", "application/json");
    req.timeout_ms = Some(150);
    // Ignore errors so an offline host or denied net capability never blocks caret movement.
    let _ = host::fetch(&req);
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
