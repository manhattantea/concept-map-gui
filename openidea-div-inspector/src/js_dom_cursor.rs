use std::collections::HashMap;

use crate::html_cursor::{
    ElementSpan, ParsedPreview, TreeNode, build_line_starts, build_tree_nodes, byte_to_line_col,
    format_tag_label, is_void_tag, line_col_to_byte_with_starts, parse_html_fragment_at_offset,
};

// Bounds static JS extraction so large data modules do not exhaust OpenIDEA's 5B WASM fuel budget.
const MAX_JS_WHOLE_FILE_BYTES: usize = 128 * 1024;
const MAX_JS_WINDOW_HALF_BYTES: usize = 32 * 1024;
const MAX_JS_NODES: usize = 256;
const MAX_STANDALONE_FRAGMENTS: usize = 64;

#[derive(Clone, Debug)]
pub struct ParsedJsDoc {
    pub line_starts: Vec<usize>,
    pub spans: Vec<ElementSpan>,
    pub tree: Vec<TreeNode>,
    pub annotated_html: String,
    pub node_count: usize,
    pub node_ref_bytes: Vec<(usize, Vec<(usize, usize)>)>,
    pub window_start: usize,
    pub window_end: usize,
    pub is_whole_file: bool,
}

#[derive(Clone, Debug)]
struct JsNode {
    id: usize,
    #[allow(dead_code)]
    var_name: Option<String>,
    tag: String,
    id_attr: Option<String>,
    classes: Vec<String>,
    attrs: Vec<(String, String)>,
    text_parts: Vec<String>,
    inner_html_fragments: Vec<(String, usize)>,
    start_byte: usize,
    end_byte: usize,
    open_line: u32,
    open_col: u32,
    children: Vec<usize>,
    parent_id: Option<usize>,
    ref_bytes: Vec<(usize, usize)>,
}

#[derive(Clone, Copy, Debug)]
struct JsStatement {
    start_byte: usize,
    end_byte: usize,
}

#[derive(Clone, Debug)]
struct StandaloneFragment {
    raw_html: String,
    source_byte: usize,
}

#[derive(Default)]
struct JsParseState {
    nodes: Vec<JsNode>,
    var_to_node: HashMap<String, usize>,
    standalone_fragments: Vec<StandaloneFragment>,
}

pub fn parse_js_document(source: &str, cursor_line: u32, cursor_col: u32) -> ParsedJsDoc {
    let line_starts = build_line_starts(source);
    let cursor_byte = line_col_to_byte_with_starts(source, &line_starts, cursor_line, cursor_col);

    let (state, window_start, window_end, is_whole_file) = if source.len() <= MAX_JS_WHOLE_FILE_BYTES
    {
        (
            extract_from_all_scopes(source, &line_starts),
            0,
            source.len(),
            true,
        )
    } else {
        let (raw_start, raw_end) = find_enclosing_scope(source, cursor_byte);
        let win_start = clamp_char_boundary(
            source,
            raw_start.max(cursor_byte.saturating_sub(MAX_JS_WINDOW_HALF_BYTES)),
        );
        let win_end = clamp_char_boundary(
            source,
            raw_end.min(cursor_byte.saturating_add(MAX_JS_WINDOW_HALF_BYTES)),
        );
        let state = if win_start < win_end {
            extract_from_scope(source, &line_starts, win_start, win_end)
        } else {
            JsParseState::default()
        };
        (state, win_start, win_end, false)
    };

    if state.nodes.is_empty() && state.standalone_fragments.is_empty() {
        return ParsedJsDoc {
            line_starts,
            spans: Vec::new(),
            tree: Vec::new(),
            annotated_html: String::new(),
            node_count: 0,
            node_ref_bytes: Vec::new(),
            window_start,
            window_end,
            is_whole_file,
        };
    }

    let (annotated_html, spans) = serialize_js_preview(source, &line_starts, &state);
    let node_count = state.nodes.len();
    let node_ref_bytes = state
        .nodes
        .into_iter()
        .map(|node| (node.id, node.ref_bytes))
        .collect();
    let tree = build_tree_nodes(&spans);

    ParsedJsDoc {
        line_starts,
        spans,
        tree,
        annotated_html,
        node_count,
        node_ref_bytes,
        window_start,
        window_end,
        is_whole_file,
    }
}

pub fn js_doc_covers_cursor(
    doc: &ParsedJsDoc,
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> bool {
    if doc.is_whole_file {
        return true;
    }
    let cursor_byte =
        line_col_to_byte_with_starts(source, &doc.line_starts, cursor_line, cursor_col);
    cursor_byte >= doc.window_start && cursor_byte <= doc.window_end
}

pub fn resolve_js_cursor(
    doc: &ParsedJsDoc,
    source: &str,
    cursor_line: u32,
    cursor_col: u32,
) -> (Option<usize>, Vec<String>, String) {
    if doc.spans.is_empty() {
        return (
            None,
            Vec::new(),
            "No DOM elements found in this JS file".to_string(),
        );
    }

    let cursor_byte =
        line_col_to_byte_with_starts(source, &doc.line_starts, cursor_line, cursor_col);

    let find_span = |id: usize| -> Option<&ElementSpan> {
        doc.spans
            .get(id)
            .filter(|span| span.id == id)
            .or_else(|| doc.spans.iter().find(|span| span.id == id))
    };

    let active = doc
        .spans
        .iter()
        .skip(doc.node_count)
        .filter(|span| span.start_byte <= cursor_byte && cursor_byte <= span.end_byte)
        .min_by_key(|span| {
            (
                span.end_byte.saturating_sub(span.start_byte),
                std::cmp::Reverse(span.id),
            )
        })
        .or_else(|| {
            let mut best: Option<(usize, usize)> = None;
            for (node_id, ranges) in &doc.node_ref_bytes {
                for &(start, end) in ranges {
                    if start <= cursor_byte && cursor_byte <= end {
                        let len = end.saturating_sub(start);
                        let is_better = match best {
                            None => true,
                            Some((best_len, best_id)) => {
                                len < best_len || (len == best_len && *node_id > best_id)
                            }
                        };
                        if is_better {
                            best = Some((len, *node_id));
                        }
                    }
                }
            }
            best.and_then(|(_, node_id)| find_span(node_id))
        })
        .or_else(|| doc.spans.iter().find(|span| span.open_line == cursor_line))
        .or_else(|| doc.spans.iter().find(|span| span.parent_id.is_none()))
        .or_else(|| doc.spans.first());

    let active_id = active.map(|span| span.id);
    let mut breadcrumb = Vec::new();
    let mut cur = active_id;
    let mut guard = doc.spans.len();
    while let Some(id) = cur {
        if guard == 0 {
            break;
        }
        guard -= 1;
        let Some(span) = find_span(id) else {
            break;
        };
        breadcrumb.push(format_tag_label(span));
        cur = span.parent_id;
    }
    breadcrumb.reverse();

    let active_tag_summary = match active {
        Some(span) => format!("{} (L{})", format_tag_label(span), span.open_line + 1),
        None => "No DOM elements found in this JS file".to_string(),
    };

    (active_id, breadcrumb, active_tag_summary)
}

pub fn parse_and_annotate_js(source: &str, cursor_line: u32, cursor_col: u32) -> ParsedPreview {
    let doc = parse_js_document(source, cursor_line, cursor_col);
    let (active_id, breadcrumb, active_tag_summary) =
        resolve_js_cursor(&doc, source, cursor_line, cursor_col);
    ParsedPreview {
        annotated_html: doc.annotated_html,
        inline_css: String::new(),
        stylesheet_hrefs: Vec::new(),
        active_id,
        breadcrumb,
        active_tag_summary,
        tree: doc.tree,
    }
}

fn clamp_char_boundary(source: &str, byte_idx: usize) -> usize {
    let mut idx = byte_idx.min(source.len());
    while idx > 0 && !source.is_char_boundary(idx) {
        idx -= 1;
    }
    idx
}

fn extract_from_all_scopes(source: &str, line_starts: &[usize]) -> JsParseState {
    let mut state = JsParseState::default();
    let bytes = source.as_bytes();
    let mut segments: Vec<(usize, usize, bool)> = Vec::new();
    let mut index = 0usize;
    let mut seg_start = 0usize;
    let mut brace_depth = 0usize;

    while index < bytes.len() {
        // Skip regex literals before string scanning so quotes inside `/.../` cannot distort brace depth.
        if bytes[index] == b'/'
            && !(index + 1 < bytes.len() && matches!(bytes[index + 1], b'/' | b'*'))
            && looks_like_regex_start(source, index)
        {
            index = skip_js_regex_literal(bytes, index);
            continue;
        }
        if let Some(next_idx) = skip_js_comment_or_string(bytes, index) {
            index = next_idx;
            continue;
        }

        match bytes[index] {
            b'{' => {
                if brace_depth == 0 {
                    if index > seg_start {
                        segments.push((seg_start, index, false));
                    }
                    seg_start = index;
                }
                brace_depth += 1;
            }
            b'}' => {
                if brace_depth > 0 {
                    brace_depth -= 1;
                    if brace_depth == 0 {
                        segments.push((seg_start, index + 1, true));
                        seg_start = index + 1;
                    }
                }
            }
            _ => {}
        }

        index += 1;
    }

    if seg_start < bytes.len() {
        segments.push((seg_start, bytes.len(), brace_depth > 0));
    }

    for (start, end, is_brace_scope) in segments {
        if state.nodes.len() >= MAX_JS_NODES
            && state.standalone_fragments.len() >= MAX_STANDALONE_FRAGMENTS
        {
            break;
        }
        if is_brace_scope {
            // Isolate local variables per top-level brace scope while preserving module-level bindings.
            let saved_top_vars = std::mem::take(&mut state.var_to_node);
            extract_statements_into_state(source, line_starts, start, end, &mut state);
            state.var_to_node = saved_top_vars;
        } else {
            extract_statements_into_state(source, line_starts, start, end, &mut state);
        }
    }

    state
}

fn find_enclosing_scope(source: &str, cursor_byte: usize) -> (usize, usize) {
    let bytes = source.as_bytes();
    let mut index = 0usize;
    let mut brace_depth = 0usize;
    let mut candidate_start: Option<usize> = None;

    while index < bytes.len() {
        // Skip regex literals before string scanning so quotes inside `/.../` cannot bleed into scope matching.
        if bytes[index] == b'/'
            && !(index + 1 < bytes.len() && matches!(bytes[index + 1], b'/' | b'*'))
            && looks_like_regex_start(source, index)
        {
            index = skip_js_regex_literal(bytes, index);
            continue;
        }
        if let Some(next_idx) = skip_js_comment_or_string(bytes, index) {
            index = next_idx;
            continue;
        }

        match bytes[index] {
            b'{' => {
                if brace_depth == 0 {
                    candidate_start = Some(find_scope_header_start(source, index));
                }
                brace_depth += 1;
            }
            b'}' => {
                if brace_depth > 0 {
                    brace_depth -= 1;
                    if brace_depth == 0 {
                        if let Some(start) = candidate_start
                            && cursor_byte >= start
                            && cursor_byte <= index
                        {
                            return (start, index + 1);
                        }
                        candidate_start = None;
                    }
                }
            }
            _ => {}
        }

        index += 1;
    }

    if brace_depth > 0
        && let Some(start) = candidate_start
        && cursor_byte >= start
    {
        return (start, source.len());
    }

    (0, source.len())
}

fn find_scope_header_start(source: &str, open_brace: usize) -> usize {
    let bytes = source.as_bytes();
    let mut line_start = open_brace;
    while line_start > 0 && bytes[line_start - 1] != b'\n' {
        line_start -= 1;
    }

    // If the opening brace line only closes a multiline header (e.g. `) {` or `{`),
    // walk back one preceding line to include the function/export signature.
    let prefix = source[line_start..open_brace].trim();
    if (prefix.is_empty() || prefix == ")" || prefix == "=>") && line_start > 0 {
        let mut prev_end = line_start - 1;
        while prev_end > 0 && bytes[prev_end - 1].is_ascii_whitespace() {
            prev_end -= 1;
        }
        let mut prev_start = prev_end;
        while prev_start > 0 && bytes[prev_start - 1] != b'\n' {
            prev_start -= 1;
        }
        return prev_start;
    }

    line_start
}

fn scan_scope_statements(source: &str, scope_start: usize, scope_end: usize) -> Vec<JsStatement> {
    let mut statements = Vec::new();
    let bytes = source.as_bytes();
    let limit = scope_end.min(bytes.len());
    let mut index = scope_start.min(limit);
    let mut stmt_start = index;
    let mut paren_depth = 0usize;
    let mut bracket_depth = 0usize;

    while index < limit {
        let b = bytes[index];

        if b == b'/' && index + 1 < limit && bytes[index + 1] == b'/' {
            if paren_depth == 0 && bracket_depth == 0 {
                push_trimmed_statement(source, stmt_start, index, &mut statements);
                index += 2;
                while index < limit && bytes[index] != b'\n' {
                    index += 1;
                }
                if index < limit {
                    index += 1;
                }
                stmt_start = index;
            } else {
                index += 2;
                while index < limit && bytes[index] != b'\n' {
                    index += 1;
                }
            }
            continue;
        }

        if b == b'/' && index + 1 < limit && bytes[index + 1] == b'*' {
            let comment_start = index;
            index += 2;
            while index + 1 < limit && !(bytes[index] == b'*' && bytes[index + 1] == b'/') {
                index += 1;
            }
            index = (index + 2).min(limit);
            if source[stmt_start..comment_start].trim().is_empty() {
                stmt_start = index;
            }
            continue;
        }

        if matches!(b, b'\'' | b'"' | b'`') {
            index = skip_js_string_literal(bytes, index, limit);
            continue;
        }

        if b == b'/'
            && !(index + 1 < limit && matches!(bytes[index + 1], b'/' | b'*'))
            && looks_like_regex_start(&source[scope_start..limit], index - scope_start)
        {
            index = skip_js_regex_literal(&bytes[..limit], index);
            continue;
        }

        match b {
            b'(' => paren_depth += 1,
            b')' => paren_depth = paren_depth.saturating_sub(1),
            b'[' => bracket_depth += 1,
            b']' => bracket_depth = bracket_depth.saturating_sub(1),
            b';' | b'{' | b'}' if paren_depth == 0 && bracket_depth == 0 => {
                push_trimmed_statement(source, stmt_start, index, &mut statements);
                index += 1;
                stmt_start = index;
                continue;
            }
            b'\n' if paren_depth == 0 && bracket_depth == 0 => {
                let candidate = source[stmt_start..index].trim();
                if !candidate.is_empty()
                    && !ends_with_continuation(candidate)
                    && !starts_with_continuation(&source[index + 1..limit])
                {
                    push_trimmed_statement(source, stmt_start, index, &mut statements);
                    index += 1;
                    stmt_start = index;
                    continue;
                }
            }
            _ => {}
        }

        index += 1;
    }

    push_trimmed_statement(source, stmt_start, limit, &mut statements);
    statements
}

fn ends_with_continuation(text: &str) -> bool {
    let trimmed = text.trim_end();
    matches!(
        trimmed.as_bytes().last(),
        Some(b'=' | b',' | b'+' | b'-' | b'?' | b':' | b'&' | b'|' | b'.')
    )
}

fn starts_with_continuation(rest: &str) -> bool {
    let trimmed = rest.trim_start();
    trimmed.starts_with('.')
        || trimmed.starts_with("?.")
        || trimmed.starts_with("&&")
        || trimmed.starts_with("||")
        || trimmed.starts_with("??")
        || trimmed.starts_with('?')
        || trimmed.starts_with(':')
}

fn push_trimmed_statement(
    source: &str,
    raw_start: usize,
    raw_end: usize,
    statements: &mut Vec<JsStatement>,
) {
    let bytes = source.as_bytes();
    let mut start = raw_start;
    let mut end = raw_end;
    while start < end && bytes[start].is_ascii_whitespace() {
        start += 1;
    }
    while end > start && bytes[end - 1].is_ascii_whitespace() {
        end -= 1;
    }
    if start < end {
        statements.push(JsStatement {
            start_byte: start,
            end_byte: end,
        });
    }
}

fn extract_from_scope(
    source: &str,
    line_starts: &[usize],
    scope_start: usize,
    scope_end: usize,
) -> JsParseState {
    let mut state = JsParseState::default();
    extract_statements_into_state(source, line_starts, scope_start, scope_end, &mut state);
    state
}

fn extract_statements_into_state(
    source: &str,
    line_starts: &[usize],
    scope_start: usize,
    scope_end: usize,
    state: &mut JsParseState,
) {
    let statements = scan_scope_statements(source, scope_start, scope_end);

    for stmt in statements {
        if state.nodes.len() >= MAX_JS_NODES
            && state.standalone_fragments.len() >= MAX_STANDALONE_FRAGMENTS
        {
            break;
        }
        let text = &source[stmt.start_byte..stmt.end_byte];
        if state.nodes.len() < MAX_JS_NODES
            && try_parse_create_element(text, stmt.start_byte, source, line_starts, state)
        {
            continue;
        }
        if try_parse_append_call(text, stmt.start_byte, state) {
            continue;
        }
        if try_parse_node_mutation(text, stmt.start_byte, state) {
            continue;
        }
        if state.standalone_fragments.len() < MAX_STANDALONE_FRAGMENTS {
            collect_standalone_html_literals(text, stmt.start_byte, state);
        }
    }
}

fn try_parse_create_element(
    stmt: &str,
    stmt_start: usize,
    source: &str,
    line_starts: &[usize],
    state: &mut JsParseState,
) -> bool {
    let mut rest = stmt.trim_start();
    if let Some(after_export) = strip_keyword(rest, "export") {
        rest = after_export.trim_start();
    }
    for kw in ["const", "let", "var"] {
        if let Some(after_kw) = strip_keyword(rest, kw) {
            rest = after_kw.trim_start();
            break;
        }
    }

    let Some((var_name, mut after_ident)) = parse_js_ident(rest) else {
        return false;
    };
    after_ident = after_ident.trim_start();

    // Allow optional TypeScript type annotation before '='.
    if after_ident.starts_with(':') {
        let Some(eq_idx) = find_assignment_eq(after_ident) else {
            return false;
        };
        after_ident = &after_ident[eq_idx..];
    }

    if !after_ident.starts_with('=')
        || after_ident.starts_with("==")
        || after_ident.starts_with("=>")
    {
        return false;
    }

    let rhs = after_ident[1..].trim();
    let (args_str, is_ns) = if let Some(after_call) = rhs.strip_prefix("document.createElementNS") {
        let trimmed = after_call.trim_start();
        let Some(inner) = extract_balanced_parens(trimmed) else {
            return false;
        };
        (inner, true)
    } else if let Some(after_call) = rhs.strip_prefix("document.createElement") {
        let trimmed = after_call.trim_start();
        let Some(inner) = extract_balanced_parens(trimmed) else {
            return false;
        };
        (inner, false)
    } else {
        return false;
    };

    let args = split_top_level_args(args_str);
    let raw_tag_expr = if is_ns {
        match args.get(1) {
            Some(arg) => *arg,
            None => return false,
        }
    } else {
        match args.first() {
            Some(arg) => *arg,
            None => return false,
        }
    };

    let tag = sanitize_dynamic_tag(raw_tag_expr);
    let (open_line, open_col) = byte_to_line_col(source, line_starts, stmt_start);
    let id = state.nodes.len();
    let end_byte = stmt_start + stmt.len();

    state.nodes.push(JsNode {
        id,
        var_name: Some(var_name.to_string()),
        tag,
        id_attr: None,
        classes: Vec::new(),
        attrs: Vec::new(),
        text_parts: Vec::new(),
        inner_html_fragments: Vec::new(),
        start_byte: stmt_start,
        end_byte,
        open_line,
        open_col,
        children: Vec::new(),
        parent_id: None,
        ref_bytes: vec![(stmt_start, end_byte)],
    });
    state.var_to_node.insert(var_name.to_string(), id);
    true
}

fn try_parse_node_mutation(stmt: &str, stmt_start: usize, state: &mut JsParseState) -> bool {
    let trimmed = stmt.trim_start();
    let leading_ws = stmt.len() - trimmed.len();
    let Some((var_name, after_ident)) = parse_js_ident(trimmed) else {
        return false;
    };
    let Some(&node_id) = state.var_to_node.get(var_name) else {
        return false;
    };

    let rest = if let Some(r) = after_ident.strip_prefix("?.") {
        r
    } else if let Some(r) = after_ident.strip_prefix('.') {
        r
    } else {
        return false;
    };

    let stmt_range = (stmt_start, stmt_start + stmt.len());

    if let Some(after_call) = rest
        .strip_prefix("classList.add")
        .or_else(|| rest.strip_prefix("classList.toggle"))
    {
        let call_args = after_call.trim_start();
        if let Some(args_inner) = extract_balanced_parens(call_args) {
            let node = &mut state.nodes[node_id];
            for arg in split_top_level_args(args_inner) {
                if let Some((inner, _)) = unwrap_js_string_literal(arg) {
                    push_unique_classes(&mut node.classes, &strip_template_exprs(inner));
                }
            }
            node.ref_bytes.push(stmt_range);
            return true;
        }
    }

    if let Some(after_call) = rest.strip_prefix("setAttribute") {
        let call_args = after_call.trim_start();
        if let Some(args_inner) = extract_balanced_parens(call_args) {
            let args = split_top_level_args(args_inner);
            if args.len() >= 2 {
                if let Some((raw_attr_name, _)) = unwrap_js_string_literal(args[0]) {
                    let attr_name = raw_attr_name.trim();
                    if !attr_name.is_empty() && !attr_name.to_ascii_lowercase().starts_with("on") {
                        let node = &mut state.nodes[node_id];
                        if attr_name.eq_ignore_ascii_case("id") {
                            let val = format_js_expr_for_preview(args[1], false);
                            if !val.is_empty() {
                                node.id_attr = Some(val);
                            }
                        } else if attr_name.eq_ignore_ascii_case("class") {
                            let static_classes = extract_static_classes(args[1]);
                            push_unique_classes(&mut node.classes, &static_classes);
                        } else {
                            let val = format_js_expr_for_preview(args[1], false);
                            upsert_attr(&mut node.attrs, attr_name, val);
                        }
                    }
                }
                state.nodes[node_id].ref_bytes.push(stmt_range);
                return true;
            }
        }
    }

    let Some((prop_name, after_prop)) = parse_js_ident(rest) else {
        return false;
    };
    let after_prop_trimmed = after_prop.trim_start();
    if !after_prop_trimmed.starts_with('=')
        || after_prop_trimmed.starts_with("==")
        || after_prop_trimmed.starts_with("=>")
    {
        return false;
    }

    let rhs_raw = &after_prop_trimmed[1..];
    let rhs = rhs_raw.trim_start();
    let rhs_offset_in_stmt = leading_ws + (rhs.as_ptr() as usize - trimmed.as_ptr() as usize);
    let node = &mut state.nodes[node_id];

    match prop_name {
        "id" => {
            let val = format_js_expr_for_preview(rhs, false);
            if !val.is_empty() {
                node.id_attr = Some(val);
            }
        }
        "className" => {
            let static_classes = extract_static_classes(rhs);
            push_unique_classes(&mut node.classes, &static_classes);
        }
        "textContent" | "innerText" => {
            let val = format_js_expr_for_preview(rhs, false);
            if !val.is_empty() {
                node.text_parts.clear();
                node.text_parts.push(val);
            }
        }
        "innerHTML" => {
            let rhs_clean = rhs.trim_end().trim_end_matches(';').trim_end();
            if let Some((inner, quote_prefix_len)) = unwrap_js_string_literal(rhs_clean) {
                if inner.is_empty() {
                    node.inner_html_fragments.clear();
                    node.text_parts.clear();
                } else if contains_plausible_html_tag(inner) {
                    let content_byte = stmt_start + rhs_offset_in_stmt + quote_prefix_len;
                    node.inner_html_fragments
                        .push((inner.to_string(), content_byte));
                } else {
                    let val = format_js_expr_for_preview(rhs_clean, false);
                    if !val.is_empty() {
                        node.text_parts.push(val);
                    }
                }
            } else {
                let val = format_js_expr_for_preview(rhs_clean, false);
                if !val.is_empty() {
                    node.text_parts.push(val);
                }
            }
        }
        "type" | "placeholder" | "value" | "title" | "href" | "role" | "alt" | "src" => {
            let val = format_js_expr_for_preview(rhs, false);
            upsert_attr(&mut node.attrs, prop_name, val);
        }
        _ => return false,
    }

    node.ref_bytes.push(stmt_range);
    true
}

fn try_parse_append_call(stmt: &str, stmt_start: usize, state: &mut JsParseState) -> bool {
    let trimmed = stmt.trim_start();
    let Some((receiver, after_ident)) = parse_js_ident(trimmed) else {
        return false;
    };
    let rest = if let Some(r) = after_ident.strip_prefix("?.") {
        r
    } else if let Some(r) = after_ident.strip_prefix('.') {
        r
    } else {
        return false;
    };

    let after_method = if let Some(r) = rest.strip_prefix("appendChild") {
        r
    } else if let Some(r) = rest.strip_prefix("append") {
        r
    } else {
        return false;
    };

    let Some(args_str) = extract_balanced_parens(after_method.trim_start()) else {
        return false;
    };

    let parent_id = state.var_to_node.get(receiver).copied();
    let args = split_top_level_args(args_str);
    if parent_id.is_none()
        && !args
            .iter()
            .any(|arg| state.var_to_node.contains_key(arg.trim()))
    {
        return false;
    }

    let mut matched = false;
    for arg in args {
        let trimmed_arg = arg.trim();
        let Some(&child_id) = state.var_to_node.get(trimmed_arg) else {
            continue;
        };
        if let Some(pid) = parent_id {
            if child_id == pid || is_ancestor(state, child_id, pid) {
                continue;
            }
            if let Some(old_pid) = state.nodes[child_id].parent_id {
                state.nodes[old_pid].children.retain(|&id| id != child_id);
            }
            state.nodes[child_id].parent_id = Some(pid);
            if !state.nodes[pid].children.contains(&child_id) {
                state.nodes[pid].children.push(child_id);
            }
            matched = true;
        }
    }

    if matched && let Some(pid) = parent_id {
        state.nodes[pid]
            .ref_bytes
            .push((stmt_start, stmt_start + stmt.len()));
    }

    matched
}

fn is_ancestor(state: &JsParseState, candidate_ancestor: usize, mut node_id: usize) -> bool {
    let mut remaining = state.nodes.len();
    while let Some(pid) = state.nodes[node_id].parent_id {
        if remaining == 0 {
            break;
        }
        remaining -= 1;
        if pid == candidate_ancestor {
            return true;
        }
        node_id = pid;
    }
    false
}

fn collect_standalone_html_literals(stmt: &str, stmt_start: usize, state: &mut JsParseState) {
    let bytes = stmt.as_bytes();
    let mut index = 0usize;

    while index < bytes.len() {
        let b = bytes[index];

        if b == b'/' && index + 1 < bytes.len() && bytes[index + 1] == b'/' {
            while index < bytes.len() && bytes[index] != b'\n' {
                index += 1;
            }
            continue;
        }

        if b == b'/' && index + 1 < bytes.len() && bytes[index + 1] == b'*' {
            index += 2;
            while index + 1 < bytes.len() && !(bytes[index] == b'*' && bytes[index + 1] == b'/') {
                index += 1;
            }
            index = (index + 2).min(bytes.len());
            continue;
        }

        // Skip regex literals so quotes inside `/.../` are never parsed as HTML strings.
        if b == b'/' && looks_like_regex_start(stmt, index) {
            index = skip_js_regex_literal(bytes, index);
            continue;
        }

        if matches!(b, b'\'' | b'"' | b'`') {
            let end_idx = skip_js_string_literal(bytes, index, bytes.len());
            let content_start = index + 1;
            let content_end = if end_idx > content_start && bytes[end_idx - 1] == b {
                end_idx - 1
            } else {
                end_idx
            };

            if content_end >= content_start + 3 {
                let raw_inner = &stmt[content_start..content_end];
                if contains_plausible_html_tag(raw_inner) {
                    state.standalone_fragments.push(StandaloneFragment {
                        raw_html: raw_inner.to_string(),
                        source_byte: stmt_start + content_start,
                    });
                }
            }

            index = end_idx;
            continue;
        }

        index += 1;
    }
}

fn serialize_js_preview(
    source: &str,
    line_starts: &[usize],
    state: &JsParseState,
) -> (String, Vec<ElementSpan>) {
    let mut out_html = String::new();
    let mut spans: Vec<ElementSpan> = Vec::with_capacity(state.nodes.len());
    let mut next_id = state.nodes.len();

    for node in &state.nodes {
        let class_attr = (!node.classes.is_empty()).then(|| node.classes.join(" "));
        spans.push(ElementSpan {
            id: node.id,
            tag: node.tag.clone(),
            id_attr: node.id_attr.clone(),
            class_attr,
            start_byte: node.start_byte,
            end_byte: node.end_byte,
            open_line: node.open_line,
            open_col: node.open_col,
            parent_id: node.parent_id,
        });
    }

    for node in &state.nodes {
        if node.parent_id.is_none() {
            serialize_node_recursive(
                node.id,
                source,
                line_starts,
                state,
                &mut out_html,
                &mut spans,
                &mut next_id,
            );
        }
    }

    if !state.standalone_fragments.is_empty() {
        out_html.push_str(r#"<div class="oi-js-fragments">"#);
        for fragment in &state.standalone_fragments {
            let (frag_html, frag_spans) = parse_html_fragment_at_offset(
                &fragment.raw_html,
                source,
                line_starts,
                fragment.source_byte,
                None,
                &mut next_id,
            );
            out_html.push_str(&frag_html);
            spans.extend(frag_spans);
        }
        out_html.push_str("</div>");
    }

    (out_html, spans)
}

fn serialize_node_recursive(
    node_id: usize,
    source: &str,
    line_starts: &[usize],
    state: &JsParseState,
    out_html: &mut String,
    spans: &mut Vec<ElementSpan>,
    next_id: &mut usize,
) {
    let node = &state.nodes[node_id];
    out_html.push('<');
    out_html.push_str(&node.tag);

    if let Some(id_attr) = node.id_attr.as_deref().filter(|s| !s.is_empty()) {
        out_html.push_str(r#" id=""#);
        out_html.push_str(&escape_html_attr(id_attr));
        out_html.push('"');
    }

    if !node.classes.is_empty() {
        let joined = node.classes.join(" ");
        out_html.push_str(r#" class=""#);
        out_html.push_str(&escape_html_attr(&joined));
        out_html.push('"');
    }

    for (key, value) in &node.attrs {
        out_html.push(' ');
        out_html.push_str(key);
        out_html.push_str(r#"=""#);
        out_html.push_str(&escape_html_attr(value));
        out_html.push('"');
    }

    out_html.push_str(&format!(
        r#" data-oi-id="{}" data-oi-line="{}" data-oi-col="{}""#,
        node.id, node.open_line, node.open_col
    ));

    if is_void_tag(&node.tag) {
        out_html.push('>');
        return;
    }

    out_html.push('>');

    for text in &node.text_parts {
        out_html.push_str(&escape_html_text(text));
    }

    for (raw_html, content_byte) in &node.inner_html_fragments {
        let (frag_html, frag_spans) = parse_html_fragment_at_offset(
            raw_html,
            source,
            line_starts,
            *content_byte,
            Some(node.id),
            next_id,
        );
        out_html.push_str(&frag_html);
        spans.extend(frag_spans);
    }

    for &child_id in &state.nodes[node_id].children {
        serialize_node_recursive(
            child_id,
            source,
            line_starts,
            state,
            out_html,
            spans,
            next_id,
        );
    }

    out_html.push_str("</");
    out_html.push_str(&node.tag);
    out_html.push('>');
}

fn format_js_expr_for_preview(expr: &str, _preserve_html: bool) -> String {
    let trimmed = expr.trim().trim_end_matches(';').trim();
    if trimmed.is_empty() {
        return String::new();
    }

    if let Some((inner, _)) = unwrap_js_string_literal(trimmed) {
        if trimmed.starts_with('`') {
            return format_template_literal(inner);
        }
        return unescape_js_string(inner);
    }

    let collapsed = trimmed.split_whitespace().collect::<Vec<_>>().join(" ");
    let truncated = if collapsed.chars().count() > 40 {
        let mut s: String = collapsed.chars().take(37).collect();
        s.push_str("...");
        s
    } else {
        collapsed
    };
    format!("{{{truncated}}}")
}

fn sanitize_dynamic_tag(raw_tag_expr: &str) -> String {
    let trimmed = raw_tag_expr.trim();
    if let Some((inner, _)) = unwrap_js_string_literal(trimmed) {
        if trimmed.starts_with('`') && inner.to_ascii_lowercase().starts_with("h${") {
            return "h2".to_string();
        }
        return sanitize_tag_ident(inner);
    }

    sanitize_tag_ident(trimmed)
}

fn sanitize_tag_ident(raw: &str) -> String {
    let tag: String = raw
        .trim()
        .chars()
        .take_while(|c| c.is_ascii_alphanumeric() || *c == '-')
        .collect();
    if tag.is_empty() || !tag.as_bytes()[0].is_ascii_alphabetic() {
        "div".to_string()
    } else {
        tag.to_ascii_lowercase()
    }
}

fn split_top_level_args(args: &str) -> Vec<&str> {
    let bytes = args.as_bytes();
    let mut out = Vec::new();
    let mut start = 0usize;
    let mut i = 0usize;
    let mut paren_depth = 0usize;
    let mut bracket_depth = 0usize;
    let mut brace_depth = 0usize;

    while i < bytes.len() {
        let b = bytes[i];
        if matches!(b, b'\'' | b'"' | b'`') {
            i = skip_js_string_literal(bytes, i, bytes.len());
            continue;
        }
        match b {
            b'(' => paren_depth += 1,
            b')' => paren_depth = paren_depth.saturating_sub(1),
            b'[' => bracket_depth += 1,
            b']' => bracket_depth = bracket_depth.saturating_sub(1),
            b'{' => brace_depth += 1,
            b'}' => brace_depth = brace_depth.saturating_sub(1),
            b',' if paren_depth == 0 && bracket_depth == 0 && brace_depth == 0 => {
                let piece = args[start..i].trim();
                if !piece.is_empty() {
                    out.push(piece);
                }
                start = i + 1;
            }
            _ => {}
        }
        i += 1;
    }

    let tail = args[start..].trim();
    if !tail.is_empty() {
        out.push(tail);
    }
    out
}

fn escape_html_text(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for ch in input.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            _ => out.push(ch),
        }
    }
    out
}

fn escape_html_attr(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for ch in input.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            _ => out.push(ch),
        }
    }
    out
}

fn skip_js_comment_or_string(bytes: &[u8], index: usize) -> Option<usize> {
    let b = bytes[index];
    if b == b'/' && index + 1 < bytes.len() && bytes[index + 1] == b'/' {
        let mut i = index + 2;
        while i < bytes.len() && bytes[i] != b'\n' {
            i += 1;
        }
        return Some(i);
    }
    if b == b'/' && index + 1 < bytes.len() && bytes[index + 1] == b'*' {
        let mut i = index + 2;
        while i + 1 < bytes.len() && !(bytes[i] == b'*' && bytes[i + 1] == b'/') {
            i += 1;
        }
        return Some((i + 2).min(bytes.len()));
    }
    if matches!(b, b'\'' | b'"' | b'`') {
        return Some(skip_js_string_literal(bytes, index, bytes.len()));
    }
    None
}

fn skip_js_string_literal(bytes: &[u8], start: usize, limit: usize) -> usize {
    let quote = bytes[start];
    let mut i = start + 1;
    while i < limit {
        let b = bytes[i];
        if b == b'\\' && i + 1 < limit {
            i += 2;
            continue;
        }
        if quote == b'`' && b == b'$' && i + 1 < limit && bytes[i + 1] == b'{' {
            i += 2;
            let mut depth = 1usize;
            while i < limit && depth > 0 {
                let inner = bytes[i];
                if matches!(inner, b'\'' | b'"' | b'`') {
                    i = skip_js_string_literal(bytes, i, limit);
                    continue;
                }
                match inner {
                    b'{' => depth += 1,
                    b'}' => depth -= 1,
                    _ => {}
                }
                i += 1;
            }
            continue;
        }
        if b == quote {
            return i + 1;
        }
        i += 1;
    }
    limit
}

fn looks_like_regex_start(stmt: &str, slash_idx: usize) -> bool {
    let prefix = stmt[..slash_idx].trim_end();
    if prefix.is_empty() {
        return true;
    }
    let last = *prefix.as_bytes().last().unwrap();
    if matches!(
        last,
        b'=' | b'(' | b',' | b':' | b'[' | b'!' | b'&' | b'|' | b'?' | b';' | b'{' | b'}'
    ) {
        return true;
    }
    matches!(
        prefix
            .rsplit(|c: char| !c.is_ascii_alphanumeric() && c != '_')
            .next(),
        Some("return" | "case" | "throw" | "typeof" | "void" | "in" | "of")
    )
}

fn skip_js_regex_literal(bytes: &[u8], start: usize) -> usize {
    let mut i = start + 1;
    let mut in_class = false;
    while i < bytes.len() {
        let b = bytes[i];
        if b == b'\\' && i + 1 < bytes.len() {
            i += 2;
            continue;
        }
        if b == b'\n' {
            return start + 1;
        }
        match b {
            b'[' => in_class = true,
            b']' => in_class = false,
            b'/' if !in_class => {
                i += 1;
                while i < bytes.len() && bytes[i].is_ascii_alphabetic() {
                    i += 1;
                }
                return i;
            }
            _ => {}
        }
        i += 1;
    }
    bytes.len()
}

fn strip_keyword<'a>(input: &'a str, kw: &str) -> Option<&'a str> {
    let rest = input.strip_prefix(kw)?;
    match rest.as_bytes().first() {
        Some(b) if b.is_ascii_whitespace() => Some(rest),
        _ => None,
    }
}

fn parse_js_ident(input: &str) -> Option<(&str, &str)> {
    let bytes = input.as_bytes();
    let first = *bytes.first()?;
    if !(first.is_ascii_alphabetic() || first == b'_' || first == b'$') {
        return None;
    }
    let mut end = 1usize;
    while end < bytes.len()
        && (bytes[end].is_ascii_alphanumeric() || bytes[end] == b'_' || bytes[end] == b'$')
    {
        end += 1;
    }
    Some((&input[..end], &input[end..]))
}

fn find_assignment_eq(input: &str) -> Option<usize> {
    let bytes = input.as_bytes();
    let mut i = 0usize;
    let mut angle_depth = 0usize;
    while i < bytes.len() {
        match bytes[i] {
            b'<' => angle_depth += 1,
            b'>' => angle_depth = angle_depth.saturating_sub(1),
            b'=' if angle_depth == 0 => {
                let next = bytes.get(i + 1).copied();
                if next != Some(b'=') && next != Some(b'>') {
                    return Some(i);
                }
                i += 1;
            }
            _ => {}
        }
        i += 1;
    }
    None
}

fn extract_balanced_parens(input: &str) -> Option<&str> {
    let bytes = input.as_bytes();
    if bytes.first() != Some(&b'(') {
        return None;
    }
    let mut i = 1usize;
    let mut depth = 1usize;
    while i < bytes.len() && depth > 0 {
        let b = bytes[i];
        if matches!(b, b'\'' | b'"' | b'`') {
            i = skip_js_string_literal(bytes, i, bytes.len());
            continue;
        }
        match b {
            b'(' => depth += 1,
            b')' => {
                depth -= 1;
                if depth == 0 {
                    return Some(&input[1..i]);
                }
            }
            _ => {}
        }
        i += 1;
    }
    None
}

fn unwrap_js_string_literal(input: &str) -> Option<(&str, usize)> {
    let bytes = input.as_bytes();
    if bytes.len() < 2 {
        return None;
    }
    let q = bytes[0];
    if !matches!(q, b'\'' | b'"' | b'`') {
        return None;
    }
    let end = skip_js_string_literal(bytes, 0, bytes.len());
    if end == bytes.len() && bytes[end - 1] == q {
        Some((&input[1..end - 1], 1))
    } else {
        None
    }
}

fn unescape_js_string(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut chars = input.chars();
    while let Some(ch) = chars.next() {
        if ch == '\\' {
            match chars.next() {
                Some('n') => out.push('\n'),
                Some('r') => out.push('\r'),
                Some('t') => out.push('\t'),
                Some('\\') => out.push('\\'),
                Some('\'') => out.push('\''),
                Some('"') => out.push('"'),
                Some('`') => out.push('`'),
                Some(other) => out.push(other),
                None => {}
            }
        } else {
            out.push(ch);
        }
    }
    out
}

fn format_template_literal(inner: &str) -> String {
    let bytes = inner.as_bytes();
    let mut out = String::with_capacity(inner.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'\\' && i + 1 < bytes.len() {
            match bytes[i + 1] {
                b'n' => out.push('\n'),
                b'r' => out.push('\r'),
                b't' => out.push('\t'),
                other => out.push(other as char),
            }
            i += 2;
            continue;
        }
        if inner[i..].starts_with("${") {
            let expr_start = i + 2;
            let mut j = expr_start;
            let mut depth = 1usize;
            while j < bytes.len() && depth > 0 {
                if matches!(bytes[j], b'\'' | b'"' | b'`') {
                    j = skip_js_string_literal(bytes, j, bytes.len());
                    continue;
                }
                match bytes[j] {
                    b'{' => depth += 1,
                    b'}' => depth -= 1,
                    _ => {}
                }
                j += 1;
            }
            let expr_end = if j > expr_start && bytes[j - 1] == b'}' {
                j - 1
            } else {
                j
            };
            out.push('{');
            out.push_str(inner[expr_start..expr_end].trim());
            out.push('}');
            i = j;
            continue;
        }
        if let Some(ch) = inner[i..].chars().next() {
            out.push(ch);
            i += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn strip_template_exprs(inner: &str) -> String {
    let bytes = inner.as_bytes();
    let mut out = String::with_capacity(inner.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if inner[i..].starts_with("${") {
            let mut j = i + 2;
            let mut depth = 1usize;
            while j < bytes.len() && depth > 0 {
                if matches!(bytes[j], b'\'' | b'"' | b'`') {
                    j = skip_js_string_literal(bytes, j, bytes.len());
                    continue;
                }
                match bytes[j] {
                    b'{' => depth += 1,
                    b'}' => depth -= 1,
                    _ => {}
                }
                j += 1;
            }
            out.push(' ');
            i = j;
            continue;
        }
        if let Some(ch) = inner[i..].chars().next() {
            out.push(ch);
            i += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn extract_static_classes(expr: &str) -> String {
    let trimmed = expr.trim().trim_end_matches(';').trim();
    if let Some((inner, _)) = unwrap_js_string_literal(trimmed) {
        if trimmed.starts_with('`') {
            return strip_template_exprs(inner);
        }
        return unescape_js_string(inner);
    }
    String::new()
}

fn push_unique_classes(classes: &mut Vec<String>, raw: &str) {
    for token in raw.split_whitespace() {
        if !token.is_empty() && !classes.iter().any(|existing| existing == token) {
            classes.push(token.to_string());
        }
    }
}

fn upsert_attr(attrs: &mut Vec<(String, String)>, key: &str, value: String) {
    if let Some((_, existing_val)) = attrs.iter_mut().find(|(k, _)| k.eq_ignore_ascii_case(key)) {
        *existing_val = value;
    } else {
        attrs.push((key.to_string(), value));
    }
}

fn contains_plausible_html_tag(raw: &str) -> bool {
    let bytes = raw.as_bytes();
    let mut i = 0usize;
    while i + 2 < bytes.len() {
        if bytes[i] == b'<' && bytes[i + 1].is_ascii_alphabetic() {
            let mut j = i + 2;
            while j < bytes.len()
                && (bytes[j].is_ascii_alphanumeric() || matches!(bytes[j], b'-' | b':'))
            {
                j += 1;
            }
            if j < bytes.len()
                && (bytes[j].is_ascii_whitespace() || bytes[j] == b'>' || bytes[j] == b'/')
                && raw[j..].contains('>')
            {
                return true;
            }
        }
        i += 1;
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reconstructs_create_element_tree_and_highlights_active_child() {
        let js = r#"
function createConceptRow(item) {
  const row = document.createElement("div");
  row.className = "concept-row";
  row.id = "row-1";

  const title = document.createElement("span");
  title.classList.add("title", "strong");
  title.textContent = item.label;

  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Inspect";

  row.append(title, btn);
  return row;
}
"#;
        // Caret on `title.textContent = item.label;` (line 8, 0-based).
        let parsed = parse_and_annotate_js(js, 8, 10);
        assert_eq!(parsed.active_id, Some(1));
        assert_eq!(
            parsed.breadcrumb,
            vec!["div#row-1.concept-row", "span.title.strong"]
        );
        assert_eq!(parsed.active_tag_summary, "span.title.strong (L7)");
        assert!(
            parsed
                .annotated_html
                .contains(r#"<div id="row-1" class="concept-row""#)
        );
        assert!(parsed.annotated_html.contains("{item.label}"));
        assert!(parsed.annotated_html.contains(r#"<button type="button""#));
    }

    #[test]
    fn extracts_html_template_literals_and_skips_js_comparisons() {
        let js = r#"
function renderTable(rows) {
  if (rows.length < 1) {
    return "";
  }
  const box = document.createElement("section");
  box.className = "panel";
  box.innerHTML = `<div class="table-scroll"><p>${rows.length} items</p></div>`;
  return `<footer class="meta"><span>Done</span></footer>`;
}
"#;
        // Caret inside `<p>${rows.length} items</p>` on line 7 (0-based).
        let parsed = parse_and_annotate_js(js, 7, 50);
        assert!(
            parsed
                .annotated_html
                .contains(r#"<div class="table-scroll""#)
        );
        assert!(parsed.annotated_html.contains("{rows.length} items"));
        assert!(parsed.annotated_html.contains(r#"<footer class="meta""#));
        assert!(!parsed.annotated_html.contains("rows.length < 1"));
        assert_eq!(
            parsed.breadcrumb,
            vec!["section.panel", "div.table-scroll", "p"]
        );
    }

    #[test]
    fn skips_regex_with_quotes_and_respects_size_caps() {
        let js_with_regex = r#"
function renderSafe(text) {
  const escaped = text.replace(/'/g, "&#39;");
  const box = document.createElement("div");
  box.className = "safe-box";
  box.textContent = escaped;
  return box;
}
"#;
        let parsed = parse_and_annotate_js(js_with_regex, 4, 4);
        assert_eq!(parsed.active_id, Some(0));
        assert_eq!(parsed.breadcrumb, vec!["div.safe-box"]);
        assert!(parsed.annotated_html.contains(r#"class="safe-box""#));

        let mut large_js = String::from(
            "function earlyDom() {\n  const el = document.createElement('div');\n  el.className = 'early';\n  return el;\n}\n",
        );
        large_js.push_str("const BIG_DATA = {\n");
        let entry =
            "  key: \"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\",\n";
        while large_js.len() <= MAX_JS_WHOLE_FILE_BYTES + 4096 {
            large_js.push_str(entry);
        }
        large_js.push_str("};\n");

        let last_line = large_js.lines().count().saturating_sub(2) as u32;
        let parsed_large = parse_and_annotate_js(&large_js, last_line, 2);
        assert_eq!(parsed_large.active_id, None);
        assert!(parsed_large.annotated_html.is_empty());
    }

    #[test]
    fn extracts_all_functions_into_tree_without_cross_scope_var_collisions() {
        let js = r#"
function renderFirst() {
  const el = document.createElement("div");
  el.className = "first";
  const child = document.createElement("span");
  el.appendChild(child);
  return el;
}

function renderSecond() {
  const el = document.createElement("div");
  el.className = "second";
  const child = document.createElement("p");
  el.appendChild(child);
  return el;
}
"#;
        // Caret on `const child = document.createElement("p");` inside renderSecond (line 12, 0-based).
        let parsed = parse_and_annotate_js(js, 12, 8);
        assert_eq!(parsed.tree.len(), 4);

        assert_eq!(parsed.tree[0].label, "div.first");
        assert_eq!(parsed.tree[0].parent_id, None);
        assert!(parsed.tree[0].has_children);

        assert_eq!(parsed.tree[1].label, "span");
        assert_eq!(parsed.tree[1].parent_id, Some(0));
        assert!(!parsed.tree[1].has_children);

        assert_eq!(parsed.tree[2].label, "div.second");
        assert_eq!(parsed.tree[2].parent_id, None);
        assert!(parsed.tree[2].has_children);

        assert_eq!(parsed.tree[3].label, "p");
        assert_eq!(parsed.tree[3].parent_id, Some(2));
        assert!(!parsed.tree[3].has_children);

        assert_eq!(parsed.active_id, Some(3));
        assert_eq!(parsed.breadcrumb, vec!["div.second", "p"]);
    }
}
