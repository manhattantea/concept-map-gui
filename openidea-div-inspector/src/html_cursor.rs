use std::collections::HashSet;
use std::fmt::Write as _;

use serde::Serialize;

pub const MAX_HTML_PARSE_BYTES: usize = 512 * 1024;

#[derive(Clone, Debug)]
pub struct ParsedHtmlDoc {
    pub line_starts: Vec<usize>,
    pub spans: Vec<ElementSpan>,
    pub tree: Vec<TreeNode>,
    pub annotated_html: String,
    pub inline_css: String,
    pub stylesheet_hrefs: Vec<String>,
    pub html_attrs: Vec<(String, String)>,
    pub body_class: String,
    pub is_full_html: bool,
    pub truncated: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ElementSpan {
    pub id: usize,
    pub tag: String,
    pub id_attr: Option<String>,
    pub class_attr: Option<String>,
    pub start_byte: usize,
    pub end_byte: usize,
    pub open_line: u32,
    pub open_col: u32,
    pub parent_id: Option<usize>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TreeNode {
    pub id: usize,
    pub parent_id: Option<usize>,
    pub label: String,
    pub tag: String,
    pub selector: Option<String>,
    pub line: u32,
    pub col: u32,
    pub has_children: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ParsedPreview {
    pub annotated_html: String,
    pub inline_css: String,
    pub stylesheet_hrefs: Vec<String>,
    pub active_id: Option<usize>,
    pub breadcrumb: Vec<String>,
    pub active_tag_summary: String,
    pub tree: Vec<TreeNode>,
}

pub fn parse_html_document(source: &str, include_annotated_html: bool) -> ParsedHtmlDoc {
    let scan_end = clamp_char_boundary(source, MAX_HTML_PARSE_BYTES);
    let truncated = source.len() > scan_end;
    let scan_source = &source[..scan_end];
    let line_starts = build_line_starts(scan_source);

    let mut spans: Vec<ElementSpan> = Vec::new();
    let mut open_stack: Vec<usize> = Vec::new();
    let mut annotated_html = if include_annotated_html {
        String::with_capacity(scan_source.len() + 256)
    } else {
        String::new()
    };
    let mut inline_css = String::new();
    let mut stylesheet_hrefs: Vec<String> = Vec::new();
    let mut html_attrs: Vec<(String, String)> = Vec::new();
    let mut html_attrs_seen = false;
    let mut body_class = String::new();
    let mut body_class_seen = false;
    let mut is_full_html = false;

    let bytes = scan_source.as_bytes();
    let mut index = 0usize;

    while index < bytes.len() {
        let rest = &scan_source[index..];

        if rest.len() >= 9 && rest.as_bytes()[..9].eq_ignore_ascii_case(b"<!doctype") {
            is_full_html = true;
            let tag_end = match rest.find('>') {
                Some(rel) => index + rel + 1,
                None => bytes.len(),
            };
            if include_annotated_html {
                annotated_html.push_str(&scan_source[index..tag_end]);
            }
            index = tag_end;
            continue;
        }

        if rest.starts_with("<!--") {
            if let Some(close_rel) = rest.find("-->") {
                index += close_rel + 3;
            } else {
                index = bytes.len();
            }
            continue;
        }

        if rest.starts_with("</") {
            let name_start = index + 2;
            let mut name_end = name_start;
            while name_end < bytes.len() && is_tag_name_byte(bytes[name_end]) {
                name_end += 1;
            }
            let close_name = &scan_source[name_start..name_end];
            let tag_end = match scan_source[name_end..].find('>') {
                Some(rel) => name_end + rel + 1,
                None => bytes.len(),
            };

            if !close_name.is_empty()
                && let Some(pos) = open_stack
                    .iter()
                    .rposition(|&span_idx| spans[span_idx].tag.eq_ignore_ascii_case(close_name))
            {
                while open_stack.len() > pos {
                    if let Some(span_idx) = open_stack.pop() {
                        spans[span_idx].end_byte = tag_end;
                    }
                }
            }

            if include_annotated_html {
                annotated_html.push_str(&scan_source[index..tag_end]);
            }
            index = tag_end;
            continue;
        }

        if bytes[index] == b'<'
            && bytes
                .get(index + 1)
                .is_some_and(|b| b.is_ascii_alphabetic())
        {
            let name_start = index + 1;
            let mut name_end = name_start;
            while name_end < bytes.len() && is_tag_name_byte(bytes[name_end]) {
                name_end += 1;
            }
            let tag = &scan_source[name_start..name_end];
            let gt_idx = find_tag_close(scan_source, name_end);
            let tag_end = if gt_idx < bytes.len() {
                gt_idx + 1
            } else {
                bytes.len()
            };

            let raw_attrs = &scan_source[name_end..gt_idx];
            let trimmed_attrs = raw_attrs.trim_end();
            let is_self_closing = trimmed_attrs.ends_with('/');
            let attrs_only = if is_self_closing {
                &trimmed_attrs[..trimmed_attrs.len() - 1]
            } else {
                raw_attrs
            };

            if tag.eq_ignore_ascii_case("script") {
                if !is_self_closing {
                    index = find_closing_raw_tag(scan_source, tag_end, "</script>")
                        .map(|(_, after)| after)
                        .unwrap_or(bytes.len());
                } else {
                    index = tag_end;
                }
                continue;
            }

            if tag.eq_ignore_ascii_case("style") {
                if !is_self_closing {
                    if let Some((close_start, after)) =
                        find_closing_raw_tag(scan_source, tag_end, "</style>")
                    {
                        let body = scan_source[tag_end..close_start].trim();
                        if !body.is_empty() {
                            if !inline_css.is_empty() {
                                inline_css.push('\n');
                            }
                            inline_css.push_str(body);
                        }
                        index = after;
                    } else {
                        let body = scan_source[tag_end..].trim();
                        if !body.is_empty() {
                            if !inline_css.is_empty() {
                                inline_css.push('\n');
                            }
                            inline_css.push_str(body);
                        }
                        index = bytes.len();
                    }
                } else {
                    index = tag_end;
                }
                continue;
            }

            if tag.eq_ignore_ascii_case("html") {
                is_full_html = true;
                if !html_attrs_seen {
                    html_attrs = extract_all_attrs(attrs_only);
                    html_attrs_seen = true;
                }
            } else if tag.eq_ignore_ascii_case("body") {
                is_full_html = true;
                if !body_class_seen {
                    body_class = extract_attr(attrs_only, "class").unwrap_or_default();
                    body_class_seen = true;
                }
            } else if tag.eq_ignore_ascii_case("link") {
                let is_stylesheet = extract_attr(attrs_only, "rel").is_some_and(|rel| {
                    rel.split_whitespace()
                        .any(|tok| tok.eq_ignore_ascii_case("stylesheet"))
                });
                if is_stylesheet
                    && let Some(href) = extract_attr(attrs_only, "href")
                    && !href.trim().is_empty()
                {
                    stylesheet_hrefs.push(href);
                }
            }

            let id_attr = extract_attr(attrs_only, "id");
            let class_attr = extract_attr(attrs_only, "class")
                .or_else(|| extract_attr(attrs_only, "className"))
                .filter(|v| !v.is_empty());

            let id = spans.len();
            let (open_line, open_col) = byte_to_line_col(scan_source, &line_starts, index);
            let parent_id = open_stack.last().copied();

            spans.push(ElementSpan {
                id,
                tag: tag.to_string(),
                id_attr,
                class_attr,
                start_byte: index,
                end_byte: tag_end,
                open_line,
                open_col,
                parent_id,
            });

            if include_annotated_html {
                if gt_idx < bytes.len() {
                    if is_self_closing {
                        let slash_idx = name_end + trimmed_attrs.len() - 1;
                        annotated_html.push_str(&scan_source[index..slash_idx]);
                        let _ = write!(
                            &mut annotated_html,
                            r#" data-oi-id="{id}" data-oi-line="{open_line}" data-oi-col="{open_col}"/>"#
                        );
                    } else {
                        annotated_html.push_str(&scan_source[index..gt_idx]);
                        let _ = write!(
                            &mut annotated_html,
                            r#" data-oi-id="{id}" data-oi-line="{open_line}" data-oi-col="{open_col}">"#
                        );
                    }
                } else {
                    annotated_html.push_str(&scan_source[index..tag_end]);
                }
            }

            if !is_self_closing && !is_void_tag(tag) {
                open_stack.push(id);
            }

            index = tag_end;
            continue;
        }

        if let Some(ch) = rest.chars().next() {
            if include_annotated_html {
                annotated_html.push(ch);
            }
            index += ch.len_utf8();
        } else {
            break;
        }
    }

    for span_idx in open_stack {
        spans[span_idx].end_byte = scan_source.len();
    }

    let tree = build_tree_nodes(&spans);
    ParsedHtmlDoc {
        line_starts,
        spans,
        tree,
        annotated_html,
        inline_css,
        stylesheet_hrefs,
        html_attrs,
        body_class,
        is_full_html,
        truncated,
    }
}

pub fn resolve_html_cursor(
    doc: &ParsedHtmlDoc,
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (Option<usize>, Vec<String>, String) {
    let cursor_byte =
        line_col_to_byte_with_starts(source, &doc.line_starts, cursor_line, cursor_col);

    let active = doc
        .spans
        .iter()
        .filter(|span| span.start_byte <= cursor_byte && cursor_byte <= span.end_byte)
        .min_by_key(|span| {
            (
                span.end_byte.saturating_sub(span.start_byte),
                std::cmp::Reverse(span.id),
            )
        })
        .or_else(|| doc.spans.iter().find(|span| span.open_line == cursor_line));

    let active_id = active.map(|span| span.id);
    let mut breadcrumb = Vec::new();
    let mut cur = active_id;
    let mut guard = doc.spans.len();
    while let Some(id) = cur {
        if guard == 0 {
            break;
        }
        guard -= 1;
        let Some(span) = doc.spans.get(id) else {
            break;
        };
        breadcrumb.push(format_tag_label(span));
        cur = span.parent_id;
    }
    breadcrumb.reverse();

    let active_tag_summary = match active {
        Some(span) => format!("{} (L{})", format_tag_label(span), span.open_line + 1),
        None => "No element under caret".to_string(),
    };

    (active_id, breadcrumb, active_tag_summary)
}

pub fn parse_and_annotate(source: &str, cursor_line: u32, cursor_col: u32) -> ParsedPreview {
    let doc = parse_html_document(source, true);
    let (active_id, breadcrumb, active_tag_summary) =
        resolve_html_cursor(&doc, source, cursor_line, cursor_col);
    ParsedPreview {
        annotated_html: doc.annotated_html,
        inline_css: doc.inline_css,
        stylesheet_hrefs: doc.stylesheet_hrefs,
        active_id,
        breadcrumb,
        active_tag_summary,
        tree: doc.tree,
    }
}

pub(crate) fn build_tree_nodes(spans: &[ElementSpan]) -> Vec<TreeNode> {
    let mut parent_ids: HashSet<usize> = HashSet::new();
    for span in spans {
        if let Some(pid) = span.parent_id {
            parent_ids.insert(pid);
        }
    }

    let mut nodes = Vec::with_capacity(spans.len());
    for span in spans {
        let selector = build_selector_candidates(span).into_iter().next();
        nodes.push(TreeNode {
            id: span.id,
            parent_id: span.parent_id,
            label: format_tag_label(span),
            tag: span.tag.clone(),
            selector,
            line: span.open_line,
            col: span.open_col,
            has_children: parent_ids.contains(&span.id),
        });
    }
    nodes
}

pub(crate) fn build_selector_candidates(span: &ElementSpan) -> Vec<String> {
    let mut candidates: Vec<String> = Vec::new();
    let mut push_unique = |sel: String| {
        if !sel.is_empty() && !candidates.contains(&sel) {
            candidates.push(sel);
        }
    };

    let tag = span.tag.trim();
    let valid_tag = !tag.is_empty()
        && !tag.contains('{')
        && !tag.contains('}')
        && !tag.contains('$')
        && tag
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'));

    let static_id = span.id_attr.as_deref().map(str::trim).filter(|id| {
        !id.is_empty()
            && !id.contains('{')
            && !id.contains('}')
            && !id.contains('$')
            && id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
    });

    let static_classes: Vec<&str> = span
        .class_attr
        .as_deref()
        .map(|raw| {
            raw.split_whitespace()
                .filter(|tok| {
                    !tok.is_empty()
                        && !tok.contains('{')
                        && !tok.contains('}')
                        && !tok.contains('$')
                        && !tok.contains('?')
                        && !tok.contains(':')
                        && !tok.contains('"')
                        && !tok.contains('\'')
                        && tok
                            .bytes()
                            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
                })
                .collect()
        })
        .unwrap_or_default();

    if let Some(id) = static_id {
        push_unique(format!("#{id}"));
    }

    if !static_classes.is_empty() {
        let class_chain = format!(".{}", static_classes.join("."));
        if valid_tag {
            push_unique(format!("{tag}{class_chain}"));
        }
        push_unique(class_chain);
        if static_classes.len() > 1 && valid_tag {
            push_unique(format!("{tag}.{}", static_classes[0]));
        }
    }

    drop(push_unique);
    if candidates.is_empty() && valid_tag {
        candidates.push(tag.to_string());
    }

    candidates
}

pub(crate) fn parse_html_fragment_at_offset(
    fragment: &str,
    full_source: &str,
    line_starts: &[usize],
    base_byte: usize,
    root_parent_id: Option<usize>,
    next_id: &mut usize,
) -> (String, Vec<ElementSpan>) {
    let mut spans: Vec<ElementSpan> = Vec::new();
    let mut open_stack: Vec<(usize, usize)> = Vec::new();
    let mut annotated_html = String::with_capacity(fragment.len() + 64);

    let bytes = fragment.as_bytes();
    let mut index = 0usize;

    while index < bytes.len() {
        let rest = &fragment[index..];

        if rest.starts_with("<!--") {
            if let Some(close_rel) = rest.find("-->") {
                index += close_rel + 3;
            } else {
                index = bytes.len();
            }
            continue;
        }

        if rest.starts_with("${") {
            let expr_end = find_template_expr_end(fragment, index);
            let inner = if expr_end > index + 2 && bytes.get(expr_end - 1) == Some(&b'}') {
                &fragment[index + 2..expr_end - 1]
            } else {
                &fragment[index + 2..expr_end]
            };
            annotated_html.push('{');
            push_escaped_html_text(&mut annotated_html, inner.trim());
            annotated_html.push('}');
            index = expr_end;
            continue;
        }

        if rest.starts_with("</") {
            let name_start = index + 2;
            let mut name_end = name_start;
            while name_end < bytes.len() && is_tag_name_byte(bytes[name_end]) {
                name_end += 1;
            }
            let close_name = &fragment[name_start..name_end];
            let tag_end = match fragment[name_end..].find('>') {
                Some(rel) => name_end + rel + 1,
                None => bytes.len(),
            };

            if !close_name.is_empty()
                && let Some(pos) = open_stack.iter().rposition(|&(local_idx, _)| {
                    spans[local_idx].tag.eq_ignore_ascii_case(close_name)
                })
            {
                let abs_end = base_byte.saturating_add(tag_end);
                while open_stack.len() > pos {
                    if let Some((local_idx, _)) = open_stack.pop() {
                        spans[local_idx].end_byte = abs_end;
                    }
                }
            }

            annotated_html.push_str(&fragment[index..tag_end]);
            index = tag_end;
            continue;
        }

        if bytes[index] == b'<'
            && bytes
                .get(index + 1)
                .is_some_and(|b| b.is_ascii_alphabetic())
        {
            let name_start = index + 1;
            let mut name_end = name_start;
            while name_end < bytes.len() && is_tag_name_byte(bytes[name_end]) {
                name_end += 1;
            }
            let tag = &fragment[name_start..name_end];
            let gt_idx = find_tag_close(fragment, name_end);
            let tag_end = if gt_idx < bytes.len() {
                gt_idx + 1
            } else {
                bytes.len()
            };

            let raw_attrs = &fragment[name_end..gt_idx];
            let trimmed_attrs = raw_attrs.trim_end();
            let is_self_closing = trimmed_attrs.ends_with('/');
            let attrs_only = if is_self_closing {
                &trimmed_attrs[..trimmed_attrs.len() - 1]
            } else {
                raw_attrs
            };

            // Strip <script> and <style> blocks so fragment previews stay strictly static.
            if tag.eq_ignore_ascii_case("script") {
                if !is_self_closing {
                    index = find_closing_raw_tag(fragment, tag_end, "</script>")
                        .map(|(_, after)| after)
                        .unwrap_or(bytes.len());
                } else {
                    index = tag_end;
                }
                continue;
            }

            if tag.eq_ignore_ascii_case("style") {
                if !is_self_closing {
                    index = find_closing_raw_tag(fragment, tag_end, "</style>")
                        .map(|(_, after)| after)
                        .unwrap_or(bytes.len());
                } else {
                    index = tag_end;
                }
                continue;
            }

            let id_attr = extract_attr(attrs_only, "id").map(|v| replace_template_interps(&v));
            let class_attr = extract_attr(attrs_only, "class")
                .or_else(|| extract_attr(attrs_only, "className"))
                .map(|v| strip_template_interps(&v))
                .filter(|v| !v.is_empty());

            let id = *next_id;
            *next_id += 1;

            let abs_start = clamp_char_boundary(full_source, base_byte.saturating_add(index));
            let abs_end = base_byte.saturating_add(tag_end);
            let (open_line, open_col) = byte_to_line_col(full_source, line_starts, abs_start);
            let parent_id = open_stack.last().map(|&(_, gid)| gid).or(root_parent_id);
            let local_idx = spans.len();

            spans.push(ElementSpan {
                id,
                tag: tag.to_string(),
                id_attr,
                class_attr,
                start_byte: abs_start,
                end_byte: abs_end,
                open_line,
                open_col,
                parent_id,
            });

            let marker = format!(
                r#" data-oi-id="{id}" data-oi-line="{open_line}" data-oi-col="{open_col}""#
            );
            if gt_idx < bytes.len() {
                if is_self_closing {
                    let slash_idx = name_end + trimmed_attrs.len() - 1;
                    annotated_html.push_str(&replace_template_interps(&fragment[index..slash_idx]));
                    annotated_html.push_str(&marker);
                    annotated_html.push_str("/>");
                } else {
                    annotated_html.push_str(&replace_template_interps(&fragment[index..gt_idx]));
                    annotated_html.push_str(&marker);
                    annotated_html.push('>');
                }
            } else {
                annotated_html.push_str(&replace_template_interps(&fragment[index..tag_end]));
            }

            if !is_self_closing && !is_void_tag(tag) {
                open_stack.push((local_idx, id));
            }

            index = tag_end;
            continue;
        }

        if let Some(ch) = rest.chars().next() {
            annotated_html.push(ch);
            index += ch.len_utf8();
        } else {
            break;
        }
    }

    let fragment_abs_end = base_byte.saturating_add(fragment.len());
    for (local_idx, _) in open_stack {
        spans[local_idx].end_byte = fragment_abs_end;
    }

    (annotated_html, spans)
}

fn clamp_char_boundary(source: &str, byte_idx: usize) -> usize {
    let mut idx = byte_idx.min(source.len());
    while idx > 0 && !source.is_char_boundary(idx) {
        idx -= 1;
    }
    idx
}

fn find_template_expr_end(source: &str, start: usize) -> usize {
    let bytes = source.as_bytes();
    let mut i = start + 2;
    let mut depth = 1usize;
    let mut quote: Option<u8> = None;

    while i < bytes.len() && depth > 0 {
        let b = bytes[i];
        if let Some(q) = quote {
            if b == b'\\' && i + 1 < bytes.len() {
                i += 2;
                continue;
            }
            if b == q {
                quote = None;
            }
        } else {
            match b {
                b'\'' | b'"' | b'`' => quote = Some(b),
                b'{' => depth += 1,
                b'}' => depth -= 1,
                _ => {}
            }
        }
        i += 1;
    }

    i
}

fn replace_template_interps(input: &str) -> String {
    if !input.contains("${") {
        return input.to_string();
    }
    let bytes = input.as_bytes();
    let mut out = String::with_capacity(input.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if input[i..].starts_with("${") {
            let end = find_template_expr_end(input, i);
            let inner = if end > i + 2 && bytes.get(end - 1) == Some(&b'}') {
                &input[i + 2..end - 1]
            } else {
                &input[i + 2..end]
            };
            out.push('{');
            out.push_str(inner.trim());
            out.push('}');
            i = end;
        } else if let Some(ch) = input[i..].chars().next() {
            out.push(ch);
            i += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn strip_template_interps(input: &str) -> String {
    if !input.contains("${") {
        return input.trim().to_string();
    }
    let bytes = input.as_bytes();
    let mut out = String::with_capacity(input.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if input[i..].starts_with("${") {
            let end = find_template_expr_end(input, i);
            out.push(' ');
            i = end;
        } else if let Some(ch) = input[i..].chars().next() {
            out.push(ch);
            i += ch.len_utf8();
        } else {
            break;
        }
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn push_escaped_html_text(out: &mut String, text: &str) {
    for ch in text.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            _ => out.push(ch),
        }
    }
}

pub(crate) fn build_line_starts(source: &str) -> Vec<usize> {
    let mut starts = vec![0usize];
    for (idx, byte) in source.bytes().enumerate() {
        if byte == b'\n' {
            starts.push(idx + 1);
        }
    }
    starts
}

pub(crate) fn byte_to_line_col(source: &str, line_starts: &[usize], byte_idx: usize) -> (u32, u32) {
    let line = match line_starts.binary_search(&byte_idx) {
        Ok(i) => i,
        Err(i) => i.saturating_sub(1),
    };
    let start = line_starts[line];
    let col = source[start..byte_idx].encode_utf16().count() as u32;
    (line as u32, col)
}

pub(crate) fn line_col_to_byte_with_starts(
    source: &str,
    line_starts: &[usize],
    line: u32,
    utf16_col: u32,
) -> usize {
    let Some(&raw_offset) = line_starts.get(line as usize) else {
        return source.len();
    };
    let offset = clamp_char_boundary(source, raw_offset);
    let mut units = 0u32;
    for (rel_idx, ch) in source[offset..].char_indices() {
        if ch == '\n' || ch == '\r' || units >= utf16_col {
            return offset + rel_idx;
        }
        units += ch.len_utf16() as u32;
    }
    source.len()
}

pub(crate) fn line_col_to_byte(source: &str, line: u32, utf16_col: u32) -> usize {
    let mut current_line = 0u32;
    let mut offset = 0usize;

    for (idx, byte) in source.bytes().enumerate() {
        if current_line == line {
            offset = idx;
            break;
        }
        if byte == b'\n' {
            current_line += 1;
            offset = idx + 1;
        }
    }

    if current_line < line {
        return source.len();
    }

    let mut units = 0u32;
    for (rel_idx, ch) in source[offset..].char_indices() {
        if ch == '\n' || ch == '\r' || units >= utf16_col {
            return offset + rel_idx;
        }
        units += ch.len_utf16() as u32;
    }

    source.len()
}

fn is_tag_name_byte(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'-' | b':' | b'.')
}

fn find_tag_close(source: &str, start: usize) -> usize {
    let bytes = source.as_bytes();
    let mut i = start;
    let mut quote: Option<u8> = None;
    let mut brace_depth = 0usize;

    while i < bytes.len() {
        let b = bytes[i];
        if let Some(q) = quote {
            if b == b'\\' && i + 1 < bytes.len() {
                i += 2;
                continue;
            }
            if b == q {
                quote = None;
            }
        } else {
            match b {
                b'"' | b'\'' => quote = Some(b),
                b'{' => brace_depth += 1,
                b'}' => brace_depth = brace_depth.saturating_sub(1),
                b'>' if brace_depth == 0 => return i,
                _ => {}
            }
        }
        i += 1;
    }

    bytes.len()
}

fn find_closing_raw_tag(source: &str, from: usize, close_tag: &str) -> Option<(usize, usize)> {
    let needle = close_tag.as_bytes();
    if needle.is_empty() {
        return Some((from, from));
    }
    let haystack = source.as_bytes().get(from..)?;
    let rel = haystack
        .windows(needle.len())
        .position(|window| window.eq_ignore_ascii_case(needle))?;
    let start = from + rel;
    Some((start, start + needle.len()))
}

fn extract_attr(attrs: &str, target_name: &str) -> Option<String> {
    let bytes = attrs.as_bytes();
    let mut i = 0usize;

    while i < bytes.len() {
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= bytes.len() {
            break;
        }

        let name_start = i;
        while i < bytes.len()
            && !bytes[i].is_ascii_whitespace()
            && bytes[i] != b'='
            && bytes[i] != b'/'
        {
            i += 1;
        }
        // Advance past stray '/' inside attributes so the outer loop always makes progress.
        if i == name_start && bytes[i] == b'/' {
            i += 1;
            continue;
        }
        let name = &attrs[name_start..i];

        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }

        let mut value: Option<String> = None;
        if i < bytes.len() && bytes[i] == b'=' {
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_whitespace() {
                i += 1;
            }
            if i < bytes.len() {
                match bytes[i] {
                    b'"' | b'\'' => {
                        let q = bytes[i];
                        i += 1;
                        let val_start = i;
                        while i < bytes.len() && bytes[i] != q {
                            i += 1;
                        }
                        value = Some(attrs[val_start..i].to_string());
                        if i < bytes.len() {
                            i += 1;
                        }
                    }
                    b'{' => {
                        let brace_start = i + 1;
                        let mut depth = 1usize;
                        i += 1;
                        while i < bytes.len() && depth > 0 {
                            match bytes[i] {
                                b'{' => depth += 1,
                                b'}' => depth -= 1,
                                _ => {}
                            }
                            i += 1;
                        }
                        let raw_expr = attrs[brace_start..i.saturating_sub(1)].trim();
                        if (raw_expr.starts_with('"') && raw_expr.ends_with('"'))
                            || (raw_expr.starts_with('\'') && raw_expr.ends_with('\''))
                        {
                            if raw_expr.len() >= 2 {
                                value = Some(raw_expr[1..raw_expr.len() - 1].to_string());
                            }
                        }
                    }
                    _ => {
                        let val_start = i;
                        while i < bytes.len() && !bytes[i].is_ascii_whitespace() {
                            i += 1;
                        }
                        value = Some(attrs[val_start..i].to_string());
                    }
                }
            }
        }

        if name.eq_ignore_ascii_case(target_name) {
            return value;
        }
    }

    None
}

fn extract_all_attrs(attrs: &str) -> Vec<(String, String)> {
    let bytes = attrs.as_bytes();
    let mut i = 0usize;
    let mut out = Vec::new();

    while i < bytes.len() {
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= bytes.len() {
            break;
        }

        let name_start = i;
        while i < bytes.len()
            && !bytes[i].is_ascii_whitespace()
            && bytes[i] != b'='
            && bytes[i] != b'/'
        {
            i += 1;
        }
        if i == name_start && bytes[i] == b'/' {
            i += 1;
            continue;
        }
        let name = &attrs[name_start..i];

        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }

        let mut value: Option<String> = None;
        if i < bytes.len() && bytes[i] == b'=' {
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_whitespace() {
                i += 1;
            }
            if i < bytes.len() {
                match bytes[i] {
                    b'"' | b'\'' => {
                        let q = bytes[i];
                        i += 1;
                        let val_start = i;
                        while i < bytes.len() && bytes[i] != q {
                            i += 1;
                        }
                        value = Some(attrs[val_start..i].to_string());
                        if i < bytes.len() {
                            i += 1;
                        }
                    }
                    _ => {
                        let val_start = i;
                        while i < bytes.len() && !bytes[i].is_ascii_whitespace() && bytes[i] != b'/'
                        {
                            i += 1;
                        }
                        value = Some(attrs[val_start..i].to_string());
                    }
                }
            }
        }

        if !name.is_empty()
            && !name.to_ascii_lowercase().starts_with("data-oi-")
            && let Some(val) = value
        {
            out.push((name.to_string(), val));
        }
    }

    out
}

pub(crate) fn extract_document_root_meta(source: &str) -> (Vec<(String, String)>, String) {
    let bytes = source.as_bytes();
    let mut index = 0usize;
    let mut html_attrs: Option<Vec<(String, String)>> = None;
    let mut body_class: Option<String> = None;

    while index < bytes.len() && (html_attrs.is_none() || body_class.is_none()) {
        let rest = &source[index..];

        if rest.starts_with("<!--") {
            if let Some(close_rel) = rest.find("-->") {
                index += close_rel + 3;
            } else {
                break;
            }
            continue;
        }

        if bytes[index] == b'<'
            && bytes
                .get(index + 1)
                .is_some_and(|b| b.is_ascii_alphabetic())
        {
            let name_start = index + 1;
            let mut name_end = name_start;
            while name_end < bytes.len() && is_tag_name_byte(bytes[name_end]) {
                name_end += 1;
            }
            let tag = &source[name_start..name_end];
            let gt_idx = find_tag_close(source, name_end);
            let tag_end = if gt_idx < bytes.len() {
                gt_idx + 1
            } else {
                bytes.len()
            };
            let raw_attrs = &source[name_end..gt_idx];
            let trimmed_attrs = raw_attrs.trim_end();
            let attrs_only = trimmed_attrs.strip_suffix('/').unwrap_or(raw_attrs);

            if html_attrs.is_none() && tag.eq_ignore_ascii_case("html") {
                html_attrs = Some(extract_all_attrs(attrs_only));
            } else if body_class.is_none() && tag.eq_ignore_ascii_case("body") {
                body_class = Some(extract_attr(attrs_only, "class").unwrap_or_default());
            }

            index = tag_end;
            continue;
        }

        if let Some(ch) = rest.chars().next() {
            index += ch.len_utf8();
        } else {
            break;
        }
    }

    (
        html_attrs.unwrap_or_default(),
        body_class.unwrap_or_default(),
    )
}

pub(crate) fn is_void_tag(tag: &str) -> bool {
    matches!(
        tag.to_ascii_lowercase().as_str(),
        "area"
            | "base"
            | "br"
            | "col"
            | "embed"
            | "hr"
            | "img"
            | "input"
            | "link"
            | "meta"
            | "param"
            | "source"
            | "track"
            | "wbr"
    )
}

pub(crate) fn format_tag_label(span: &ElementSpan) -> String {
    let mut label = span.tag.clone();
    if let Some(id) = span.id_attr.as_deref().filter(|s| !s.is_empty()) {
        label.push('#');
        label.push_str(id);
    }
    if let Some(classes) = span.class_attr.as_deref() {
        for class in classes.split_whitespace().take(2) {
            label.push('.');
            label.push_str(class);
        }
    }
    label
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selects_innermost_div_and_builds_breadcrumb() {
        let html = "\
<section id=\"app\">
  <div class=\"card\">
    <div class=\"title\">Hello</div>
  </div>
</section>";
        let parsed = parse_and_annotate(html, 2, 25);
        assert_eq!(parsed.active_id, Some(2));
        assert_eq!(
            parsed.breadcrumb,
            vec!["section#app", "div.card", "div.title"]
        );
        assert_eq!(parsed.active_tag_summary, "div.title (L3)");
    }

    #[test]
    fn strips_scripts_and_extracts_linked_stylesheet() {
        let html = r#"<html><head><link rel="stylesheet" href="style.css"><script>alert(1)</script></head><body><div>Ok</div></body></html>"#;
        let parsed = parse_and_annotate(html, 0, 100);
        assert!(!parsed.annotated_html.contains("alert(1)"));
        assert!(!parsed.annotated_html.contains("<script"));
        assert_eq!(parsed.stylesheet_hrefs, vec!["style.css"]);
    }

    #[test]
    fn extract_attr_terminates_on_unquoted_slash_in_tag() {
        let html_slash_mid = r#"<div a/b class="ok">Hi</div>"#;
        let parsed_mid = parse_and_annotate(html_slash_mid, 0, 5);
        assert_eq!(parsed_mid.active_id, Some(0));
        assert_eq!(parsed_mid.breadcrumb, vec!["div.ok"]);

        let html_slash_bare = r#"<div / id="x">Hi</div>"#;
        let parsed_bare = parse_and_annotate(html_slash_bare, 0, 5);
        assert_eq!(parsed_bare.active_id, Some(0));
        assert_eq!(parsed_bare.breadcrumb, vec!["div#x"]);

        let line_starts = build_line_starts(html_slash_mid);
        let mut next_id = 0usize;
        let (_, mid_spans) = parse_html_fragment_at_offset(
            html_slash_mid,
            html_slash_mid,
            &line_starts,
            0,
            None,
            &mut next_id,
        );
        assert_eq!(mid_spans.len(), 1);
        assert_eq!(mid_spans[0].class_attr.as_deref(), Some("ok"));

        let line_starts_bare = build_line_starts(html_slash_bare);
        let mut next_id_bare = 0usize;
        let (_, bare_spans) = parse_html_fragment_at_offset(
            html_slash_bare,
            html_slash_bare,
            &line_starts_bare,
            0,
            None,
            &mut next_id_bare,
        );
        assert_eq!(bare_spans.len(), 1);
        assert_eq!(bare_spans[0].id_attr.as_deref(), Some("x"));
    }

    #[test]
    fn builds_parent_child_tree_nodes_with_folder_flags() {
        let html = "\
<section id=\"root\">
  <div class=\"card\">
    <span>Label</span>
    <img src=\"icon.png\" />
  </div>
</section>";
        let parsed = parse_and_annotate(html, 0, 0);
        assert_eq!(parsed.tree.len(), 4);

        assert_eq!(parsed.tree[0].id, 0);
        assert_eq!(parsed.tree[0].parent_id, None);
        assert_eq!(parsed.tree[0].label, "section#root");
        assert_eq!(parsed.tree[0].tag, "section");
        assert!(parsed.tree[0].has_children);
        assert_eq!((parsed.tree[0].line, parsed.tree[0].col), (0, 0));

        assert_eq!(parsed.tree[1].id, 1);
        assert_eq!(parsed.tree[1].parent_id, Some(0));
        assert_eq!(parsed.tree[1].label, "div.card");
        assert!(parsed.tree[1].has_children);
        assert_eq!((parsed.tree[1].line, parsed.tree[1].col), (1, 2));

        assert_eq!(parsed.tree[2].id, 2);
        assert_eq!(parsed.tree[2].parent_id, Some(1));
        assert_eq!(parsed.tree[2].label, "span");
        assert!(!parsed.tree[2].has_children);
        assert_eq!((parsed.tree[2].line, parsed.tree[2].col), (2, 4));

        assert_eq!(parsed.tree[3].id, 3);
        assert_eq!(parsed.tree[3].parent_id, Some(1));
        assert_eq!(parsed.tree[3].label, "img");
        assert!(!parsed.tree[3].has_children);
        assert_eq!((parsed.tree[3].line, parsed.tree[3].col), (3, 4));
    }
}
