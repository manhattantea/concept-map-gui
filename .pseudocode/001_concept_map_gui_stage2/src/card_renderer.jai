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

render_inline_spans :: (app: *App_State, spans: [] Inline_Span) {
    if spans.count == 0 return;

    // Render spans inline on a single wrapped flow
    for span, idx: spans {
        if idx > 0 ImGui.SameLine(0, 0);

        if span.kind == {
            case .TEXT;
                ImGui.TextWrapped("%", span.text);
            case .BOLD;
                ImGui.TextColored(.{0.98, 0.99, 1.0, 1.0}, "%", span.text);
            case .ITALIC;
                ImGui.TextColored(.{0.82, 0.87, 0.96, 1.0}, "%", span.text);
            case .INLINE_CODE;
                ImGui.TextColored(.{0.96, 0.78, 0.45, 1.0}, "`%`", span.text);
            case .INLINE_MATH;
                entry := resolve_math_texture(*app.math_cache, span.text, false);
                ImGui.TextColored(.{0.62, 0.92, 0.78, 1.0}, "%", entry.fallback_txt);
            case .CONCEPT_LINK;
                label := temp_c_string(tprint("%##link_%", span.text, idx));
                ImGui.PushStyleColor(.Button, .{0.16, 0.25, 0.34, 1.0});
                ImGui.PushStyleColor(.ButtonHovered, .{0.22, 0.36, 0.48, 1.0});
                if ImGui.SmallButton(label) {
                    t_idx, found := table_find(*app.graph.index_by_id, span.target_id);
                    if found && t_idx >= 0 && t_idx < app.graph.nodes.count {
                        target := *app.graph.nodes[t_idx];
                        if !target.is_external {
                            target.card.is_open = true;
                            target.card.bring_to_front = true;
                        }
                        app.canvas.pan_offset = .{ -target.pos.x, -target.pos.y };
                    }
                }
                ImGui.PopStyleColor(2);
        }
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
        // Concept link [[id]]
        if i + 1 < text.count && text[i] == #char "[" && text[i + 1] == #char "[" {
            close := find_index_from_left(text, "]]", i + 2);
            if close >= 0 {
                flush_plain(text, plain_start, i, *spans);
                id := copy_string(slice(text, i + 2, close - (i + 2)));
                array_add(*spans, Inline_Span.{ kind = .CONCEPT_LINK, text = id, target_id = id });
                i = close + 2;
                plain_start = i;
                continue;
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

        if starts_with(trimmed, "### ") || starts_with(trimmed, "## ") || starts_with(trimmed, "# ") {
            flush_para(*para_buf, *result);
            level := 1;
            if starts_with(trimmed, "### ") level = 3;
            else if starts_with(trimmed, "## ") level = 2;
            body := copy_string(slice(trimmed, level + 1, trimmed.count - (level + 1)));
            blk: Rich_Block;
            blk.kind = .HEADING;
            blk.heading_level = level;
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
    array_reset(*node.parsed.definition_blocks);
    array_reset(*node.parsed.mechanics_blocks);
    array_reset(*node.parsed.rules_blocks);
    array_reset(*node.parsed.notes_blocks);

    node.parsed.definition_blocks = parse_markdown_blocks(node.definition);
    node.parsed.mechanics_blocks  = parse_markdown_blocks(node.mechanics);
    for rule: node.rules {
        array_add(*node.parsed.rules_blocks, parse_markdown_blocks(rule));
    }
    node.parsed.notes_blocks = parse_markdown_blocks(node.notes);

    h: u64 = 14695981039346656037;
    h = fnv1a_hash_update(h, node.definition);
    h = fnv1a_hash_update(h, node.mechanics);
    for rule: node.rules h = fnv1a_hash_update(h, rule);
    h = fnv1a_hash_update(h, node.notes);
    node.parsed.content_hash = h;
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

render_rich_blocks :: (app: *App_State, blocks: [] Rich_Block) {
    for block: blocks {
        if block.kind == {
            case .HEADING;
                scale := 1.08;
                if block.heading_level == 1 scale = 1.35;
                else if block.heading_level == 2 scale = 1.20;
                ImGui.SetWindowFontScale(scale);
                ImGui.PushStyleColor(.Text, .{0.56, 0.85, 0.96, 1.0});
                render_inline_spans(app, block.spans);
                ImGui.PopStyleColor();
                ImGui.SetWindowFontScale(1.0);
                ImGui.Dummy(.{0, 4});
            case .PARAGRAPH;
                render_inline_spans(app, block.spans);
                ImGui.Dummy(.{0, 4});
            case .BULLET_ITEM;
                ImGui.Indent(14.0);
                ImGui.TextUnformatted("• ");
                ImGui.SameLine(0, 0);
                render_inline_spans(app, block.spans);
                ImGui.Unindent(14.0);
            case .NUMBERED_ITEM;
                ImGui.Indent(14.0);
                ImGui.Text("%. ", block.list_index);
                ImGui.SameLine(0, 0);
                render_inline_spans(app, block.spans);
                ImGui.Unindent(14.0);
            case .CODE_BLOCK;
                ImGui.PushStyleColor(.ChildBg, .{0.078, 0.090, 0.110, 1.0});
                child_id := temp_c_string(tprint("##code_%", block.raw_text.data));
                ImGui.BeginChild(child_id, .{0, 0}, true);
                ImGui.TextWrapped("%", block.raw_text);
                ImGui.EndChild();
                ImGui.PopStyleColor();
                ImGui.Dummy(.{0, 4});
            case .BLOCKQUOTE;
                ImGui.Indent(12.0);
                ImGui.PushStyleColor(.Text, .{0.72, 0.78, 0.86, 1.0});
                render_inline_spans(app, block.spans);
                ImGui.PopStyleColor();
                ImGui.Unindent(12.0);
            case .DISPLAY_MATH;
                entry := resolve_math_texture(*app.math_cache, block.raw_text, true);
                ImGui.PushStyleColor(.Text, .{0.62, 0.92, 0.78, 1.0});
                ImGui.Indent(16.0);
                ImGui.TextWrapped("%", entry.fallback_txt);
                ImGui.Unindent(16.0);
                ImGui.PopStyleColor();
                ImGui.Dummy(.{0, 4});
            case .HORIZONTAL_RULE;
                ImGui.Dummy(.{0, 3});
                ImGui.Separator();
                ImGui.Dummy(.{0, 3});
        }
    }
}

render_open_cards :: (app: *App_State) {
    open_stagger := 0;

    for *node: app.graph.nodes {
        if !node.card.is_open || node.is_external continue;

        ImGui.SetNextWindowSizeConstraints(.{320, 220}, .{1400, 1000});
        if !node.card.has_pos {
            ImGui.SetNextWindowPos(.{820.0 + cast(float)(open_stagger % 6) * 28.0, 64.0 + cast(float)(open_stagger % 6) * 28.0}, .FirstUseEver);
            ImGui.SetNextWindowSize(node.card.window_size, .FirstUseEver);
            node.card.has_pos = true;
            open_stagger += 1;
        }
        if node.card.bring_to_front {
            ImGui.SetNextWindowFocus();
            node.card.bring_to_front = false;
        }

        win_title := temp_c_string(tprint("%###card_%", node.title, node.id));
        if ImGui.Begin(win_title, *node.card.is_open) {
            ImGui.TextColored(.{0.62, 0.72, 0.85, 1.0}, "%  |  %  |  %", node.domain, node.role, node.depth_tier);
            ImGui.SameLine(ImGui.GetWindowWidth() - 56.0);
            if ImGui.SmallButton("Fold") {
                node.card.is_open = false;
            }

            // Clickable relationship chips
            render_chips :: (app: *App_State, label: string, ids: [] string, color: Vector4) {
                if ids.count == 0 return;
                ImGui.TextDisabled("%:", label);
                for ref_id, i: ids {
                    ImGui.SameLine();
                    ImGui.PushStyleColor(.Button, color);
                    btn := temp_c_string(tprint("%##chip_%_%", ref_id, label, i));
                    if ImGui.SmallButton(btn) {
                        t_idx, found := table_find(*app.graph.index_by_id, ref_id);
                        if found && t_idx >= 0 && t_idx < app.graph.nodes.count {
                            target := *app.graph.nodes[t_idx];
                            if !target.is_external {
                                target.card.is_open = true;
                                target.card.bring_to_front = true;
                            }
                            app.canvas.pan_offset = .{ -target.pos.x, -target.pos.y };
                        }
                    }
                    ImGui.PopStyleColor();
                }
            }

            render_chips(app, "Prerequisites", node.prerequisites, .{0.16, 0.30, 0.42, 1.0});
            render_chips(app, "Composed Of",   node.composed_of,   .{0.42, 0.28, 0.16, 1.0});
            render_chips(app, "Related",       node.related,       .{0.28, 0.24, 0.36, 1.0});

            ImGui.Separator();

            scroll_id := temp_c_string(tprint("##scroll_%", node.id));
            ImGui.BeginChild(scroll_id, .{0, 0}, false);
            ImGui.PushTextWrapPos(0.0);

            ImGui.TextColored(.{0.34, 0.81, 0.88, 1.0}, "Definition");
            if node.parsed.definition_blocks.count > 0 {
                render_rich_blocks(app, node.parsed.definition_blocks);
            } else {
                ImGui.TextDisabled("(No definition yet)");
            }
            ImGui.Dummy(.{0, 6});

            if node.parsed.mechanics_blocks.count > 0 {
                ImGui.TextColored(.{0.34, 0.81, 0.88, 1.0}, "Mechanics");
                render_rich_blocks(app, node.parsed.mechanics_blocks);
                ImGui.Dummy(.{0, 6});
            }

            if node.parsed.rules_blocks.count > 0 {
                ImGui.TextColored(.{0.34, 0.81, 0.88, 1.0}, "Rules");
                for r_blocks, r_idx: node.parsed.rules_blocks {
                    ImGui.Text("%.", r_idx + 1);
                    ImGui.SameLine();
                    render_rich_blocks(app, r_blocks);
                }
                ImGui.Dummy(.{0, 6});
            }

            if node.parsed.notes_blocks.count > 0 {
                ImGui.TextColored(.{0.34, 0.81, 0.88, 1.0}, "Notes");
                render_rich_blocks(app, node.parsed.notes_blocks);
            }

            ImGui.PopTextWrapPos();
            ImGui.EndChild();
        }
        ImGui.End();
    }
}
