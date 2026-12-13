#import "Basic";
#import "String";
#import "Hash";
#import "Hash_Table";
#import "ImGui";
#import "File";
#import "File_Utilities";

#scope_file

fnv1a_hash_update :: (h: u64, data: string) -> u64 {
    hash := h;
    for i: 0..data.count-1 {
        hash ^= cast(u64) data[i];
        hash *= 1099511628211;
    }
    return hash;
}

format_latex_fallback :: (latex: string) -> string {
    s := copy_string(latex);
    replacements :: struct { from: string; to: string; }.[
        .{"\\alpha",  "α"}, .{"\\beta",   "β"}, .{"\\gamma",  "γ"}, .{"\\delta",  "δ"},
        .{"\\lambda", "λ"}, .{"\\mu",     "μ"}, .{"\\sigma",  "σ"}, .{"\\theta",  "θ"},
        .{"\\pi",     "π"}, .{"\\omega",  "ω"}, .{"\\Omega",  "Ω"}, .{"\\Theta",  "Θ"},
        .{"\\le",     "≤"}, .{"\\leq",    "≤"}, .{"\\ge",     "≥"}, .{"\\geq",    "≥"},
        .{"\\neq",    "≠"}, .{"\\approx", "≈"}, .{"\\times",  "×"}, .{"\\cdot",   "·"},
        .{"\\sum",    "∑"}, .{"\\prod",   "∏"}, .{"\\infty",  "∞"}, .{"\\in",     "∈"},
        .{"\\to",     "→"}, .{"\\rightarrow", "→"}, .{"\\log", "log"}, .{"\\ln", "ln"},
        .{"^{2}",     "²"}, .{"^{3}",     "³"}, .{"^2",       "²"}, .{"^3",       "³"},
    ];
    for r: replacements {
        next := replace(s, r.from, r.to);
        free(s);
        s = next;
    }
    return s;
}

// <~>
// Renders inline Markdown spans using true word-by-word flow layout against
// ImGui.GetContentRegionAvail().x and dedicated font styles (bold, italic, mono).
// Fixes the broken SameLine + TextWrapped clipping of the previous renderer.
// <~>
render_inline_spans :: (app: *App_State, spans: [] Inline_Span, canvas_size: Vector2) {
    // return early if spans is empty
    // query available wrap width from ImGui.GetContentRegionAvail().x and track current line_x = 0.0
    // compute line height and space width from active font

    for span, idx: spans {
        // select font from app.fonts matching span.kind (bold, italic, mono, or regular; fallback to null/default)
        // select text color for span.kind (regular white-gray, bold crisp white, italic soft blue, code amber, math mint)

        // if span.kind is .CONCEPT_LINK
            // measure compact button width for span.text + horizontal padding
            // if line_x > 0 and line_x + chip_w > avail_x, advance to next line and reset line_x = 0
            // else if line_x > 0, call ImGui.SameLine(0, 0)
            // draw small accented button labeled span.text (unique id "##link_<idx>")
            // on click, look up span.target_id in app.graph.index_by_id and call select_concept_card(app, t_idx, true, true, canvas_size)
            // advance line_x += chip_w + 4.0 and continue

        // if span.kind is .INLINE_CODE or .INLINE_MATH
            // resolve display text (span.text for code; resolve_math_texture fallback_txt for math)
            // measure pill width using mono font (code) or regular font (math) + 8px padding
            // wrap to next line if line_x > 0 and line_x + pill_w > avail_x
            // draw subtle rounded background rect behind text via window draw list, then render text
            // advance line_x += pill_w + 4.0 and continue

        // <~> Splits prose spans (TEXT, BOLD, ITALIC, HYPERLINK) into words for accurate line wrapping. <~>
        // push selected font (when non-null) and color
        // split span.text into word + trailing-space tokens preserving spaces between words
        for token: word_tokens {
            // measure token width with ImGui.CalcTextSize(token).x
            // if line_x > 0 and line_x + token_w > avail_x
                // start new line (no SameLine), strip leading space on wrapped token, reset line_x = 0
            // else if line_x > 0
                // call ImGui.SameLine(0, 0)
            // draw token with ImGui.TextUnformatted (and subtle underline + tooltip URL if .HYPERLINK)
            // advance line_x += token_w
        }
        // pop font and color
    }
}

#scope_export

parse_inline_spans :: (text: string) -> [..] Inline_Span {
    spans: [..] Inline_Span;
    if text.count == 0 return spans;

    plain_start := 0;
    i := 0;

    flush_plain :: (text: string, start: int, end: int, spans: *[..] Inline_Span) {
        if end > start {
            array_add(spans, Inline_Span.{ kind = .TEXT, text = copy_string(slice(text, start, end - start)) });
        }
    }

    while i < text.count {
        // Bold **...**
        if i + 1 < text.count && text[i] == #char "*" && text[i + 1] == #char "*" {
            close := find_index_from_left(text, "**", i + 2);
            if close >= 0 {
                flush_plain(text, plain_start, i, *spans);
                array_add(*spans, Inline_Span.{ kind = .BOLD, text = copy_string(slice(text, i + 2, close - (i + 2))) });
                i = close + 2;
                plain_start = i;
                continue;
            }
        }
        // Concept link [[id]] or [[id|alias]]
        if i + 1 < text.count && text[i] == #char "[" && text[i + 1] == #char "[" {
            close := find_index_from_left(text, "]]", i + 2);
            if close >= 0 {
                flush_plain(text, plain_start, i, *spans);
                // <~> Supports optional Obsidian alias syntax [[target-id|Display Label]]. <~>
                // extract inner slice between "[[" and "]]"
                // if inner contains "|", split into target_id (left) and display label (right)
                // else use inner for both target_id and display label
                // append Inline_Span with kind = .CONCEPT_LINK, text = label, target_id = target_id
                i = close + 2;
                plain_start = i;
                continue;
            }
        }
        // <~> Recognizes standard Markdown links [label](url) as styled hyperlink spans. <~>
        // if text[i] == '[' (single bracket) followed by matching "](" and ")"
            // flush pending plain text before i
            // append Inline_Span with kind = .HYPERLINK, text = label, target_id = url
            // advance i past ")" and update plain_start = i; continue
        // Inline code `...`
        if text[i] == #char "`" {
            close := find_index_from_left(text, #char "`", i + 1);
            if close >= 0 {
                flush_plain(text, plain_start, i, *spans);
                array_add(*spans, Inline_Span.{ kind = .INLINE_CODE, text = copy_string(slice(text, i + 1, close - (i + 1))) });
                i = close + 1;
                plain_start = i;
                continue;
            }
        }
        // Inline math $...$
        if text[i] == #char "$" {
            close := find_index_from_left(text, #char "$", i + 1);
            if close > i + 1 {
                flush_plain(text, plain_start, i, *spans);
                array_add(*spans, Inline_Span.{ kind = .INLINE_MATH, text = copy_string(slice(text, i + 1, close - (i + 1))) });
                i = close + 1;
                plain_start = i;
                continue;
            }
        }
        // Italic *...*
        if text[i] == #char "*" {
            close := find_index_from_left(text, #char "*", i + 1);
            if close > i + 1 {
                flush_plain(text, plain_start, i, *spans);
                array_add(*spans, Inline_Span.{ kind = .ITALIC, text = copy_string(slice(text, i + 1, close - (i + 1))) });
                i = close + 1;
                plain_start = i;
                continue;
            }
        }
        i += 1;
    }

    flush_plain(text, plain_start, text.count, *spans);
    return spans;
}

parse_markdown_blocks :: (source: string) -> [..] Rich_Block {
    result: [..] Rich_Block;
    if trim(source).count == 0 return result;

    lines := split(source, "\n");
    in_code_fence := false;
    in_math_fence := false;
    code_lang := "";
    fence_buf: String_Builder;
    para_buf: String_Builder;

    flush_para :: (para_buf: *String_Builder, result: *[..] Rich_Block) {
        if builder_string_length(para_buf) == 0 return;
        txt := builder_to_string(para_buf);
        blk: Rich_Block;
        blk.kind = .PARAGRAPH;
        blk.raw_text = txt;
        blk.spans = parse_inline_spans(txt);
        array_add(result, blk);
    }

    for raw_line: lines {
        line := trim_right(raw_line, "\r");
        trimmed := trim(line);

        if in_code_fence {
            if starts_with(trimmed, "```") {
                blk: Rich_Block;
                blk.kind = .CODE_BLOCK;
                blk.language = code_lang;
                blk.raw_text = builder_to_string(*fence_buf);
                array_add(*result, blk);
                in_code_fence = false;
                code_lang = "";
            } else {
                append(*fence_buf, line);
                append(*fence_buf, "\n");
            }
            continue;
        }

        if in_math_fence {
            if trimmed == "$$" {
                blk: Rich_Block;
                blk.kind = .DISPLAY_MATH;
                blk.raw_text = builder_to_string(*fence_buf);
                array_add(*result, blk);
                in_math_fence = false;
            } else {
                append(*fence_buf, line);
                append(*fence_buf, "\n");
            }
            continue;
        }

        if starts_with(trimmed, "```") {
            flush_para(*para_buf, *result);
            in_code_fence = true;
            code_lang = copy_string(trim(slice(trimmed, 3, trimmed.count - 3)));
            reset(*fence_buf);
            continue;
        }

        if starts_with(trimmed, "$$") {
            flush_para(*para_buf, *result);
            if trimmed.count >= 4 && ends_with(trimmed, "$$") {
                blk: Rich_Block;
                blk.kind = .DISPLAY_MATH;
                blk.raw_text = copy_string(trim(slice(trimmed, 2, trimmed.count - 4)));
                array_add(*result, blk);
            } else {
                in_math_fence = true;
                reset(*fence_buf);
            }
            continue;
        }

        if trimmed.count == 0 {
            flush_para(*para_buf, *result);
            continue;
        }

        if trimmed == "---" || trimmed == "***" {
            flush_para(*para_buf, *result);
            array_add(*result, Rich_Block.{ kind = .HORIZONTAL_RULE });
            continue;
        }

        if starts_with(trimmed, "#### ") || starts_with(trimmed, "### ") || starts_with(trimmed, "## ") || starts_with(trimmed, "# ") {
            flush_para(*para_buf, *result);
            // count leading '#' up to 4 (clamp display level to 1..3), skip following space
            // build Rich_Block with kind = .HEADING, heading_level = level, raw_text = body, spans = parse_inline_spans(body)
            // append block to result and continue
        }

        // <~> Recognizes numbered list items ("1. ", "2. ", etc.) alongside bullet items. <~>
        // check if trimmed starts with one or more ASCII digits immediately followed by ". "
            // flush pending paragraph
            // parse integer prefix into list_index and slice item body after ". "
            // append Rich_Block with kind = .NUMBERED_ITEM, list_index, raw_text = body, spans = parse_inline_spans(body)
            // continue

        if starts_with(trimmed, "- ") || starts_with(trimmed, "* ") {
            flush_para(*para_buf, *result);
            body := copy_string(slice(trimmed, 2, trimmed.count - 2));
            blk: Rich_Block;
            blk.kind = .BULLET_ITEM;
            blk.raw_text = body;
            blk.spans = parse_inline_spans(body);
            array_add(*result, blk);
            continue;
        }

        if starts_with(trimmed, "> ") {
            flush_para(*para_buf, *result);
            body := copy_string(slice(trimmed, 2, trimmed.count - 2));
            blk: Rich_Block;
            blk.kind = .BLOCKQUOTE;
            blk.raw_text = body;
            blk.spans = parse_inline_spans(body);
            array_add(*result, blk);
            continue;
        }

        if builder_string_length(*para_buf) > 0 append(*para_buf, " ");
        append(*para_buf, trimmed);
    }

    flush_para(*para_buf, *result);
    return result;
}

// <~>
// Parses node.raw_body into unified Markdown blocks and computes an FNV-1a
// content hash for change tracking across live reloads.
// <~>
parse_node_markdown_content :: (node: *Concept_Node) {
    // reset node.parsed.body_blocks
    // parse node.raw_body via parse_markdown_blocks into node.parsed.body_blocks
    // compute 64-bit FNV-1a hash (offset basis 14695981039346656037) over node.raw_body into node.parsed.content_hash
}

resolve_math_texture :: (cache: *Math_Renderer_Cache, latex: string, is_display: bool) -> *Math_Texture_Entry {
    key: u64 = 14695981039346656037;
    key = fnv1a_hash_update(key, latex);
    key ^= ifx is_display then cast(u64) 1 else cast(u64) 0;

    existing := table_find_pointer(*cache.entries, key);
    if existing return existing;

    entry: Math_Texture_Entry;
    entry.latex_source = copy_string(latex);
    entry.is_display = is_display;
    entry.status = .FAILED;
    entry.fallback_txt = format_latex_fallback(latex);
    return table_set(*cache.entries, key, entry);
}

// <~>
// Draws parsed Markdown blocks inside the docked Card Reader using real heading
// fonts, monospace code containers with computed height, and accented blockquotes.
// <~>
render_rich_blocks :: (app: *App_State, blocks: [] Rich_Block, canvas_size: Vector2) {
    for block, blk_idx: blocks {
        // dispatch on block.kind:
        // case .HEADING
            // select heading font from app.fonts (h1, h2, or h3; fallback to default)
            // push heading font and cyan accent color (0.56, 0.85, 0.96, 1.0)
            // call render_inline_spans(app, block.spans, canvas_size)
            // pop color and font; add subtle bottom divider under H1/H2 and 6px vertical spacing
        // case .PARAGRAPH
            // call render_inline_spans(app, block.spans, canvas_size)
            // add 6px vertical spacing
        // case .BULLET_ITEM
            // indent 16px, draw bullet glyph "• ", call ImGui.SameLine(0, 0), render_inline_spans, unindent 16px
        // case .NUMBERED_ITEM
            // indent 16px, draw "<block.list_index>. ", call ImGui.SameLine(0, 0), render_inline_spans, unindent 16px
        // case .CODE_BLOCK
            // count lines in block.raw_text to size child box height cleanly (clamped to 44..360px, with HorizontalScrollbar)
            // show optional muted block.language header label inside darker child container (0.078, 0.090, 0.110, 1.0)
            // push app.fonts.mono (when loaded) and render block.raw_text via TextUnformatted
            // pop font, end child, add 6px vertical spacing
        // case .BLOCKQUOTE
            // record cursor start Y, indent 14px, push muted blue-gray color, render_inline_spans, unindent 14px
            // draw 3px vertical accent bar on left edge from start Y to end Y via window draw list
            // add 4px vertical spacing
        // case .DISPLAY_MATH
            // resolve math entry via resolve_math_texture(*app.math_cache, block.raw_text, true)
            // draw mint-tinted centered/indented formula box showing entry.fallback_txt
            // add 6px vertical spacing
        // case .HORIZONTAL_RULE
            // add 4px spacing, call ImGui.Separator(), add 4px spacing
    }
}

// <~>
// Renders the docked right-hand Card Reader pane pinned below the toolbar,
// replacing the old floating ImGui popup windows. Includes Back/Forward history,
// wrapping relationship chips, unified Markdown rendering, and a left drag splitter.
// <~>
render_card_reader_pane :: (app: *App_State, pane_pos: Vector2, pane_size: Vector2, canvas_size: Vector2) {
    // return early if !app.reader.is_open

    // <~> Left-edge vertical resize splitter overlays the seam between graph canvas and Card Reader. <~>
    // place 6px-wide invisible drag handle centered on pane_pos.x
    // show ResizeEW cursor and subtle accent highlight line on hover or active drag
    // while dragging left mouse button, update app.reader.width -= io.MouseDelta.x clamped to 300.0..760.0

    // position fixed borderless ImGui window at pane_pos with size pane_size
    // use clean dark card background (0.110, 0.122, 0.149, 1.0) and 1px left border line

    // top navigation bar pinned inside reader:
    // render "<" Back button (disabled when history_pos <= 0); on click call navigate_reader_history(app, -1, canvas_size)
    // render ">" Forward button (disabled when history_pos + 1 >= history.count); on click call navigate_reader_history(app, +1, canvas_size)
    // right-align "Focus" button (centers graph on selected node) and "x" close button (sets app.reader.is_open = false)
    // draw horizontal separator

    // empty selection state
    // if app.reader.selected_node_idx < 0 or out of bounds
        // show centered muted text "Select a concept from the sidebar or graph"
        // end reader ImGui window and return

    // look up node = *app.graph.nodes[app.reader.selected_node_idx]

    // card header section
    // render node.title using app.fonts.h1 (or bold fallback)
    // render metadata row showing domain, role, depth_tier, relative path, and ".md" / ".yaml (read-only)" pill

    // <~> Wrapping chip bar lays out Prerequisites, Composed Of, and Related badges without horizontal clipping. <~>
    // helper render_wrapped_chips(label, ids, color):
        // skip if ids is empty
        // draw muted label prefix and track line_x against GetContentRegionAvail().x
        // for each ref_id, wrap to next line before drawing chip button if line_x + chip_w > avail_x
        // clicking a chip looks up ref_id in app.graph.index_by_id and calls select_concept_card(app, t_idx, true, true, canvas_size)
    // call render_wrapped_chips for prerequisites (blue), composed_of (amber), and related (violet)
    // draw horizontal separator

    // scrollable Markdown body region filling remaining height
    // begin child "##ReaderBody" with vertical scrollbar
    // if app.reader.scroll_to_top is true, call ImGui.SetScrollY(0.0) and clear app.reader.scroll_to_top
    // if node.parsed.body_blocks.count > 0
        // call render_rich_blocks(app, node.parsed.body_blocks, canvas_size)
    // else
        // show muted text "(No content yet — edit this file to see live updates)"
    // end child and end reader ImGui window
}
