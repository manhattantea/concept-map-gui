// <~>
// Adds a 512 KiB WASM fuel guard, splits CSS parsing into cacheable document parsing plus
// fast cursor resolution, and removes per-colon lowercase String allocations in
// strip_pseudo_selectors.
// <~>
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

// <~>
// Parses CSS rule spans and builds the selector tree once per document revision (capped at
// MAX_CSS_PARSE_BYTES) so caret moves resolve in O(spans) without reparsing.
// <~>
pub fn parse_css_document(source: &str) -> ParsedCssDoc {
    // clamp scan slice to MAX_CSS_PARSE_BYTES on a UTF-8 char boundary; set truncated = source.len() > scan_source.len()
    // compute line_starts = build_line_starts(scan_source) and spans = scan_css_rules(scan_source, &line_starts)
    // build parent_ids HashSet and tree: Vec<TreeNode> (tag: "css")
    // return ParsedCssDoc
}

// <~>
// Resolves active CSS rule, breadcrumb, summary, and focus selectors from a cached ParsedCssDoc.
// <~>
pub fn resolve_css_cursor(
    doc: &ParsedCssDoc,
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (Option<usize>, Vec<String>, String, Vec<String>) {
    // compute cursor_byte via line_col_to_byte_with_starts(source, &doc.line_starts, cursor_line, cursor_col)
    // pick smallest CssRuleSpan enclosing cursor_byte (tie-break by highest id)
    // build breadcrumb along parent_id chain, active_tag_summary ("<selector> (L<line+1>)" or "No CSS rule under caret"), and focus_selectors
    // return (active_id, breadcrumb, active_tag_summary, focus_selectors)
}

pub fn parse_and_annotate_css(
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (ParsedPreview, Vec<String>) {
    // call parse_css_document(source) and resolve_css_cursor(&doc, source, cursor_line, cursor_col)
    // build and return (ParsedPreview, focus_selectors) matching existing API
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
            // <~> Matches dynamic pseudo-classes in place with ASCII case-insensitive byte slicing instead of allocating rest.to_ascii_lowercase() on every colon. <~>
            // check each pseudo in DYNAMIC_PSEUDOS:
                // verify bytes.get(i..i + pseudo.len()) matches pseudo.as_bytes() via eq_ignore_ascii_case
                // verify following byte is not ASCII alphanumeric, '-', or '_'
                // if matched -> advance i by pseudo.len() and continue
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
