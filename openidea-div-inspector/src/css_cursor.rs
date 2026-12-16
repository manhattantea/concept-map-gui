use std::collections::HashSet;

use crate::html_cursor::{
    ParsedPreview, TreeNode, build_line_starts, byte_to_line_col, line_col_to_byte_with_starts,
};

pub const MAX_CSS_PARSE_BYTES: usize = 512 * 1024;

#[derive(Clone, Debug)]
pub struct ParsedCssDoc {
    pub line_starts: Vec<usize>,
    pub spans: Vec<CssRuleSpan>,
    pub tree: Vec<TreeNode>,
    pub truncated: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CssRuleSpan {
    pub id: usize,
    pub parent_id: Option<usize>,
    pub raw_selector: String,
    pub query_selectors: Vec<String>,
    pub start_byte: usize,
    pub end_byte: usize,
    pub open_line: u32,
    pub open_col: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum OpenFrameKind {
    Group,
    Style,
    Skipped,
}

#[derive(Clone, Copy, Debug)]
struct OpenFrame {
    rule_id: Option<usize>,
    kind: OpenFrameKind,
}

pub fn parse_css_document(source: &str) -> ParsedCssDoc {
    let mut scan_end = source.len().min(MAX_CSS_PARSE_BYTES);
    while scan_end > 0 && !source.is_char_boundary(scan_end) {
        scan_end -= 1;
    }
    let truncated = source.len() > scan_end;
    let scan_source = &source[..scan_end];

    let line_starts = build_line_starts(scan_source);
    let spans = scan_css_rules(scan_source, &line_starts);

    let mut parent_ids: HashSet<usize> = HashSet::new();
    for span in &spans {
        if let Some(pid) = span.parent_id {
            parent_ids.insert(pid);
        }
    }

    let mut tree = Vec::with_capacity(spans.len());
    for span in &spans {
        tree.push(TreeNode {
            id: span.id,
            parent_id: span.parent_id,
            label: span.raw_selector.clone(),
            tag: "css".to_string(),
            selector: span.query_selectors.first().cloned(),
            line: span.open_line,
            col: span.open_col,
            has_children: parent_ids.contains(&span.id),
        });
    }

    ParsedCssDoc {
        line_starts,
        spans,
        tree,
        truncated,
    }
}

pub fn resolve_css_cursor(
    doc: &ParsedCssDoc,
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (Option<usize>, Vec<String>, String, Vec<String>) {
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
        });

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
        breadcrumb.push(span.raw_selector.clone());
        cur = span.parent_id;
    }
    breadcrumb.reverse();

    let active_tag_summary = match active {
        Some(span) => format!("{} (L{})", span.raw_selector, span.open_line + 1),
        None => "No CSS rule under caret".to_string(),
    };
    let focus_selectors = active
        .map(|span| span.query_selectors.clone())
        .unwrap_or_default();

    (active_id, breadcrumb, active_tag_summary, focus_selectors)
}

pub fn parse_and_annotate_css(
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (ParsedPreview, Vec<String>) {
    let doc = parse_css_document(source);
    let (active_id, breadcrumb, active_tag_summary, focus_selectors) =
        resolve_css_cursor(&doc, source, cursor_line, cursor_col);
    let preview = ParsedPreview {
        annotated_html: String::new(),
        inline_css: source.to_string(),
        stylesheet_hrefs: Vec::new(),
        active_id,
        breadcrumb,
        active_tag_summary,
        tree: doc.tree,
    };
    (preview, focus_selectors)
}

fn scan_css_rules(source: &str, line_starts: &[usize]) -> Vec<CssRuleSpan> {
    let mut spans: Vec<CssRuleSpan> = Vec::new();
    let mut open_stack: Vec<OpenFrame> = Vec::new();
    let mut prelude = String::new();
    let mut prelude_start_byte: Option<usize> = None;

    let bytes = source.as_bytes();
    let mut index = 0usize;

    while index < bytes.len() {
        let b = bytes[index];

        if b == b'/' && bytes.get(index + 1) == Some(&b'*') {
            if let Some(rel) = source[index + 2..].find("*/") {
                index = index + 2 + rel + 2;
            } else {
                index = bytes.len();
            }
            continue;
        }

        if b == b'"' || b == b'\'' {
            let quote = b;
            index += 1;
            while index < bytes.len() {
                if bytes[index] == b'\\' && index + 1 < bytes.len() {
                    index += 2;
                    continue;
                }
                if bytes[index] == quote {
                    index += 1;
                    break;
                }
                index += 1;
            }
            continue;
        }

        let in_skipped = open_stack
            .iter()
            .any(|frame| frame.kind == OpenFrameKind::Skipped);
        let in_decl_block = open_stack
            .iter()
            .any(|frame| frame.kind == OpenFrameKind::Style);

        if b == b';' && !in_decl_block {
            prelude.clear();
            prelude_start_byte = None;
            index += 1;
            continue;
        }

        if b == b'{' {
            let trimmed = collapse_whitespace(&prelude);
            let lower = trimmed.to_ascii_lowercase();
            let parent_id = open_stack.iter().rev().find_map(|frame| frame.rule_id);

            if in_skipped
                || starts_with_at_rule(&lower, "@keyframes")
                || starts_with_at_rule(&lower, "@-webkit-keyframes")
                || starts_with_at_rule(&lower, "@font-face")
                || starts_with_at_rule(&lower, "@property")
            {
                open_stack.push(OpenFrame {
                    rule_id: None,
                    kind: OpenFrameKind::Skipped,
                });
            } else if starts_with_at_rule(&lower, "@media")
                || starts_with_at_rule(&lower, "@supports")
                || starts_with_at_rule(&lower, "@layer")
                || starts_with_at_rule(&lower, "@container")
                || starts_with_at_rule(&lower, "@scope")
            {
                let start_byte = prelude_start_byte.unwrap_or(index);
                let (open_line, open_col) = byte_to_line_col(source, line_starts, start_byte);
                let id = spans.len();
                spans.push(CssRuleSpan {
                    id,
                    parent_id,
                    raw_selector: trimmed,
                    query_selectors: Vec::new(),
                    start_byte,
                    end_byte: source.len(),
                    open_line,
                    open_col,
                });
                open_stack.push(OpenFrame {
                    rule_id: Some(id),
                    kind: OpenFrameKind::Group,
                });
            } else if !in_decl_block && !trimmed.is_empty() && !trimmed.starts_with('@') {
                let start_byte = prelude_start_byte.unwrap_or(index);
                let (open_line, open_col) = byte_to_line_col(source, line_starts, start_byte);
                let id = spans.len();
                let query_selectors = extract_query_selectors(&trimmed);
                spans.push(CssRuleSpan {
                    id,
                    parent_id,
                    raw_selector: trimmed,
                    query_selectors,
                    start_byte,
                    end_byte: source.len(),
                    open_line,
                    open_col,
                });
                open_stack.push(OpenFrame {
                    rule_id: Some(id),
                    kind: OpenFrameKind::Style,
                });
            } else {
                open_stack.push(OpenFrame {
                    rule_id: None,
                    kind: OpenFrameKind::Skipped,
                });
            }

            prelude.clear();
            prelude_start_byte = None;
            index += 1;
            continue;
        }

        if b == b'}' {
            if let Some(frame) = open_stack.pop()
                && let Some(rule_id) = frame.rule_id
            {
                spans[rule_id].end_byte = index + 1;
            }
            prelude.clear();
            prelude_start_byte = None;
            index += 1;
            continue;
        }

        if let Some(ch) = source[index..].chars().next() {
            if !in_decl_block && !in_skipped {
                if prelude_start_byte.is_none() && !ch.is_whitespace() {
                    prelude_start_byte = Some(index);
                }
                prelude.push(ch);
            }
            index += ch.len_utf8();
        } else {
            break;
        }
    }

    spans
}

fn starts_with_at_rule(lower_prelude: &str, keyword: &str) -> bool {
    if !lower_prelude.starts_with(keyword) {
        return false;
    }
    match lower_prelude.as_bytes().get(keyword.len()) {
        None => true,
        Some(next) => next.is_ascii_whitespace() || matches!(next, b'(' | b'{' | b':'),
    }
}

fn collapse_whitespace(input: &str) -> String {
    input.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub(crate) fn extract_query_selectors(raw_selector: &str) -> Vec<String> {
    let parts = split_top_level_commas(raw_selector);
    let mut specific: Vec<String> = Vec::new();
    let mut root_only: Vec<String> = Vec::new();

    for part in parts {
        let collapsed = collapse_whitespace(&part);
        let stripped = strip_pseudo_selectors(&collapsed);
        let cleaned = collapse_whitespace(&stripped);
        if cleaned.is_empty() {
            continue;
        }
        let lower = cleaned.to_ascii_lowercase();
        if matches!(lower.as_str(), ":root" | "html" | "body" | "*") {
            if !root_only.contains(&cleaned) {
                root_only.push(cleaned);
            }
        } else if !specific.contains(&cleaned) {
            specific.push(cleaned);
        }
    }

    if !specific.is_empty() {
        specific
    } else {
        root_only
    }
}

fn split_top_level_commas(input: &str) -> Vec<String> {
    let mut parts = Vec::new();
    let mut current = String::new();
    let mut paren_depth = 0usize;
    let mut bracket_depth = 0usize;
    let mut quote: Option<char> = None;
    let mut escape = false;

    for ch in input.chars() {
        if escape {
            current.push(ch);
            escape = false;
            continue;
        }
        if let Some(q) = quote {
            current.push(ch);
            if ch == '\\' {
                escape = true;
            } else if ch == q {
                quote = None;
            }
            continue;
        }
        match ch {
            '"' | '\'' => {
                quote = Some(ch);
                current.push(ch);
            }
            '(' => {
                paren_depth += 1;
                current.push(ch);
            }
            ')' => {
                paren_depth = paren_depth.saturating_sub(1);
                current.push(ch);
            }
            '[' => {
                bracket_depth += 1;
                current.push(ch);
            }
            ']' => {
                bracket_depth = bracket_depth.saturating_sub(1);
                current.push(ch);
            }
            ',' if paren_depth == 0 && bracket_depth == 0 => {
                parts.push(std::mem::take(&mut current));
            }
            _ => current.push(ch),
        }
    }
    if !current.is_empty() {
        parts.push(current);
    }
    parts
}

fn strip_pseudo_selectors(selector: &str) -> String {
    const DYNAMIC_PSEUDOS: &[&str] = &[
        ":hover",
        ":focus-visible",
        ":focus-within",
        ":focus",
        ":active",
        ":visited",
    ];

    let bytes = selector.as_bytes();
    let mut out = String::with_capacity(selector.len());
    let mut i = 0usize;

    while i < bytes.len() {
        if bytes[i] == b':' && bytes.get(i + 1) == Some(&b':') {
            // Skip pseudo-elements (e.g. ::before, ::after, ::-webkit-scrollbar)
            i += 2;
            while i < bytes.len()
                && (bytes[i].is_ascii_alphanumeric() || matches!(bytes[i], b'-' | b'_'))
            {
                i += 1;
            }
            if i < bytes.len() && bytes[i] == b'(' {
                let mut depth = 1usize;
                i += 1;
                while i < bytes.len() && depth > 0 {
                    match bytes[i] {
                        b'(' => depth += 1,
                        b')' => depth -= 1,
                        _ => {}
                    }
                    i += 1;
                }
            }
            continue;
        }

        if bytes[i] == b':' {
            let mut matched_len = None;
            for pseudo in DYNAMIC_PSEUDOS {
                let pbytes = pseudo.as_bytes();
                if let Some(slice) = bytes.get(i..i + pbytes.len())
                    && slice.eq_ignore_ascii_case(pbytes)
                {
                    let next_is_ident = bytes.get(i + pbytes.len()).is_some_and(|b| {
                        b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')
                    });
                    if !next_is_ident {
                        matched_len = Some(pbytes.len());
                        break;
                    }
                }
            }
            if let Some(len) = matched_len {
                i += len;
                continue;
            }
        }

        if let Some(ch) = selector[i..].chars().next() {
            out.push(ch);
            i += ch.len_utf8();
        } else {
            break;
        }
    }

    out
}
