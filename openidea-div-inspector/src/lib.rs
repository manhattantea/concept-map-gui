mod html_cursor;
mod js_dom_cursor;

use openidea_plugin::views::{View, ViewEvent, Viewport, Views};
use openidea_plugin::{
    Context, Error, Event, EventKind, Invocation, Plugin, host, register_plugin,
};
use serde::{Deserialize, Serialize};

pub const PREVIEW_VIEW: &str = "preview";
// <~>
// Matches the right-stripe tool window id in plugin.toml ("div-preview") so
// OpenIDEA reconnects existing saved Div Inspector tabs without a missing-view error.
// <~>
pub const PANEL_VIEW: &str = "div-preview";

fn is_supported_view(view: &str) -> bool {
    view == PREVIEW_VIEW || view == PANEL_VIEW
}

#[derive(Default)]
pub struct DivInspectorPlugin {
    isolate_mode: bool,
    last_path: Option<String>,
    last_line: u32,
    last_col: u32,
    last_active_tag: Option<String>,
    last_payload_json: Option<String>,
}

#[derive(Debug, Deserialize)]
struct CaretMovedPayload {
    path: String,
    line: u32,
    col: u32,
    settled: bool,
}

// <~>
// Carries the opened file's full path and DOM folder tree in every webview
// snapshot so the Div Inspector tree can detect file switches vs caret moves
// and navigate any sub-element directly.
// <~>
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct PreviewSnapshot {
    file_name: String,
    file_path: String,
    annotated_html: String,
    inline_css: String,
    active_id: Option<usize>,
    breadcrumb: Vec<String>,
    active_tag_summary: String,
    tree: Vec<html_cursor::TreeNode>,
    isolate_mode: bool,
    supported: bool,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "kebab-case")]
enum WebViewMessage {
    Ready,
    Refresh,
    SelectElement { line: u32, col: u32 },
    SetIsolate { enabled: bool },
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

        let parsed = if is_js_script_path(&path) {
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
            js_parsed
        } else {
            let mut html_parsed = html_cursor::parse_and_annotate(&doc.text, line, col);
            let linked_css = collect_linked_css(ctx, &path, &html_parsed.stylesheet_hrefs);
            if !linked_css.is_empty() {
                if !html_parsed.inline_css.is_empty() {
                    html_parsed.inline_css.push('\n');
                }
                html_parsed.inline_css.push_str(&linked_css);
            }
            html_parsed
        };

        // <~>
        // Populates file_path and the parsed element tree in the snapshot so the
        // Div Inspector webview renders the folder explorer alongside the preview.
        // <~>
        // build PreviewSnapshot with file_path: path.clone() and tree: parsed.tree
        let snapshot = PreviewSnapshot {
            file_name: file_basename(&path).to_string(),
            file_path: path.clone(),
            annotated_html: parsed.annotated_html,
            inline_css: parsed.inline_css,
            active_id: parsed.active_id,
            breadcrumb: parsed.breadcrumb,
            active_tag_summary: parsed.active_tag_summary.clone(),
            tree: parsed.tree,
            isolate_mode: self.isolate_mode,
            supported: true,
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_path = Some(path);
            self.last_line = line;
            self.last_col = col;
            self.last_active_tag = Some(parsed.active_tag_summary);
            self.last_payload_json = Some(json.clone());
            self.post_to_views(target_view, &json);
        }
    }

    fn post_unsupported(&mut self, file_name: &str, target_view: Option<&str>) {
        // include empty file_path and empty tree vector when file is unsupported
        let snapshot = PreviewSnapshot {
            file_name: file_name.to_string(),
            file_path: String::new(),
            annotated_html: String::new(),
            inline_css: String::new(),
            active_id: None,
            breadcrumb: Vec::new(),
            active_tag_summary: String::new(),
            tree: Vec::new(),
            isolate_mode: self.isolate_mode,
            supported: false,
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
}

fn file_basename(path: &str) -> &str {
    path.rsplit(['/', '\\']).next().unwrap_or(path)
}

fn is_supported_markup_path(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    matches!(
        lower.rsplit('.').next(),
        Some("html" | "htm" | "jsx" | "tsx" | "vue" | "svelte" | "js" | "mjs" | "cjs" | "ts")
    )
}

fn is_js_script_path(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    matches!(lower.rsplit('.').next(), Some("js" | "mjs" | "cjs" | "ts"))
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
        // assert parsed_panel["filePath"] equals "/project/index.html"
        // assert parsed_panel["tree"] is an array of length 2 with root main.root (hasChildren: true) and child section.card (parentId: 0)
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
