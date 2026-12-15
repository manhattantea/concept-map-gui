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
const BRIDGE_SETTINGS_STORAGE_KEY: &str = "div-inspector.bridge-settings";
const EMBEDDED_BRIDGE_SCRIPT: &str = include_str!("../bridge/bridge.py");

fn is_supported_view(view: &str) -> bool {
    view == PREVIEW_VIEW || view == PANEL_VIEW
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
struct BridgeSettings {
    target_port: u16,
    bridge_port: u16,
    watch_dir: String,
}

impl Default for BridgeSettings {
    fn default() -> Self {
        Self {
            target_port: 8765,
            bridge_port: 8766,
            watch_dir: "web".to_string(),
        }
    }
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct BridgeStatus {
    running: bool,
    managed: bool,
    target_port: u16,
    bridge_port: u16,
    watch_dir: String,
    error: Option<String>,
}

#[derive(Default)]
pub struct DivInspectorPlugin {
    isolate_mode: bool,
    last_path: Option<String>,
    last_line: u32,
    last_col: u32,
    last_active_tag: Option<String>,
    last_payload_json: Option<String>,
    last_bridge_cursor_json: Option<String>,
    bridge_settings: BridgeSettings,
    bridge_settings_loaded: bool,
    bridge_child: Option<host::Child>,
    bridge_error: Option<String>,
}

#[derive(Debug, Deserialize)]
struct CaretMovedPayload {
    path: String,
    line: u32,
    col: u32,
    settled: bool,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct DivInspectorConfig {
    snapshot_path: Option<String>,
    bridge_url: Option<String>,
    viewport_width: Option<u32>,
    viewport_height: Option<u32>,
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

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LiveDomSnapshot {
    #[serde(default)]
    url: String,
    #[serde(default)]
    captured_at: u64,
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
    bridge_status: BridgeStatus,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "kebab-case")]
enum WebViewMessage {
    Ready,
    Refresh,
    SelectElement { line: u32, col: u32 },
    SetIsolate { enabled: bool },
    SaveBridgeSettings {
        #[serde(rename = "targetPort")]
        target_port: u16,
        #[serde(rename = "bridgePort")]
        bridge_port: u16,
        #[serde(rename = "watchDir", default)]
        watch_dir: String,
    },
    StartBridge {
        #[serde(rename = "targetPort")]
        target_port: u16,
        #[serde(rename = "bridgePort")]
        bridge_port: u16,
        #[serde(rename = "watchDir", default)]
        watch_dir: String,
    },
    StopBridge,
    OpenBridgeBrowser,
}

impl Plugin for DivInspectorPlugin {
    fn activate(&mut self, _ctx: &Context) -> Result<(), Error> {
        let _ = host::subscribe(EventKind::CaretMoved);
        let _ = host::subscribe(EventKind::EditorFocused);
        let _ = host::subscribe(EventKind::FileSaved);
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
        }

        let mut latest: Option<PendingEventAction<'_>> = None;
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
                Event::EditorFocused(Some(path)) | Event::FileSaved(path) => {
                    latest = Some(PendingEventAction::RefreshPath(path.as_str()));
                }
                _ => {}
            }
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
                let Ok(msg) = serde_json::from_str::<WebViewMessage>(&raw) else {
                    return Ok(());
                };
                match msg {
                    WebViewMessage::Ready | WebViewMessage::Refresh => {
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
                    WebViewMessage::SaveBridgeSettings {
                        target_port,
                        bridge_port,
                        watch_dir,
                    } => {
                        self.save_bridge_settings(target_port, bridge_port, watch_dir);
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::StartBridge {
                        target_port,
                        bridge_port,
                        watch_dir,
                    } => {
                        self.save_bridge_settings(target_port, bridge_port, watch_dir);
                        self.start_managed_bridge(ctx);
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::StopBridge => {
                        self.stop_managed_bridge();
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
                    }
                    WebViewMessage::OpenBridgeBrowser => {
                        self.ensure_bridge_settings_loaded();
                        let url = format!("http://127.0.0.1:{}", self.bridge_settings.bridge_port);
                        if let Err(err) = host::open_url(&url) {
                            self.bridge_error = Some(err.to_string());
                            self.sync_from_editor(ctx, Some((self.last_line, self.last_col)), None);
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
        self.ensure_bridge_settings_loaded();
        self.poll_bridge_child();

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

        let mut live_config: Option<DivInspectorConfig> = None;
        if let Some((live, cfg)) = load_live_snapshot(ctx, &path)
            && !live.body_html.trim().is_empty()
        {
            live_config = cfg;
            live_mode = true;
            full_page = true;
            annotated_html = live.body_html;
            inline_css = live.css;
            live_url = live.url;
            live_captured_at = live.captured_at;
            if let Some(vp) = live.viewport {
                if vp.width > 0 {
                    viewport_width = vp.width;
                }
                if vp.height > 0 {
                    viewport_height = vp.height;
                }
            }
            html_attrs = live.html_attrs;
            body_class = live.body_class;
        } else if is_css
            && let Some((fallback_html, mut fallback_css, doc_html_attrs, doc_body_class)) =
                load_static_css_fallback(ctx, &path)
        {
            html_attrs = doc_html_attrs;
            body_class = doc_body_class;
            full_page = true;
            annotated_html = fallback_html;
            if !live_css_override.is_empty() {
                if !fallback_css.is_empty() {
                    fallback_css.push('\n');
                }
                fallback_css.push_str(&live_css_override);
            }
            inline_css = fallback_css;
        } else if !is_js_script_path(&path) && !is_css {
            let (doc_html_attrs, doc_body_class) =
                html_cursor::extract_document_root_meta(&doc.text);
            html_attrs = doc_html_attrs;
            body_class = doc_body_class;
            let lower = doc.text.to_ascii_lowercase();
            full_page =
                lower.contains("<html") || lower.contains("<body") || !html_attrs.is_empty();
        }

        let snapshot = PreviewSnapshot {
            file_name: file_basename(&path).to_string(),
            file_path: path.clone(),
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
            bridge_status: self.current_bridge_status(live_mode),
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_path = Some(path.clone());
            self.last_line = line;
            self.last_col = col;
            self.last_active_tag = Some(snapshot.active_tag_summary.clone());
            self.last_payload_json = Some(json.clone());
            self.post_to_views(target_view, &json);
        }

        let bridge_origin =
            resolve_bridge_origin(&snapshot.live_url, live_config.as_ref()).or_else(|| {
                self.bridge_child
                    .as_ref()
                    .map(|_| format!("http://127.0.0.1:{}", self.bridge_settings.bridge_port))
            });
        if let Some(origin) = bridge_origin {
            let cursor_payload = LiveCursorPayload {
                file_name: snapshot.file_name,
                file_path: snapshot.file_path,
                line,
                col,
                active_tag_summary: snapshot.active_tag_summary,
                focus_selectors: snapshot.focus_selectors,
                live_css_override: snapshot.live_css_override,
                isolate_mode: snapshot.isolate_mode,
            };
            if let Ok(cursor_json) = serde_json::to_string(&cursor_payload)
                && self.last_bridge_cursor_json.as_deref() != Some(cursor_json.as_str())
            {
                self.last_bridge_cursor_json = Some(cursor_json.clone());
                push_live_cursor(&origin, &cursor_json);
            }
        }
    }

    fn post_unsupported(&mut self, file_name: &str, target_view: Option<&str>) {
        let snapshot = PreviewSnapshot {
            file_name: file_name.to_string(),
            file_path: String::new(),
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
            bridge_status: self.current_bridge_status(false),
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

    fn ensure_bridge_settings_loaded(&mut self) {
        if self.bridge_settings_loaded {
            return;
        }
        self.bridge_settings_loaded = true;
        if let Ok(Some(raw)) = host::storage::get(BRIDGE_SETTINGS_STORAGE_KEY)
            && let Ok(parsed) = serde_json::from_str::<BridgeSettings>(&raw)
            && parsed.target_port > 0
            && parsed.bridge_port > 0
        {
            self.bridge_settings = parsed;
        }
    }

    fn save_bridge_settings(&mut self, target_port: u16, bridge_port: u16, watch_dir: String) {
        self.ensure_bridge_settings_loaded();
        let next_target = if target_port > 0 {
            target_port
        } else {
            self.bridge_settings.target_port
        };
        let next_bridge = if bridge_port > 0 {
            bridge_port
        } else {
            self.bridge_settings.bridge_port
        };
        self.bridge_settings = BridgeSettings {
            target_port: next_target,
            bridge_port: next_bridge,
            watch_dir: watch_dir.trim().to_string(),
        };
        if let Ok(json) = serde_json::to_string(&self.bridge_settings) {
            let _ = host::storage::set(BRIDGE_SETTINGS_STORAGE_KEY, &json);
        }
    }

    fn poll_bridge_child(&mut self) {
        let exit_error = if let Some(child) = self.bridge_child.as_ref() {
            match child.wait(0) {
                Ok(chunk) => chunk.status.map(|code| {
                    let stderr = chunk.stderr.trim();
                    if !stderr.is_empty() {
                        stderr.to_string()
                    } else {
                        format!("Bridge exited with status {code}")
                    }
                }),
                Err(err) => Some(err.to_string()),
            }
        } else {
            None
        };

        if let Some(err_msg) = exit_error {
            self.bridge_child = None;
            self.bridge_error = Some(err_msg);
        }
    }

    fn start_managed_bridge(&mut self, ctx: &Invocation) {
        self.ensure_bridge_settings_loaded();
        self.stop_managed_bridge();
        self.bridge_error = None;

        let target_port = self.bridge_settings.target_port;
        let bridge_port = self.bridge_settings.bridge_port;
        if target_port == 0 || bridge_port == 0 {
            self.bridge_error = Some("Dev port and bridge port must be between 1 and 65535.".to_string());
            return;
        }
        if target_port == bridge_port {
            self.bridge_error = Some("Dev port and bridge port must be different.".to_string());
            return;
        }

        let mut bridge_args = vec![
            "--target".to_string(),
            format!("http://127.0.0.1:{target_port}"),
            "--port".to_string(),
            bridge_port.to_string(),
        ];
        if !self.bridge_settings.watch_dir.is_empty() {
            bridge_args.push("--watch".to_string());
            bridge_args.push(self.bridge_settings.watch_dir.clone());
        }

        let project = ctx.project();
        let candidates: [(&str, &[&str]); 3] = [
            ("python", &["-u", "-"]),
            ("python3", &["-u", "-"]),
            ("py", &["-3", "-u", "-"]),
        ];

        let mut permission_denied = false;
        let mut last_spawn_error: Option<String> = None;

        for (program, prefix_args) in candidates {
            let mut cmd = host::Command::new(program);
            cmd = cmd.args(prefix_args.iter().copied());
            cmd = cmd.args(bridge_args.iter().map(String::as_str));

            match host::start(&cmd, project.as_ref()) {
                Ok(child) => {
                    if let Err(err) = child.write(EMBEDDED_BRIDGE_SCRIPT) {
                        let _ = child.kill();
                        self.bridge_error = Some(format!("Failed to stream bridge script: {err}"));
                        return;
                    }
                    let _ = child.close_stdin();

                    match child.wait(80) {
                        Ok(chunk) => {
                            if let Some(code) = chunk.status {
                                let last_line = chunk
                                    .stderr
                                    .lines()
                                    .rev()
                                    .map(str::trim)
                                    .find(|line| !line.is_empty());
                                self.bridge_error = Some(match last_line {
                                    Some(msg) => msg.to_string(),
                                    None => format!("Bridge exited with status {code}"),
                                });
                                return;
                            }
                        }
                        Err(err) => {
                            let _ = child.kill();
                            self.bridge_error = Some(err.to_string());
                            return;
                        }
                    }

                    self.bridge_child = Some(child);
                    return;
                }
                Err(Error::Denied(_)) => {
                    permission_denied = true;
                }
                Err(err) => {
                    last_spawn_error = Some(err.to_string());
                }
            }
        }

        if permission_denied {
            self.bridge_error = Some(
                "Grant process:python in OpenIDEA plugin settings (or run run-bridge.ps1)"
                    .to_string(),
            );
        } else {
            self.bridge_error = Some(
                last_spawn_error.unwrap_or_else(|| "Failed to launch Python bridge.".to_string()),
            );
        }
    }

    fn stop_managed_bridge(&mut self) {
        if let Some(child) = self.bridge_child.take() {
            let _ = child.kill();
        }
        self.bridge_error = None;
    }

    fn current_bridge_status(&self, live_mode: bool) -> BridgeStatus {
        let managed = self.bridge_child.is_some();
        let running = managed || live_mode;
        BridgeStatus {
            running,
            managed,
            target_port: self.bridge_settings.target_port,
            bridge_port: self.bridge_settings.bridge_port,
            watch_dir: self.bridge_settings.watch_dir.clone(),
            error: self.bridge_error.clone(),
        }
    }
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

fn apply_config_viewport_defaults(
    snapshot: &mut LiveDomSnapshot,
    config: Option<&DivInspectorConfig>,
) {
    if snapshot.viewport.is_none()
        && let Some(cfg) = config
        && (cfg.viewport_width.is_some() || cfg.viewport_height.is_some())
    {
        snapshot.viewport = Some(LiveViewport {
            width: cfg.viewport_width.unwrap_or(1280),
            height: cfg.viewport_height.unwrap_or(800),
        });
    }
}

fn resolve_bridge_origin(live_url: &str, config: Option<&DivInspectorConfig>) -> Option<String> {
    let candidate = config
        .and_then(|cfg| cfg.bridge_url.as_deref())
        .map(str::trim)
        .filter(|url| !url.is_empty())
        .unwrap_or_else(|| live_url.trim());

    let rest = candidate.strip_prefix("http://")?;
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    if authority.is_empty() {
        return None;
    }

    let host = if let Some(after_open) = authority.strip_prefix('[') {
        let close_idx = after_open.find(']')?;
        let after_close = &after_open[close_idx + 1..];
        if !after_close.is_empty() && !after_close.starts_with(':') {
            return None;
        }
        &authority[..close_idx + 2]
    } else {
        authority.split(':').next().unwrap_or("")
    };

    let is_loopback =
        host == "127.0.0.1" || host.eq_ignore_ascii_case("localhost") || host == "[::1]";
    if !is_loopback {
        return None;
    }

    Some(format!("http://{authority}"))
}

fn push_live_cursor(origin: &str, payload_json: &str) {
    let url = format!("{origin}/__div_inspector__/cursor");
    let mut request = HttpRequest::post(&url, payload_json.as_bytes())
        .header("Content-Type", "application/json");
    // Short timeout so an unreachable bridge or denied net capability never blocks caret events.
    request.timeout_ms = Some(150);
    let _ = host::fetch(&request);
}

fn load_live_snapshot(
    ctx: &Invocation,
    file_path: &str,
) -> Option<(LiveDomSnapshot, Option<DivInspectorConfig>)> {
    let project = ctx.project()?;

    let mut current = file_path
        .rfind(['/', '\\'])
        .map(|idx| if idx == 0 { "/" } else { &file_path[..idx] })
        .unwrap_or("");

    for _level in 0..6 {
        let config_path = join_dir_file(current, ".openidea/div-inspector.json");
        let config = project
            .read_file(&config_path)
            .ok()
            .and_then(|raw| serde_json::from_str::<DivInspectorConfig>(&raw).ok());

        if let Some(ref cfg) = config
            && let Some(ref custom_path) = cfg.snapshot_path
        {
            let resolved = resolve_relative_path(current, custom_path);
            if let Ok(raw) = project.read_file(&resolved)
                && let Ok(mut snap) = serde_json::from_str::<LiveDomSnapshot>(&raw)
            {
                apply_config_viewport_defaults(&mut snap, Some(cfg));
                return Some((snap, config));
            }
        }

        let default_path = join_dir_file(current, ".openidea/div-inspector.snapshot.json");
        if let Ok(raw) = project.read_file(&default_path)
            && let Ok(mut snap) = serde_json::from_str::<LiveDomSnapshot>(&raw)
        {
            apply_config_viewport_defaults(&mut snap, config.as_ref());
            return Some((snap, config));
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
