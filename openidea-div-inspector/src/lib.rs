mod html_cursor;
mod js_dom_cursor;
mod preview_html;

use openidea_plugin::views::{Body, Button, View, ViewEvent, Viewport, Views};
use openidea_plugin::{
    Context, Error, Event, EventKind, Invocation, Plugin, host, register_plugin,
};
use serde::{Deserialize, Serialize};

const VIEW_ID: &str = "div-preview";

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

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct PreviewSnapshot {
    file_name: String,
    annotated_html: String,
    inline_css: String,
    active_id: Option<usize>,
    breadcrumb: Vec<String>,
    active_tag_summary: String,
    isolate_mode: bool,
    supported: bool,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "kebab-case")]
enum WebViewMessage {
    Ready,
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
                let _ = host::reveal_view(VIEW_ID);
                self.sync_from_editor(ctx, None);
                Ok(None)
            }
            "toggle-isolate" => {
                self.isolate_mode = !self.isolate_mode;
                self.sync_from_editor(ctx, Some((self.last_line, self.last_col)));
                let _ = host::refresh_view(VIEW_ID);
                Ok(None)
            }
            _ => Err(Error::NotFound(format!("unknown command: {id}"))),
        }
    }

    fn handle_events(&mut self, events: &[Event], ctx: &Invocation) {
        for event in events {
            match event {
                Event::Other { kind, data } if kind == "caret-moved" => {
                    let Ok(payload) = serde_json::from_str::<CaretMovedPayload>(data) else {
                        continue;
                    };
                    if !payload.settled {
                        continue;
                    }
                    if !is_supported_markup_path(&payload.path) {
                        self.last_active_tag = None;
                        self.post_unsupported(file_basename(&payload.path));
                        continue;
                    }
                    self.last_path = Some(payload.path);
                    self.last_line = payload.line;
                    self.last_col = payload.col;
                    self.sync_from_editor(ctx, Some((payload.line, payload.col)));
                }
                Event::EditorFocused(Some(path)) | Event::FileSaved(path) => {
                    if is_supported_markup_path(path) {
                        self.sync_from_editor(ctx, None);
                    } else {
                        self.last_active_tag = None;
                        self.post_unsupported(file_basename(path));
                    }
                }
                _ => {}
            }
        }
    }
}

impl Views for DivInspectorPlugin {
    fn render(
        &mut self,
        view: &str,
        _viewport: Option<Viewport>,
        ctx: &Invocation,
    ) -> Result<View, Error> {
        if view != VIEW_ID {
            return Err(Error::NotFound(format!("unknown view: {view}")));
        }

        if ctx.editor().is_some() {
            self.sync_from_editor(ctx, None);
        }

        let isolate_label = if self.isolate_mode {
            "Show Full Page"
        } else {
            "Isolate Element"
        };

        let status_line = match (&self.last_path, &self.last_active_tag) {
            (Some(path), Some(tag)) => format!("{} — {}", file_basename(path), tag),
            _ => "Open an HTML, JSX, or JS file to inspect elements".to_string(),
        };

        Ok(View::new(Body::Html(preview_html::build_shell_html()))
            .button(Button::new("refresh", "Refresh").icon("refresh"))
            .button(Button::new("toggle-isolate", isolate_label))
            .status(&status_line))
    }

    fn handle(&mut self, view: &str, event: ViewEvent, ctx: &Invocation) -> Result<(), Error> {
        if view != VIEW_ID {
            return Ok(());
        }

        match event {
            ViewEvent::Button(id) if id == "refresh" => {
                self.sync_from_editor(ctx, None);
            }
            ViewEvent::Button(id) if id == "toggle-isolate" => {
                self.isolate_mode = !self.isolate_mode;
                self.sync_from_editor(ctx, Some((self.last_line, self.last_col)));
                let _ = host::refresh_view(VIEW_ID);
            }
            ViewEvent::Message(raw) => {
                let Ok(msg) = serde_json::from_str::<WebViewMessage>(&raw) else {
                    return Ok(());
                };
                match msg {
                    WebViewMessage::Ready => {
                        if let Some(payload) = &self.last_payload_json {
                            let _ = host::post_view_message(VIEW_ID, payload);
                        } else {
                            self.sync_from_editor(ctx, None);
                        }
                    }
                    WebViewMessage::SelectElement { line, col } => {
                        if let Some(path) = &self.last_path {
                            let _ = host::open_location(path, line, col);
                        }
                    }
                    WebViewMessage::SetIsolate { enabled } => {
                        self.isolate_mode = enabled;
                        self.sync_from_editor(ctx, Some((self.last_line, self.last_col)));
                        let _ = host::refresh_view(VIEW_ID);
                    }
                }
            }
            _ => {}
        }

        Ok(())
    }
}

impl DivInspectorPlugin {
    fn sync_from_editor(&mut self, ctx: &Invocation, caret: Option<(u32, u32)>) {
        let Some(editor) = ctx.editor() else {
            self.last_active_tag = None;
            self.post_unsupported("");
            return;
        };

        let path = editor.path();
        if !is_supported_markup_path(&path) {
            self.last_active_tag = None;
            self.post_unsupported(file_basename(&path));
            return;
        }

        let Ok(doc) = editor.document() else {
            self.last_active_tag = None;
            self.post_unsupported(file_basename(&path));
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

        // <~>
        // Routes plain JS/TS files through static DOM extraction and automatic nearby
        // stylesheet discovery, while keeping HTML/JSX/Vue/Svelte on the original parser.
        // <~>
        // if is_js_script_path(&path)
        // parse with js_dom_cursor::parse_and_annotate_js(&doc.text, line, col)
        // discover nearby project CSS via collect_js_project_css(ctx, &path) (walks up to 2 parent dirs for index.html / style.css)
        // append non-destructive preview container override (`body { overflow: auto !important; height: auto !important; display: block !important; padding: 16px !important; }`) so app-level `overflow: hidden` never clips isolated JS fragments
        // else
        let mut parsed = html_cursor::parse_and_annotate(&doc.text, line, col);
        let linked_css = collect_linked_css(ctx, &path, &parsed.stylesheet_hrefs);
        if !linked_css.is_empty() {
            if !parsed.inline_css.is_empty() {
                parsed.inline_css.push('\n');
            }
            parsed.inline_css.push_str(&linked_css);
        }

        let snapshot = PreviewSnapshot {
            file_name: file_basename(&path).to_string(),
            annotated_html: parsed.annotated_html,
            inline_css: parsed.inline_css,
            active_id: parsed.active_id,
            breadcrumb: parsed.breadcrumb,
            active_tag_summary: parsed.active_tag_summary.clone(),
            isolate_mode: self.isolate_mode,
            supported: true,
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_path = Some(path);
            self.last_line = line;
            self.last_col = col;
            self.last_active_tag = Some(parsed.active_tag_summary);
            self.last_payload_json = Some(json.clone());
            let _ = host::post_view_message(VIEW_ID, &json);
        }
    }

    fn post_unsupported(&mut self, file_name: &str) {
        let snapshot = PreviewSnapshot {
            file_name: file_name.to_string(),
            annotated_html: String::new(),
            inline_css: String::new(),
            active_id: None,
            breadcrumb: Vec::new(),
            active_tag_summary: String::new(),
            isolate_mode: self.isolate_mode,
            supported: false,
        };

        if let Ok(json) = serde_json::to_string(&snapshot) {
            self.last_payload_json = Some(json.clone());
            let _ = host::post_view_message(VIEW_ID, &json);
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

// <~>
// Distinguishes plain JS/TS modules that need static DOM reconstruction from direct
// markup files (HTML/JSX/TSX/Vue/Svelte) parsed by html_cursor.
// <~>
fn is_js_script_path(path: &str) -> bool {
    // extract lowercase file extension after last '.'
    // return true for "js", "mjs", "cjs", or "ts"; false otherwise
}

// <~>
// Discovers project CSS for JS/TS files, which have no `<link rel="stylesheet">` tags
// of their own. Checks the file's folder and up to two parent folders for `index.html`
// (loading its inline `<style>` and linked stylesheets) or fallback `style.css` / `styles.css`.
// <~>
fn collect_js_project_css(ctx: &Invocation, js_path: &str) -> String {
    // acquire ctx.project(); return empty string if unavailable
    // start from parent directory of js_path and walk up at most 2 ancestor directories (3 dirs total: current, parent, grandparent)

    let mut candidate_dirs: Vec<String> = Vec::new();
    // populate candidate_dirs by popping trailing path segments up to 2 times without escaping root

    for dir in candidate_dirs {
        // probe "{dir}/index.html" via project.read_file
        // if found
        // parse index.html via html_cursor::parse_and_annotate(&index_src, 0, 0) to extract inline_css and stylesheet_hrefs
        // load linked CSS via collect_linked_css(ctx, &index_path, &parsed.stylesheet_hrefs)
        // combine inline_css and linked_css; if non-empty, return combined CSS immediately

        // probe "{dir}/style.css" and "{dir}/styles.css" via project.read_file
        // if either exists and is non-empty, return its CSS immediately
    }

    // return empty string if no nearby stylesheet was found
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
        // verify MockHost editor on /project/web/js/browser.js extracts DOM elements and discovers /project/web/style.css via /project/web/index.html
    }
}
