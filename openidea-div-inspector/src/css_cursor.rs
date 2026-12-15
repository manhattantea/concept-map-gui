use std::collections::HashSet;

use crate::html_cursor::{
    ParsedPreview, TreeNode, build_line_starts, byte_to_line_col, line_col_to_byte,
};

#[derive(Clone, Debug, PartialEq, Eq)]
struct CssRuleSpan {
    id: usize,
    parent_id: Option<usize>,
    raw_selector: String,
    query_selectors: Vec<String>,
    start_byte: usize,
    end_byte: usize,
    open_line: u32,
    open_col: u32,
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

pub fn parse_and_annotate_css(
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (ParsedPreview, Vec<String>) {
    let line_starts = build_line_starts(source);
    let cursor_byte = line_col_to_byte(source, cursor_line, cursor_col);
    let spans = scan_css_rules(source, &line_starts);

    let active_span = spans
        .iter()
        .filter(|span| span.start_byte <= cursor_byte && cursor_byte <= span.end_byte)
        .min_by(|a, b| {
            let len_a = a.end_byte.saturating_sub(a.start_byte);
            let len_b = b.end_byte.saturating_sub(b.start_byte);
            len_a.cmp(&len_b).then_with(|| b.id.cmp(&a.id))
        });

    let mut parent_ids: HashSet<usize> = HashSet::new();
    for span in &spans {
        if let Some(pid) = span.parent_id {
            parent_ids.insert(pid);
        }
    }

    let tree: Vec<TreeNode> = spans
        .iter()
        .map(|span| TreeNode {
            id: span.id,
            parent_id: span.parent_id,
            label: span.raw_selector.clone(),
            tag: "css".to_string(),
            selector: span.query_selectors.first().cloned(),
            line: span.open_line,
            col: span.open_col,
            has_children: parent_ids.contains(&span.id),
        })
        .collect();

    let active_id = active_span.map(|span| span.id);
    let mut breadcrumb = Vec::new();
    let mut current = active_id;
    while let Some(id) = current {
        let span = &spans[id];
        breadcrumb.push(span.raw_selector.clone());
        current = span.parent_id;
    }
    breadcrumb.reverse();

    let active_tag_summary = match active_span {
        Some(span) => format!("{} (L{})", span.raw_selector, span.open_line + 1),
        None => "No CSS rule under caret".to_string(),
    };

    let focus_selectors = active_span
        .map(|span| span.query_selectors.clone())
        .unwrap_or_default();

    let preview = ParsedPreview {
        annotated_html: String::new(),
        inline_css: source.to_string(),
        stylesheet_hrefs: Vec::new(),
        active_id,
        breadcrumb,
        active_tag_summary,
        tree,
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
            let rest = &selector[i..];
            let rest_lower = rest.to_ascii_lowercase();
            if let Some(matched) = DYNAMIC_PSEUDOS.iter().find(|&&pseudo| {
                rest_lower.starts_with(pseudo)
                    && !rest_lower
                        .as_bytes()
                        .get(pseudo.len())
                        .is_some_and(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
            }) {
                i += matched.len();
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
