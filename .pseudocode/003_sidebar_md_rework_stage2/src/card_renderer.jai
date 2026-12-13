#import "Basic";
#import "String";
#import "Hash";
#import "Hash_Table";
#import "ImGui";
#import "File";
#import "File_Utilities";

#scope_file

card_rgba_u32 :: (r: u8, g: u8, b: u8, a: u8 = 255) -> u32 {
    return (cast(u32) a << 24) | (cast(u32) b << 16) | (cast(u32) g << 8) | cast(u32) r;
}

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

split_word_tokens :: (text: string) -> [..] string {
    tokens: [..] string;
    i := 0;
    while i < text.count {
        start := i;
        while i < text.count && text[i] == #char " " i += 1;
        while i < text.count && text[i] != #char " " i += 1;
        while i < text.count && text[i] == #char " " i += 1;
        if i > start {
            array_add(*tokens, slice(text, start, i - start));
        }
    }
    return tokens;
}

render_inline_spans :: (app: *App_State, spans: [] Inline_Span, canvas_size: Vector2, inherit_font := false, inherit_color := false) {
    if spans.count == 0 return;

    avail_x := max(ImGui.GetContentRegionAvail().x, 40.0);
    line_x := 0.0;
    dl := ImGui.GetWindowDrawList();

    for span, idx: spans {
        if span.kind == .CONCEPT_LINK {
            chip_w := ImGui.CalcTextSize(span.text).x + 12.0;
            if line_x > 0.0 && line_x + chip_w > avail_x {
                line_x = 0.0;
            } else if line_x > 0.0 {
                ImGui.SameLine(0, 0);
            }

            ImGui.PushStyleColor(.Button, .{0.16, 0.30, 0.42, 0.90});
            ImGui.PushStyleColor(.ButtonHovered, .{0.22, 0.42, 0.58, 1.0});
            ImGui.PushStyleColor(.Text, .{0.60, 0.88, 1.0, 1.0});
            btn_label := temp_c_string(tprint("%##link_%", span.text, idx));
            if ImGui.SmallButton(btn_label) {
                t_idx, ok := table_find(*app.graph.index_by_id, span.target_id);
                if ok {
                    select_concept_card(app, t_idx, true, true, canvas_size);
                }
            }
            ImGui.PopStyleColor(3);
            line_x += chip_w + 4.0;
            continue;
        }

        if span.kind == .INLINE_CODE || span.kind == .INLINE_MATH {
            display_txt := span.text;
            pill_font: *ImGui.ImFont = null;
            txt_col := Vector4.{0.96, 0.78, 0.45, 1.0};
            bg_col := card_rgba_u32(42, 47, 58, 220);

            if span.kind == .INLINE_CODE {
                if !inherit_font pill_font = app.fonts.mono;
            } else {
                entry := resolve_math_texture(*app.math_cache, span.text, false);
                display_txt = entry.fallback_txt;
                txt_col = .{0.58, 0.94, 0.78, 1.0};
                bg_col = card_rgba_u32(30, 52, 48, 220);
            }

            if pill_font ImGui.PushFont(pill_font);
            txt_sz := ImGui.CalcTextSize(display_txt);
            pill_w := txt_sz.x + 8.0;

            if line_x > 0.0 && line_x + pill_w > avail_x {
                line_x = 0.0;
            } else if line_x > 0.0 {
                ImGui.SameLine(0, 0);
            }

            pos := ImGui.GetCursorScreenPos();
            dl.AddRectFilled(dl, .{pos.x, pos.y - 1.0}, .{pos.x + pill_w, pos.y + txt_sz.y + 1.0}, bg_col, 4.0);
            ImGui.SetCursorScreenPos(.{pos.x + 4.0, pos.y});
            ImGui.PushStyleColor(.Text, txt_col);
            ImGui.TextUnformatted(display_txt);
            ImGui.PopStyleColor();
            ImGui.SameLine(0, 0);
            ImGui.Dummy(.{4.0, 0.0});
            if pill_font ImGui.PopFont();

            line_x += pill_w + 4.0;
            continue;
        }

        span_font: *ImGui.ImFont = null;
        if !inherit_font {
            if span.kind == .BOLD {
                span_font = app.fonts.bold;
            } else if span.kind == .ITALIC {
                span_font = app.fonts.italic;
            }
        }

        pushed_color := false;
        if !inherit_color || span.kind == .HYPERLINK {
            col := Vector4.{0.88, 0.90, 0.94, 1.0};
            if span.kind == .BOLD      col = .{0.98, 0.99, 1.00, 1.0};
            if span.kind == .ITALIC    col = .{0.74, 0.84, 0.96, 1.0};
            if span.kind == .HYPERLINK col = .{0.45, 0.78, 0.98, 1.0};
            ImGui.PushStyleColor(.Text, col);
            pushed_color = true;
        }
        if span_font ImGui.PushFont(span_font);

        word_tokens := split_word_tokens(span.text);
        defer array_reset(*word_tokens);

        for raw_tok: word_tokens {
            tok := raw_tok;
            tok_w := ImGui.CalcTextSize(tok).x;

            if line_x > 0.0 && line_x + tok_w > avail_x {
                tok = trim_left(tok, " ");
                if tok.count == 0 continue;
                tok_w = ImGui.CalcTextSize(tok).x;
                line_x = 0.0;
            } else if line_x > 0.0 {
                ImGui.SameLine(0, 0);
            }

            ImGui.TextUnformatted(tok);
            if span.kind == .HYPERLINK {
                rmin := ImGui.GetItemRectMin();
                rmax := ImGui.GetItemRectMax();
                dl.AddLine(dl, .{rmin.x, rmax.y}, .{rmax.x, rmax.y}, card_rgba_u32(115, 198, 250, 180), 1.0);
                if ImGui.IsItemHovered() && span.target_id.count > 0 {
                    ImGui.SetTooltip("%", span.target_id);
                }
            }
            line_x += tok_w;
        }

        if span_font ImGui.PopFont();
        if pushed_color ImGui.PopStyleColor();
    }
}

render_wrapped_chips :: (app: *App_State, label: string, ids: [] string, btn_col: Vector4, canvas_size: Vector2) {
    if ids.count == 0 return;

    avail_x := max(ImGui.GetContentRegionAvail().x, 60.0);
    ImGui.TextColored(.{0.58, 0.64, 0.74, 1.0}, "%", label);
    line_x := ImGui.CalcTextSize(label).x + 6.0;

    ImGui.PushStyleColor(.Button, btn_col);
    ImGui.PushStyleColor(.ButtonHovered, .{min(btn_col.x + 0.12, 1.0), min(btn_col.y + 0.12, 1.0), min(btn_col.z + 0.12, 1.0), 1.0});
    for ref_id, i: ids {
        chip_w := ImGui.CalcTextSize(ref_id).x + 14.0;
        if line_x > 0.0 && line_x + chip_w > avail_x {
            line_x = 0.0;
        } else if line_x > 0.0 {
            ImGui.SameLine(0, 4);
        }

        chip_label := temp_c_string(tprint("%##chip_%_%", ref_id, label, i));
        if ImGui.SmallButton(chip_label) {
            t_idx, ok := table_find(*app.graph.index_by_id, ref_id);
            if ok {
                select_concept_card(app, t_idx, true, true, canvas_size);
            }
        }
        line_x += chip_w + 4.0;
    }
    ImGui.PopStyleColor(2);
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
                inner := slice(text, i + 2, close - (i + 2));
                pipe := find_index_from_left(inner, #char "|");
                target_id: string;
                label: string;
                if pipe >= 0 {
                    target_id = copy_string(trim(slice(inner, 0, pipe)));
                    label = copy_string(trim(slice(inner, pipe + 1, inner.count - pipe - 1)));
                    if label.count == 0 label = copy_string(target_id);
                } else {
                    target_id = copy_string(trim(inner));
                    label = copy_string(target_id);
                }
                array_add(*spans, Inline_Span.{ kind = .CONCEPT_LINK, text = label, target_id = target_id });
                i = close + 2;
                plain_start = i;
                continue;
            }
        }
        // Markdown hyperlink [label](url)
        if text[i] == #char "[" {
            mid := find_index_from_left(text, "](", i + 1);
            if mid > i + 1 {
                end_paren := find_index_from_left(text, #char ")", mid + 2);
                if end_paren > mid + 2 {
                    flush_plain(text, plain_start, i, *spans);
                    label := copy_string(slice(text, i + 1, mid - (i + 1)));
                    url := copy_string(slice(text, mid + 2, end_paren - (mid + 2)));
                    array_add(*spans, Inline_Span.{ kind = .HYPERLINK, text = label, target_id = url });
                    i = end_paren + 1;
                    plain_start = i;
                    continue;
                }
            }
        }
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
            hashes := 0;
            while hashes < trimmed.count && hashes < 4 && trimmed[hashes] == #char "#" {
                hashes += 1;
            }
            level := clamp(hashes, 1, 3);
            body := copy_string(trim(slice(trimmed, hashes + 1, trimmed.count - hashes - 1)));
            blk: Rich_Block;
            blk.kind = .HEADING;
            blk.heading_level = level;
            blk.raw_text = body;
            blk.spans = parse_inline_spans(body);
            array_add(*result, blk);
            continue;
        }

        // Numbered list item ("1. ", "2. ", ...)
        digit_end := 0;
        while digit_end < trimmed.count && trimmed[digit_end] >= #char "0" && trimmed[digit_end] <= #char "9" {
            digit_end += 1;
        }
        if digit_end > 0 && digit_end + 1 < trimmed.count && trimmed[digit_end] == #char "." && trimmed[digit_end + 1] == #char " " {
            flush_para(*para_buf, *result);
            num := 0;
            for d: 0..digit_end-1 {
                num = num * 10 + cast(int)(trimmed[d] - #char "0");
            }
            body := copy_string(slice(trimmed, digit_end + 2, trimmed.count - digit_end - 2));
            blk: Rich_Block;
            blk.kind = .NUMBERED_ITEM;
            blk.list_index = num;
            blk.raw_text = body;
            blk.spans = parse_inline_spans(body);
            array_add(*result, blk);
            continue;
        }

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

parse_node_markdown_content :: (node: *Concept_Node) {
    array_reset(*node.parsed.body_blocks);
    node.parsed.body_blocks = parse_markdown_blocks(node.raw_body);
    // 64-bit FNV-1a offset basis
    node.parsed.content_hash = fnv1a_hash_update(14695981039346656037, node.raw_body);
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

render_rich_blocks :: (app: *App_State, blocks: [] Rich_Block, canvas_size: Vector2) {
    for block, blk_idx: blocks {
        if block.kind == {
            case .HEADING;
                h_font: *ImGui.ImFont = null;
                if block.heading_level == 1      h_font = app.fonts.h1;
                else if block.heading_level == 2 h_font = app.fonts.h2;
                else                             h_font = app.fonts.h3;

                if h_font ImGui.PushFont(h_font);
                ImGui.PushStyleColor(.Text, .{0.56, 0.85, 0.96, 1.0});
                render_inline_spans(app, block.spans, canvas_size, inherit_font = (h_font != null), inherit_color = true);
                ImGui.PopStyleColor();
                if h_font ImGui.PopFont();

                if block.heading_level <= 2 {
                    ImGui.Separator();
                }
                ImGui.Dummy(.{0, 6});

            case .PARAGRAPH;
                render_inline_spans(app, block.spans, canvas_size);
                ImGui.Dummy(.{0, 6});

            case .BULLET_ITEM;
                ImGui.Indent(16.0);
                ImGui.TextUnformatted("• ");
                ImGui.SameLine(0, 0);
                render_inline_spans(app, block.spans, canvas_size);
                ImGui.Unindent(16.0);

            case .NUMBERED_ITEM;
                ImGui.Indent(16.0);
                ImGui.Text("%. ", block.list_index);
                ImGui.SameLine(0, 0);
                render_inline_spans(app, block.spans, canvas_size);
                ImGui.Unindent(16.0);

            case .CODE_BLOCK;
                line_count := 1;
                for i: 0..block.raw_text.count-1 {
                    if block.raw_text[i] == #char "\n" line_count += 1;
                }
                header_h := ifx block.language.count > 0 then 20.0 else 0.0;
                box_h := clamp(cast(float) line_count * 18.0 + 18.0 + header_h, 44.0, 360.0);

                ImGui.PushStyleColor(.ChildBg, .{0.078, 0.090, 0.110, 1.0});
                child_id := temp_c_string(tprint("##code_%", blk_idx));
                if ImGui.BeginChild(child_id, .{0, box_h}, true, .HorizontalScrollbar) {
                    if block.language.count > 0 {
                        ImGui.TextColored(.{0.48, 0.56, 0.68, 1.0}, "%", block.language);
                        ImGui.Separator();
                    }
                    if app.fonts.mono ImGui.PushFont(app.fonts.mono);
                    ImGui.TextColored(.{0.86, 0.90, 0.96, 1.0}, "%", block.raw_text);
                    if app.fonts.mono ImGui.PopFont();
                }
                ImGui.EndChild();
                ImGui.PopStyleColor();
                ImGui.Dummy(.{0, 6});

            case .BLOCKQUOTE;
                start_pos := ImGui.GetCursorScreenPos();
                ImGui.Indent(14.0);
                ImGui.PushStyleColor(.Text, .{0.66, 0.75, 0.86, 1.0});
                render_inline_spans(app, block.spans, canvas_size, inherit_color = true);
                ImGui.PopStyleColor();
                ImGui.Unindent(14.0);
                end_pos := ImGui.GetCursorScreenPos();
                dl := ImGui.GetWindowDrawList();
                dl.AddRectFilled(dl, .{start_pos.x + 2.0, start_pos.y}, .{start_pos.x + 5.0, max(end_pos.y - 2.0, start_pos.y + 14.0)}, card_rgba_u32(86, 207, 225, 200), 1.5);
                ImGui.Dummy(.{0, 4});

            case .DISPLAY_MATH;
                entry := resolve_math_texture(*app.math_cache, block.raw_text, true);
                ImGui.PushStyleColor(.ChildBg, .{0.095, 0.145, 0.140, 1.0});
                math_id := temp_c_string(tprint("##math_%", blk_idx));
                if ImGui.BeginChild(math_id, .{0, 46.0}, true) {
                    ImGui.Indent(12.0);
                    ImGui.TextColored(.{0.62, 0.96, 0.80, 1.0}, "%", entry.fallback_txt);
                    ImGui.Unindent(12.0);
                }
                ImGui.EndChild();
                ImGui.PopStyleColor();
                ImGui.Dummy(.{0, 6});

            case .HORIZONTAL_RULE;
                ImGui.Dummy(.{0, 4});
                ImGui.Separator();
                ImGui.Dummy(.{0, 4});
        }
    }
}

render_card_reader_pane :: (app: *App_State, pane_pos: Vector2, pane_size: Vector2, canvas_size: Vector2) {
    if !app.reader.is_open return;

    // Left-edge vertical resize splitter
    splitter_x := pane_pos.x - 3.0;
    ImGui.SetNextWindowPos(.{splitter_x, pane_pos.y});
    ImGui.SetNextWindowSize(.{6.0, pane_size.y});
    split_flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoCollapse | .NoSavedSettings | .NoBackground;
    ImGui.PushStyleVar(.WindowPadding, .{0, 0});
    ImGui.Begin("##ReaderSplitter", null, split_flags);
    ImGui.PopStyleVar();

    ImGui.InvisibleButton("##ReaderSplitBtn", .{6.0, pane_size.y});
    hovered := ImGui.IsItemHovered();
    active := ImGui.IsItemActive();
    if hovered || active {
        ImGui.SetMouseCursor(.ResizeEW);
        sdl := ImGui.GetWindowDrawList();
        sdl.AddLine(sdl, .{pane_pos.x, pane_pos.y}, .{pane_pos.x, pane_pos.y + pane_size.y}, card_rgba_u32(86, 207, 225, 220), 2.0);
    }
    if active && ImGui.IsMouseDragging(.Left, 0.0) {
        io := ImGui.GetIO();
        app.reader.width = clamp(app.reader.width - io.MouseDelta.x, 300.0, 760.0);
    }
    ImGui.End();

    ImGui.SetNextWindowPos(pane_pos);
    ImGui.SetNextWindowSize(pane_size);
    win_flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoCollapse | .NoSavedSettings | .NoScrollbar;

    ImGui.PushStyleVar(.WindowPadding, .{14, 10});
    ImGui.PushStyleColor(.WindowBg, .{0.110, 0.122, 0.149, 1.0});
    ImGui.Begin("##CardReader", null, win_flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

    // Left border divider
    dl := ImGui.GetWindowDrawList();
    dl.AddLine(dl, .{pane_pos.x, pane_pos.y}, .{pane_pos.x, pane_pos.y + pane_size.y}, card_rgba_u32(46, 54, 68, 255), 1.0);

    // Top navigation bar
    can_back := app.reader.history_pos > 0;
    can_fwd  := app.reader.history_pos >= 0 && app.reader.history_pos + 1 < app.reader.history.count;

    if !can_back ImGui.PushStyleVar(.Alpha, 0.45);
    if ImGui.SmallButton("<##ReaderBack") && can_back {
        navigate_reader_history(app, -1, canvas_size);
    }
    if !can_back ImGui.PopStyleVar();

    ImGui.SameLine(0, 4);
    if !can_fwd ImGui.PushStyleVar(.Alpha, 0.45);
    if ImGui.SmallButton(">##ReaderFwd") && can_fwd {
        navigate_reader_history(app, 1, canvas_size);
    }
    if !can_fwd ImGui.PopStyleVar();

    has_sel := app.reader.selected_node_idx >= 0 && app.reader.selected_node_idx < app.graph.nodes.count;
    right_x := max(pane_size.x - 92.0, 90.0);
    ImGui.SameLine(right_x);
    if !has_sel ImGui.PushStyleVar(.Alpha, 0.45);
    if ImGui.SmallButton("Focus##ReaderFocus") && has_sel {
        center_canvas_on_node(app, *app.graph.nodes[app.reader.selected_node_idx], canvas_size);
    }
    if !has_sel ImGui.PopStyleVar();

    ImGui.SameLine(0, 6);
    if ImGui.SmallButton("x##ReaderClose") {
        app.reader.is_open = false;
    }

    ImGui.Separator();

    if !has_sel {
        avail := ImGui.GetContentRegionAvail();
        msg := "Select a concept from the sidebar or graph";
        msg_sz := ImGui.CalcTextSize(msg);
        ImGui.SetCursorPos(.{max((avail.x - msg_sz.x) * 0.5, 8.0), max(avail.y * 0.4, 24.0)});
        ImGui.TextColored(.{0.55, 0.62, 0.72, 1.0}, "%", msg);
        ImGui.End();
        return;
    }

    node := *app.graph.nodes[app.reader.selected_node_idx];

    // Card header section
    title_font := ifx app.fonts.h1 then app.fonts.h1 else app.fonts.bold;
    if title_font ImGui.PushFont(title_font);
    ImGui.TextColored(.{0.94, 0.96, 1.0, 1.0}, "%", node.title);
    if title_font ImGui.PopFont();

    // Metadata row
    meta_parts: String_Builder;
    if node.domain.count > 0     append(*meta_parts, node.domain);
    if node.role.count > 0 {
        if builder_string_length(*meta_parts) > 0 append(*meta_parts, "  |  ");
        append(*meta_parts, node.role);
    }
    if node.depth_tier.count > 0 {
        if builder_string_length(*meta_parts) > 0 append(*meta_parts, "  |  ");
        append(*meta_parts, node.depth_tier);
    }
    if node.rel_path.count > 0 {
        if builder_string_length(*meta_parts) > 0 append(*meta_parts, "  |  ");
        append(*meta_parts, node.rel_path);
    }
    meta_str := builder_to_string(*meta_parts);
    defer free(meta_str);
    if meta_str.count > 0 {
        ImGui.TextColored(.{0.58, 0.65, 0.76, 1.0}, "%", meta_str);
        ImGui.SameLine(0, 8);
    }
    fmt_pill := ifx node.format == .MARKDOWN then ".md" else ".yaml (read-only)";
    fmt_col := ifx node.format == .MARKDOWN then Vector4.{0.48, 0.84, 0.96, 1.0} else Vector4.{0.92, 0.74, 0.44, 1.0};
    ImGui.TextColored(fmt_col, "[%]", fmt_pill);

    ImGui.Spacing();

    render_wrapped_chips(app, "Prerequisites:", node.prerequisites, .{0.16, 0.34, 0.48, 0.9}, canvas_size);
    render_wrapped_chips(app, "Composed Of:", node.composed_of, .{0.46, 0.28, 0.14, 0.9}, canvas_size);
    render_wrapped_chips(app, "Related:", node.related, .{0.30, 0.24, 0.42, 0.9}, canvas_size);

    ImGui.Separator();

    // Scrollable Markdown body
    ImGui.BeginChild("##ReaderBody", .{0, 0}, false);
    if app.reader.scroll_to_top {
        ImGui.SetScrollY(0.0);
        app.reader.scroll_to_top = false;
    }

    if node.parsed.body_blocks.count > 0 {
        render_rich_blocks(app, node.parsed.body_blocks, canvas_size);
    } else {
        ImGui.Spacing();
        ImGui.TextColored(.{0.52, 0.58, 0.68, 1.0}, "(No content yet — edit this file to see live updates)");
    }
    ImGui.EndChild();

    ImGui.End();
}
