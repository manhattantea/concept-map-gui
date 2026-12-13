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
            t_idx, found := table_find(*app.graph.index_by_id, span.target_id);
            target: *Concept_Node = ifx found && t_idx >= 0 && t_idx < app.graph.nodes.count then *app.graph.nodes[t_idx] else null;
            is_ext := (target == null) || target.is_external;
            is_foundational := (target != null) && !target.is_external && target.foundational;

            display_label := ifx is_ext then tprint("% ?", span.text) else span.text;
            btn_col := Vector4.{0.16, 0.34, 0.48, 0.90};
            hov_col := Vector4.{0.22, 0.45, 0.62, 1.00};
            txt_col := Vector4.{0.78, 0.94, 1.00, 1.00};
            if is_foundational {
                btn_col = .{0.12, 0.34, 0.24, 0.95};
                hov_col = .{0.16, 0.46, 0.32, 1.00};
                txt_col = .{0.72, 0.98, 0.84, 1.00};
            } else if is_ext {
                btn_col = .{0.34, 0.25, 0.12, 0.90};
                hov_col = .{0.46, 0.34, 0.16, 1.00};
                txt_col = .{0.98, 0.84, 0.56, 1.00};
            }

            chip_w := ImGui.CalcTextSize(display_label).x + 16.0;
            if line_x > 0.0 && line_x + chip_w > avail_x {
                line_x = 0.0;
            } else if line_x > 0.0 {
                ImGui.SameLine(0, 4);
            }

            ImGui.PushStyleColor(.Button, btn_col);
            ImGui.PushStyleColor(.ButtonHovered, hov_col);
            ImGui.PushStyleColor(.Text, txt_col);
            btn_label := temp_c_string(tprint("%##inl_%_%", display_label, idx, span.target_id));
            clicked := ImGui.SmallButton(btn_label);
            ImGui.PopStyleColor(3);

            if clicked && target != null {
                origin := Nav_Origin.DIRECT;
                if app.reader.selected_node_idx >= 0 && app.reader.selected_node_idx < app.graph.nodes.count {
                    if is_direct_prereq_of(*app.graph.nodes[app.reader.selected_node_idx], span.target_id) {
                        origin = .PREREQ_DRILL;
                    }
                }
                select_concept_card(app, t_idx, origin, true, canvas_size);
            }
            if ImGui.IsItemHovered() {
                if is_ext {
                    ImGui.SetTooltip("Uncreated prerequisite stub");
                } else if target.description.count > 0 {
                    ImGui.SetTooltip("%", target.description);
                } else {
                    ImGui.SetTooltip("%", target.title);
                }
            }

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

is_direct_prereq_of :: (node: *Concept_Node, target_id: string) -> bool {
    for pid: node.prerequisites {
        if pid == target_id return true;
    }
    for cid: node.composed_of {
        if cid == target_id return true;
    }
    return false;
}

card_status_label :: (status: Card_Status) -> string {
    if status == .GENERATED return "generated";
    if status == .EDITED    return "edited";
    return "skeleton";
}

render_wrapped_chips :: (app: *App_State, label: string, ids: [] string, btn_col: Vector4, origin: Nav_Origin, canvas_size: Vector2) {
    if ids.count == 0 return;

    avail_x := max(ImGui.GetContentRegionAvail().x, 60.0);
    ImGui.TextColored(.{0.58, 0.64, 0.74, 1.0}, "%", label);
    line_x := ImGui.CalcTextSize(label).x + 6.0;

    for ref_id, i: ids {
        t_idx, found := table_find(*app.graph.index_by_id, ref_id);
        target: *Concept_Node = ifx found && t_idx >= 0 && t_idx < app.graph.nodes.count then *app.graph.nodes[t_idx] else null;
        is_ext := (target == null) || target.is_external;
        is_foundational := (target != null) && !target.is_external && target.foundational;

        base_name := ifx target != null && !target.is_external then target.title else ref_id;
        display_label := base_name;
        chip_col := btn_col;
        if is_foundational {
            display_label = tprint("• %", base_name);
            chip_col = .{0.12, 0.34, 0.24, 0.95};
        } else if is_ext {
            display_label = tprint("% ?", base_name);
            chip_col = .{0.34, 0.25, 0.12, 0.90};
        }

        chip_w := ImGui.CalcTextSize(display_label).x + 16.0;
        if line_x > 0.0 && line_x + chip_w > avail_x {
            line_x = 0.0;
        } else {
            ImGui.SameLine(0, 4);
        }

        ImGui.PushStyleColor(.Button, chip_col);
        btn_txt := temp_c_string(tprint("%##chip_%_%", display_label, label, i));
        clicked := ImGui.SmallButton(btn_txt);
        ImGui.PopStyleColor();

        if clicked && target != null {
            select_concept_card(app, t_idx, origin, true, canvas_size);
        }
        if ImGui.IsItemHovered() {
            if is_ext {
                ImGui.SetTooltip("% — Uncreated prerequisite stub", ref_id);
            } else if is_foundational {
                if target.description.count > 0 {
                    ImGui.SetTooltip("%\n[Foundational — smallest concept]", target.description);
                } else {
                    ImGui.SetTooltip("[Foundational — smallest concept]");
                }
            } else if target.description.count > 0 {
                ImGui.SetTooltip("%", target.description);
            }
        }

        line_x += chip_w + 4.0;
    }
}

render_tag_pills :: (label: string, tags: [] string, bg_col: u32, txt_col: Vector4) {
    if tags.count == 0 return;

    avail_x := max(ImGui.GetContentRegionAvail().x, 60.0);
    ImGui.TextColored(.{0.58, 0.64, 0.74, 1.0}, "%", label);
    line_x := ImGui.CalcTextSize(label).x + 6.0;
    dl := ImGui.GetWindowDrawList();

    for tag: tags {
        txt_sz := ImGui.CalcTextSize(tag);
        pill_w := txt_sz.x + 12.0;
        if line_x > 0.0 && line_x + pill_w > avail_x {
            line_x = 0.0;
        } else {
            ImGui.SameLine(0, 4);
        }

        pos := ImGui.GetCursorScreenPos();
        dl.AddRectFilled(dl, .{pos.x, pos.y - 1.0}, .{pos.x + pill_w, pos.y + txt_sz.y + 1.0}, bg_col, 4.0);
        ImGui.SetCursorScreenPos(.{pos.x + 6.0, pos.y});
        ImGui.PushStyleColor(.Text, txt_col);
        ImGui.TextUnformatted(tag);
        ImGui.PopStyleColor();
        ImGui.SameLine(0, 0);
        ImGui.Dummy(.{6.0, 0.0});

        line_x += pill_w + 4.0;
    }
}

render_dependent_chips :: (app: *App_State, dependents: [] int, canvas_size: Vector2) {
    if dependents.count == 0 return;

    avail_x := max(ImGui.GetContentRegionAvail().x, 60.0);
    ImGui.TextColored(.{0.58, 0.64, 0.74, 1.0}, "Used By:");
    line_x := ImGui.CalcTextSize("Used By:").x + 6.0;

    for dep_idx, i: dependents {
        if dep_idx < 0 || dep_idx >= app.graph.nodes.count continue;
        dep := *app.graph.nodes[dep_idx];

        chip_w := ImGui.CalcTextSize(dep.title).x + 16.0;
        if line_x > 0.0 && line_x + chip_w > avail_x {
            line_x = 0.0;
        } else {
            ImGui.SameLine(0, 4);
        }

        ImGui.PushStyleColor(.Button, .{0.18, 0.25, 0.36, 0.90});
        btn_txt := temp_c_string(tprint("%##dep_%", dep.title, i));
        clicked := ImGui.SmallButton(btn_txt);
        ImGui.PopStyleColor();

        if clicked {
            select_concept_card(app, dep_idx, .DIRECT, true, canvas_size);
        }
        if ImGui.IsItemHovered() && dep.description.count > 0 {
            ImGui.SetTooltip("%", dep.description);
        }

        line_x += chip_w + 4.0;
    }
}

render_prereq_breadcrumb_bar :: (app: *App_State, canvas_size: Vector2) {
    if app.reader.prereq_trail.count == 0 return;

    depth := app.reader.prereq_trail.count - 1;
    avail_x := max(ImGui.GetContentRegionAvail().x, 60.0);
    prefix := tprint("Trail (depth %):", depth);
    ImGui.TextColored(.{0.52, 0.68, 0.76, 1.0}, "%", prefix);
    line_x := ImGui.CalcTextSize(prefix).x + 6.0;
    sep_w := ImGui.CalcTextSize(">").x + 8.0;

    for node_idx, step_i: app.reader.prereq_trail {
        if node_idx < 0 || node_idx >= app.graph.nodes.count continue;
        crumb_node := *app.graph.nodes[node_idx];
        is_last := (step_i == app.reader.prereq_trail.count - 1);

        item_w := ImGui.CalcTextSize(crumb_node.title).x + (ifx is_last then 6.0 else 16.0);
        need_w := item_w + (ifx step_i > 0 then sep_w else 0.0);
        if line_x > 0.0 && line_x + need_w > avail_x {
            line_x = 0.0;
        } else {
            ImGui.SameLine(0, 4);
        }

        if step_i > 0 {
            ImGui.TextColored(.{0.44, 0.52, 0.62, 1.0}, ">");
            ImGui.SameLine(0, 4);
            line_x += sep_w;
        }

        if is_last {
            accent_col := Vector4.{0.34, 0.81, 0.88, 1.0};
            if crumb_node.foundational {
                accent_col = .{0.29, 0.84, 0.57, 1.0};
            } else if crumb_node.is_external {
                accent_col = .{0.92, 0.72, 0.36, 1.0};
            }
            if app.fonts.bold ImGui.PushFont(app.fonts.bold);
            ImGui.TextColored(accent_col, "%", crumb_node.title);
            if app.fonts.bold ImGui.PopFont();
        } else {
            ImGui.PushStyleColor(.Button, .{0.16, 0.22, 0.30, 0.90});
            btn_txt := temp_c_string(tprint("%##crumb_%", crumb_node.title, step_i));
            clicked := ImGui.SmallButton(btn_txt);
            ImGui.PopStyleColor();
            if clicked {
                select_concept_card(app, node_idx, .BREADCRUMB, true, canvas_size);
            }
        }

        line_x += item_w + 4.0;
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
    node.parsed.body_blocks = parse_markdown_blocks(node.lesson);
    // 64-bit FNV-1a offset basis
    node.parsed.content_hash = fnv1a_hash_update(14695981039346656037, node.lesson);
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

    ImGui.SameLine(0, 6);
    can_up := app.reader.prereq_trail.count > 1;
    if !can_up ImGui.PushStyleVar(.Alpha, 0.45);
    if ImGui.SmallButton("Up##ReaderUp") && can_up {
        step_up_prereq_trail(app, canvas_size);
    }
    if !can_up ImGui.PopStyleVar();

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

    render_prereq_breadcrumb_bar(app, canvas_size);
    ImGui.Spacing();

    // Card header section
    title_font := ifx app.fonts.h1 then app.fonts.h1 else app.fonts.bold;
    if title_font ImGui.PushFont(title_font);
    ImGui.TextColored(.{0.94, 0.96, 1.0, 1.0}, "%", node.title);
    if title_font ImGui.PopFont();

    if node.is_external {
        ImGui.TextColored(.{0.92, 0.72, 0.36, 1.0}, "[uncreated stub]");
    } else {
        if node.in_scope {
            ImGui.TextColored(.{0.34, 0.81, 0.88, 1.0}, "[in-scope]");
        } else {
            ImGui.TextColored(.{0.92, 0.72, 0.36, 1.0}, "[base prereq]");
        }
        ImGui.SameLine(0, 8);
        status_col := Vector4.{0.54, 0.62, 0.72, 1.0};
        if node.status == .GENERATED status_col = .{0.34, 0.81, 0.88, 1.0};
        if node.status == .EDITED    status_col = .{0.98, 0.82, 0.40, 1.0};
        ImGui.TextColored(status_col, "[%]", card_status_label(node.status));
        if node.foundational {
            ImGui.SameLine(0, 8);
            ImGui.TextColored(.{0.29, 0.84, 0.57, 1.0}, "[foundational]");
        }
    }

    meta_sb: String_Builder;
    if node.domain.count > 0 {
        append(*meta_sb, node.domain);
    }
    if node.role.count > 0 {
        if builder_string_length(*meta_sb) > 0 append(*meta_sb, "  |  ");
        append(*meta_sb, node.role);
    }
    if node.depth_tier.count > 0 {
        if builder_string_length(*meta_sb) > 0 append(*meta_sb, "  |  ");
        append(*meta_sb, node.depth_tier);
    }
    if node.rel_path.count > 0 {
        if builder_string_length(*meta_sb) > 0 append(*meta_sb, "  |  ");
        append(*meta_sb, node.rel_path);
    }
    meta_str := builder_to_string(*meta_sb);
    defer free(meta_str);
    if meta_str.count > 0 {
        ImGui.TextColored(.{0.52, 0.58, 0.68, 1.0}, "%", meta_str);
    }

    if node.description.count > 0 {
        desc_avail_w := max(ImGui.GetContentRegionAvail().x - 20.0, 80.0);
        desc_text_w := ImGui.CalcTextSize(node.description).x;
        est_lines := max(cast(int) (desc_text_w / desc_avail_w) + 1, 1);
        desc_h := clamp(cast(float) est_lines * ImGui.GetTextLineHeightWithSpacing() + 14.0, 36.0, 130.0);
        ImGui.PushStyleColor(.ChildBg, .{0.13, 0.16, 0.21, 1.0});
        if ImGui.BeginChild("##CardDesc", .{0, desc_h}, true) {
            ImGui.PushTextWrapPos(0.0);
            ImGui.TextColored(.{0.84, 0.89, 0.96, 1.0}, "%", node.description);
            ImGui.PopTextWrapPos();
        }
        ImGui.EndChild();
        ImGui.PopStyleColor();
    }

    render_tag_pills("Tags:", node.tags, card_rgba_u32(34, 46, 62, 220), .{0.70, 0.86, 0.96, 1.0});
    if !node.is_external && node.status == .SKELETON && node.lesson_tags.count > 0 {
        render_tag_pills("Lesson plan:", node.lesson_tags, card_rgba_u32(46, 38, 62, 220), .{0.82, 0.74, 0.96, 1.0});
    }

    ImGui.Spacing();

    if node.is_external {
        banner_h := ifx app.reader.prereq_trail.count > 1 then 82.0 else 56.0;
        ImGui.PushStyleColor(.ChildBg, .{0.22, 0.17, 0.10, 1.0});
        if ImGui.BeginChild("##StubStopBanner", .{0, banner_h}, true) {
            ImGui.PushTextWrapPos(0.0);
            ImGui.TextColored(.{0.96, 0.80, 0.46, 1.0}, "Uncreated Prerequisite Stub — no concepts/%.json file exists yet. Populate prerequisites via /concept-map Mode B to drill further.", node.id);
            ImGui.PopTextWrapPos();
            if app.reader.prereq_trail.count > 1 {
                parent_idx := app.reader.prereq_trail[app.reader.prereq_trail.count - 2];
                if parent_idx >= 0 && parent_idx < app.graph.nodes.count {
                    back_lbl := temp_c_string(tprint("Back to %##StubBackUp", app.graph.nodes[parent_idx].title));
                    if ImGui.SmallButton(back_lbl) {
                        step_up_prereq_trail(app, canvas_size);
                    }
                }
            }
        }
        ImGui.EndChild();
        ImGui.PopStyleColor();
    } else if node.foundational || node.prerequisites.count == 0 {
        banner_h := ifx app.reader.prereq_trail.count > 1 then 76.0 else 50.0;
        ImGui.PushStyleColor(.ChildBg, .{0.10, 0.22, 0.17, 1.0});
        if ImGui.BeginChild("##FoundationalStopBanner", .{0, banner_h}, true) {
            ImGui.PushTextWrapPos(0.0);
            ImGui.TextColored(.{0.58, 0.95, 0.76, 1.0}, "Smallest concept reached — foundational concept with no further prerequisites.");
            ImGui.PopTextWrapPos();
            if app.reader.prereq_trail.count > 1 {
                parent_idx := app.reader.prereq_trail[app.reader.prereq_trail.count - 2];
                if parent_idx >= 0 && parent_idx < app.graph.nodes.count {
                    back_lbl := temp_c_string(tprint("Back to %##FoundBackUp", app.graph.nodes[parent_idx].title));
                    if ImGui.SmallButton(back_lbl) {
                        step_up_prereq_trail(app, canvas_size);
                    }
                }
            }
        }
        ImGui.EndChild();
        ImGui.PopStyleColor();
    } else {
        render_wrapped_chips(app, "Prerequisites (drill back):", node.prerequisites, .{0.16, 0.34, 0.48, 0.9}, .PREREQ_DRILL, canvas_size);
    }

    render_wrapped_chips(app, "Composed Of:", node.composed_of, .{0.46, 0.28, 0.14, 0.9}, .PREREQ_DRILL, canvas_size);
    render_wrapped_chips(app, "Related:", node.related, .{0.30, 0.24, 0.42, 0.9}, .DIRECT, canvas_size);
    render_dependent_chips(app, node.dependents, canvas_size);

    ImGui.Separator();

    // Scrollable Markdown lesson body
    ImGui.BeginChild("##ReaderBody", .{0, 0}, false);
    if app.reader.scroll_to_top {
        ImGui.SetScrollY(0.0);
        app.reader.scroll_to_top = false;
    }

    if node.parsed.body_blocks.count > 0 {
        render_rich_blocks(app, node.parsed.body_blocks, canvas_size);
    } else if !node.is_external {
        ImGui.Spacing();
        ImGui.TextColored(.{0.52, 0.58, 0.68, 1.0}, "Skeleton card — lesson not generated yet. Edit this .json file or run /concept-map Mode B to see live updates.");
    }
    ImGui.EndChild();

    ImGui.End();
}
