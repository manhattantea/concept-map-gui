#import "Basic";
#import "File";
#import "File_Utilities";
#import "File_Watcher";
#import "String";
#import "Hash";
#import "Hash_Table";
#import "Sort";

Concept_Watcher :: struct {
    watcher:       File_Watcher(Concept_Watcher);
    is_watching:   bool;
    dirty_paths:   [..] string;
    full_rescan:   bool;
    last_event_ms: s64;
}

#scope_file

ascii_lower :: (c: u8) -> u8 {
    if c >= #char "A" && c <= #char "Z" return c + 32;
    return c;
}

compare_strings_nocase :: (a: string, b: string) -> int {
    n := min(a.count, b.count);
    for i: 0..n-1 {
        ca := ascii_lower(a[i]);
        cb := ascii_lower(b[i]);
        if ca < cb return -1;
        if ca > cb return 1;
    }
    if a.count < b.count return -1;
    if a.count > b.count return 1;
    return 0;
}

ends_with_nocase :: (s: string, suffix: string) -> bool {
    if s.count < suffix.count return false;
    offset := s.count - suffix.count;
    for i: 0..suffix.count-1 {
        if ascii_lower(s[offset + i]) != ascii_lower(suffix[i]) return false;
    }
    return true;
}

normalize_slashes :: (s: string) -> string {
    out := copy_string(s);
    for i: 0..out.count-1 {
        if out[i] == #char "\\" out[i] = #char "/";
    }
    return out;
}

count_leading_spaces :: (s: string) -> int {
    n := 0;
    while n < s.count && s[n] == #char " " {
        n += 1;
    }
    return n;
}

unquote_yaml_string :: (raw: string) -> string {
    s := trim(raw);
    if s.count >= 2 && s[0] == #char "\"" && s[s.count - 1] == #char "\"" {
        inner := slice(s, 1, s.count - 2);
        sb: String_Builder;
        i := 0;
        while i < inner.count {
            if inner[i] == #char "\\" && i + 1 < inner.count {
                next := inner[i + 1];
                if next == {
                    case #char "n";  append(*sb, "\n");
                    case #char "t";  append(*sb, "\t");
                    case #char "r";  append(*sb, "\r");
                    case #char "\""; append(*sb, "\"");
                    case #char "\\"; append(*sb, "\\");
                    case;
                        append(*sb, "\\");
                        append(*sb, next);
                }
                i += 2;
            } else {
                append(*sb, inner[i]);
                i += 1;
            }
        }
        return builder_to_string(*sb);
    }
    if s.count >= 2 && s[0] == #char "'" && s[s.count - 1] == #char "'" {
        return copy_string(slice(s, 1, s.count - 2));
    }
    return copy_string(s);
}

assign_scalar_field :: (node: *Concept_Node, key: string, value: string) {
    if key == {
        case "id";         node.id         = value;
        case "title";      node.title      = value;
        case "domain";     node.domain     = value;
        case "role";       node.role       = value;
        case "depth_tier"; node.depth_tier = value;
        case "definition"; node.definition = value;
        case "mechanics";  node.mechanics  = value;
        case "notes";      node.notes      = value;
        case;              free(value);
    }
}

append_list_field :: (node: *Concept_Node, key: string, value: string) {
    if key == {
        case "prerequisites"; array_add(*node.prerequisites, value);
        case "composed_of";   array_add(*node.composed_of, value);
        case "related";       array_add(*node.related, value);
        case "rules";         array_add(*node.rules, value);
        case;                 free(value);
    }
}

is_list_field :: (key: string) -> bool {
    return key == "prerequisites" || key == "composed_of" || key == "related" || key == "rules";
}

filename_stem :: (path: string) -> string {
    name := path_filename(path);
    dot := find_index_from_right(name, #char ".");
    if dot > 0 return copy_string(slice(name, 0, dot));
    return copy_string(name);
}

compute_relative_path :: (root_dir: string, full_path: string) -> string {
    norm_root := normalize_slashes(root_dir);
    defer free(norm_root);
    norm_full := normalize_slashes(full_path);
    defer free(norm_full);

    clean_root := trim_right(norm_root, "/");
    if clean_root.count > 0 && starts_with(norm_full, clean_root) {
        if norm_full.count > clean_root.count && norm_full[clean_root.count] == #char "/" {
            return copy_string(slice(norm_full, clean_root.count + 1, norm_full.count - clean_root.count - 1));
        }
    }
    return copy_string(path_filename(norm_full));
}

is_hidden_segment :: (name: string) -> bool {
    return name.count > 0 && name[0] == #char ".";
}

path_has_hidden_segment :: (path: string) -> bool {
    norm := normalize_slashes(path);
    defer free(norm);
    parts := split(norm, "/");
    for part: parts {
        if is_hidden_segment(part) return true;
    }
    return false;
}

is_supported_concept_file :: (path: string) -> bool {
    return ends_with_nocase(path, ".md") || ends_with_nocase(path, ".yaml") || ends_with_nocase(path, ".yml");
}

parse_yaml_metadata_lines :: (lines: [] string, out_node: *Concept_Node) {
    current_key := "";
    in_block_scalar := false;
    block_fold := false;
    block_indent := -1;
    block_buf: String_Builder;

    flush_block :: (node: *Concept_Node, key: string, buf: *String_Builder, in_block: *bool, indent: *int) {
        if !in_block.* return;
        text := builder_to_string(buf);
        trimmed := trim_right(text, " \t\r\n");
        result := copy_string(trimmed);
        free(text);
        assign_scalar_field(node, key, result);
        in_block.* = false;
        indent.* = -1;
    }

    for raw_line: lines {
        line := trim_right(raw_line, "\r");

        if in_block_scalar {
            trimmed_ws := trim(line);
            indent := count_leading_spaces(line);
            if trimmed_ws.count == 0 {
                append(*block_buf, "\n");
                continue;
            }
            if block_indent < 0 {
                block_indent = indent;
            }
            if indent >= block_indent {
                body := slice(line, block_indent, line.count - block_indent);
                if builder_string_length(*block_buf) > 0 {
                    append(*block_buf, ifx block_fold then " " else "\n");
                }
                append(*block_buf, body);
                continue;
            } else {
                flush_block(out_node, current_key, *block_buf, *in_block_scalar, *block_indent);
            }
        }

        trimmed := trim(line);
        if trimmed.count == 0 || trimmed[0] == #char "#" continue;

        if starts_with(trimmed, "- ") && is_list_field(current_key) {
            item_raw := slice(trimmed, 2, trimmed.count - 2);
            append_list_field(out_node, current_key, unquote_yaml_string(item_raw));
            continue;
        }

        colon := find_index_from_left(line, #char ":");
        if colon < 0 continue;

        key := trim(slice(line, 0, colon));
        raw_value := trim(slice(line, colon + 1, line.count - colon - 1));
        current_key = key;

        if raw_value == "|" || raw_value == "|-" || raw_value == ">" || raw_value == ">-" {
            in_block_scalar = true;
            block_fold = (raw_value[0] == #char ">");
            block_indent = -1;
            reset(*block_buf);
            continue;
        }
        if raw_value == "[]" {
            continue;
        }
        if raw_value.count > 0 {
            assign_scalar_field(out_node, current_key, unquote_yaml_string(raw_value));
        }
    }

    flush_block(out_node, current_key, *block_buf, *in_block_scalar, *block_indent);
}

synthesize_yaml_markdown_body :: (node: *Concept_Node) -> string {
    sb: String_Builder;
    if node.definition.count > 0 {
        append(*sb, "## Definition\n");
        append(*sb, node.definition);
        append(*sb, "\n\n");
    }
    if node.mechanics.count > 0 {
        append(*sb, "## Mechanics\n");
        append(*sb, node.mechanics);
        append(*sb, "\n\n");
    }
    if node.rules.count > 0 {
        append(*sb, "## Rules\n");
        for rule, idx: node.rules {
            print_to_builder(*sb, "%. %\n", idx + 1, rule);
        }
        append(*sb, "\n");
    }
    if node.notes.count > 0 {
        append(*sb, "## Notes\n");
        append(*sb, node.notes);
        append(*sb, "\n\n");
    }
    if builder_string_length(*sb) == 0 return "";
    return builder_to_string(*sb);
}

extract_first_h1_title :: (markdown_body: string) -> string {
    lines := split(markdown_body, "\n");
    for raw_line: lines {
        line := trim(trim_right(raw_line, "\r"));
        if line.count == 0 continue;
        if starts_with(line, "# ") {
            heading := trim(slice(line, 2, line.count - 2));
            if heading.count > 0 return copy_string(heading);
        }
        break;
    }
    return "";
}

concept_watcher_callback :: (fw: *File_Watcher(Concept_Watcher), change: *File_Change, cw: *Concept_Watcher) {
    if !cw return;
    if path_has_hidden_segment(change.full_path) return;

    if change.events & .SCAN_CHILDREN {
        cw.full_rescan = true;
        cw.last_event_ms = to_milliseconds(current_time_monotonic());
    }
    if is_supported_concept_file(change.full_path) {
        found := false;
        for existing: cw.dirty_paths {
            if existing == change.full_path {
                found = true;
                break;
            }
        }
        if !found {
            array_add(*cw.dirty_paths, copy_string(change.full_path));
        }
        cw.last_event_ms = to_milliseconds(current_time_monotonic());
    }
}

sort_folder_tree_recursive :: (dir: *Folder_Tree_Node) {
    quick_sort(dir.children, (a: Folder_Tree_Node, b: Folder_Tree_Node) -> int {
        if a.is_dir != b.is_dir {
            return ifx a.is_dir then -1 else 1;
        }
        return compare_strings_nocase(a.name, b.name);
    });

    total := 0;
    for *child: dir.children {
        if child.is_dir {
            sort_folder_tree_recursive(child);
            total += child.card_count;
        } else {
            total += 1;
        }
    }
    dir.card_count = total;
}

collect_concept_files_recursive :: (root_dir: string, out_files: *[..] string) {
    Visitor_Ctx :: struct {
        files: *[..] string;
    }
    ctx := Visitor_Ctx.{ files = out_files };

    visit_files(root_dir, true, *ctx, (info: *File_Visit_Info, c: *Visitor_Ctx) {
        if is_hidden_segment(info.short_name) {
            if info.is_directory info.descend_into_directory = false;
            return;
        }
        if info.is_directory return;
        if is_supported_concept_file(info.short_name) {
            array_add(c.files, copy_string(info.full_name));
        }
    }, visit_files = true, visit_directories = true);

    // Process .md before .yaml/.yml so native Markdown takes precedence on duplicate ids.
    quick_sort(out_files.*, (a: string, b: string) -> int {
        a_md := ends_with_nocase(a, ".md");
        b_md := ends_with_nocase(b, ".md");
        if a_md != b_md return ifx a_md then -1 else 1;
        return compare_strings(a, b);
    });
}

#scope_export

parse_concept_markdown_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    content, read_ok := read_entire_file(file_path);
    if !read_ok {
        return false, tprint("Failed to read file: %", file_path);
    }
    defer free(content);

    lines := split(content, "\n");
    body_start_line := 0;

    if lines.count > 0 && trim(trim_right(lines[0], "\r")) == "---" {
        closing_line := -1;
        for i: 1..lines.count-1 {
            marker := trim(trim_right(lines[i], "\r"));
            if marker == "---" || marker == "..." {
                closing_line = i;
                break;
            }
        }
        if closing_line > 0 {
            fm_lines: [] string;
            fm_lines.data = lines.data + 1;
            fm_lines.count = closing_line - 1;
            parse_yaml_metadata_lines(fm_lines, out_node);
            body_start_line = closing_line + 1;
        }
    }

    sb: String_Builder;
    for i: body_start_line..lines.count-1 {
        if i > body_start_line append(*sb, "\n");
        append(*sb, trim_right(lines[i], "\r"));
    }
    out_node.raw_body = builder_to_string(*sb);

    if out_node.id.count == 0 {
        out_node.id = filename_stem(file_path);
    }
    if out_node.title.count == 0 {
        h1 := extract_first_h1_title(out_node.raw_body);
        if h1.count > 0 {
            out_node.title = h1;
        } else {
            out_node.title = copy_string(out_node.id);
        }
    }
    out_node.file_path = copy_string(file_path);
    out_node.rel_path = compute_relative_path(root_dir, file_path);
    out_node.format = .MARKDOWN;
    out_node.is_external = false;
    return true, "";
}

parse_concept_yaml_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    content, read_ok := read_entire_file(file_path);
    if !read_ok {
        return false, tprint("Failed to read file: %", file_path);
    }
    defer free(content);

    lines := split(content, "\n");
    parse_yaml_metadata_lines(lines, out_node);
    out_node.raw_body = synthesize_yaml_markdown_body(out_node);

    if out_node.id.count == 0 {
        out_node.id = filename_stem(file_path);
    }
    if out_node.title.count == 0 {
        out_node.title = copy_string(out_node.id);
    }
    out_node.file_path = copy_string(file_path);
    out_node.rel_path = compute_relative_path(root_dir, file_path);
    out_node.format = .YAML;
    out_node.is_external = false;
    return true, "";
}

parse_concept_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    if ends_with_nocase(file_path, ".md") {
        ok, err := parse_concept_markdown_file(file_path, root_dir, out_node);
        return ok, err;
    }
    ok, err := parse_concept_yaml_file(file_path, root_dir, out_node);
    return ok, err;
}

rebuild_folder_tree :: (graph: *Concept_Graph, sidebar: *Sidebar_State) {
    array_reset(*sidebar.root_tree.children);
    sidebar.root_tree.name = copy_string(ifx graph.root_dir.count > 0 then path_filename(graph.root_dir) else "");
    sidebar.root_tree.rel_path = "";
    sidebar.root_tree.is_dir = true;
    sidebar.root_tree.concept_idx = -1;
    sidebar.root_tree.card_count = 0;
    sidebar.root_tree.expanded = true;

    for node, idx: graph.nodes {
        if node.is_external continue;

        segments := split(node.rel_path, "/");
        curr := *sidebar.root_tree;
        dir_path_buf: String_Builder;

        if segments.count > 1 {
            for s_idx: 0..segments.count-2 {
                seg := segments[s_idx];
                if seg.count == 0 continue;
                if builder_string_length(*dir_path_buf) > 0 append(*dir_path_buf, "/");
                append(*dir_path_buf, seg);
                dir_rel := builder_to_string(*dir_path_buf, do_reset = false);

                found_idx := -1;
                for child, c_idx: curr.children {
                    if child.is_dir && child.name == seg {
                        found_idx = c_idx;
                        break;
                    }
                }
                if found_idx < 0 {
                    dir_node: Folder_Tree_Node;
                    dir_node.name = copy_string(seg);
                    dir_node.rel_path = dir_rel;
                    dir_node.is_dir = true;
                    dir_node.concept_idx = -1;
                    saved_exp, has_saved := table_find(*sidebar.expanded_dirs, dir_rel);
                    dir_node.expanded = ifx has_saved then saved_exp else (s_idx == 0);
                    found_idx = curr.children.count;
                    array_add(*curr.children, dir_node);
                } else {
                    free(dir_rel);
                }
                curr = *curr.children[found_idx];
            }
        }
        reset(*dir_path_buf);

        leaf: Folder_Tree_Node;
        leaf.name = copy_string(node.title);
        leaf.rel_path = copy_string(node.rel_path);
        leaf.is_dir = false;
        leaf.concept_idx = idx;
        leaf.card_count = 1;
        array_add(*curr.children, leaf);
    }

    sort_folder_tree_recursive(*sidebar.root_tree);
}

load_concept_folder :: (app: *App_State, watcher: *Concept_Watcher, root_dir: string) -> bool {
    if watcher.is_watching {
        deinit(watcher.watcher);
        watcher.is_watching = false;
    }
    array_reset(*watcher.dirty_paths);
    watcher.full_rescan = false;

    array_reset(*app.graph.nodes);
    table_reset(*app.graph.index_by_id);
    app.graph.last_reload_err = "";

    app.reader.selected_node_idx = -1;
    array_reset(*app.reader.history);
    app.reader.history_pos = -1;

    clean_root := trim_right(root_dir, "/\\");
    app.graph.root_dir = copy_string(clean_root);

    if clean_root.count == 0 || !is_directory(clean_root) {
        app.graph.last_reload_err = copy_string(tprint("Directory not found: %", clean_root));
        rebuild_folder_tree(*app.graph, *app.sidebar);
        return false;
    }

    discovered_files: [..] string;
    defer array_reset(*discovered_files);
    collect_concept_files_recursive(clean_root, *discovered_files);

    for file_path: discovered_files {
        node: Concept_Node;
        ok, err := parse_concept_file(file_path, app.graph.root_dir, *node);
        if ok {
            _, exists := table_find(*app.graph.index_by_id, node.id);
            if exists continue;

            node.size = .{180, 56};
            parse_node_markdown_content(*node);
            idx := app.graph.nodes.count;
            array_add(*app.graph.nodes, node);
            table_set(*app.graph.index_by_id, node.id, idx);
        } else {
            app.graph.last_reload_err = copy_string(err);
        }
    }

    ensure_external_reference_nodes(*app.graph);
    compute_initial_layout(*app.graph);
    rebuild_folder_tree(*app.graph, *app.sidebar);

    if init(*watcher.watcher, concept_watcher_callback, watcher, events_to_watch = .ALL_EVENTS, merge_window_seconds = 0.05, watch_recursively = true) {
        if add_directories(*watcher.watcher, app.graph.root_dir) {
            watcher.is_watching = true;
        }
    }

    app.graph.revision += 1;
    return true;
}

poll_and_reload_changes :: (app: *App_State, watcher: *Concept_Watcher, now_ms: s64) -> bool {
    if !watcher.is_watching return false;

    process_changes(*watcher.watcher);
    if watcher.dirty_paths.count == 0 && !watcher.full_rescan return false;
    if now_ms - watcher.last_event_ms < 150 return false;

    if watcher.full_rescan && app.graph.root_dir.count > 0 && is_directory(app.graph.root_dir) {
        scanned: [..] string;
        defer array_reset(*scanned);
        collect_concept_files_recursive(app.graph.root_dir, *scanned);
        for p: scanned {
            already := false;
            for dp: watcher.dirty_paths {
                if dp == p {
                    already = true;
                    break;
                }
            }
            if !already array_add(*watcher.dirty_paths, copy_string(p));
        }
        for node: app.graph.nodes {
            if !node.is_external && node.file_path.count > 0 && !file_exists(node.file_path) {
                already := false;
                for dp: watcher.dirty_paths {
                    if dp == node.file_path {
                        already = true;
                        break;
                    }
                }
                if !already array_add(*watcher.dirty_paths, copy_string(node.file_path));
            }
        }
    }

    tree_dirty := false;
    for changed_path: watcher.dirty_paths {
        if !file_exists(changed_path) {
            for *node, idx: app.graph.nodes {
                if node.file_path == changed_path {
                    node.is_external = true;
                    node.file_path = "";
                    node.rel_path = "";
                    if app.reader.selected_node_idx == idx {
                        app.reader.selected_node_idx = -1;
                    }
                    tree_dirty = true;
                    break;
                }
            }
            continue;
        }

        temp_node: Concept_Node;
        ok, err := parse_concept_file(changed_path, app.graph.root_dir, *temp_node);
        if !ok {
            app.graph.last_reload_err = copy_string(err);
            continue;
        }

        app.graph.last_reload_err = "";
        existing_idx, found := table_find(*app.graph.index_by_id, temp_node.id);
        if found && existing_idx >= 0 && existing_idx < app.graph.nodes.count {
            existing := *app.graph.nodes[existing_idx];
            if existing.title != temp_node.title || existing.rel_path != temp_node.rel_path || existing.is_external {
                tree_dirty = true;
            }

            existing.title         = temp_node.title;
            existing.domain        = temp_node.domain;
            existing.role          = temp_node.role;
            existing.depth_tier    = temp_node.depth_tier;
            existing.file_path     = temp_node.file_path;
            existing.rel_path      = temp_node.rel_path;
            existing.format        = temp_node.format;
            existing.is_external   = false;
            existing.prerequisites = temp_node.prerequisites;
            existing.composed_of   = temp_node.composed_of;
            existing.related       = temp_node.related;
            existing.raw_body      = temp_node.raw_body;
            existing.definition    = temp_node.definition;
            existing.mechanics     = temp_node.mechanics;
            existing.rules         = temp_node.rules;
            existing.notes         = temp_node.notes;

            parse_node_markdown_content(existing);
        } else {
            temp_node.size = .{180, 56};
            temp_node.pos = .{0, 0};
            parse_node_markdown_content(*temp_node);
            idx := app.graph.nodes.count;
            array_add(*app.graph.nodes, temp_node);
            table_set(*app.graph.index_by_id, temp_node.id, idx);
            tree_dirty = true;
        }
    }

    array_reset(*watcher.dirty_paths);
    watcher.full_rescan = false;
    ensure_external_reference_nodes(*app.graph);
    if tree_dirty {
        rebuild_folder_tree(*app.graph, *app.sidebar);
    }
    app.graph.revision += 1;
    return true;
}

ensure_external_reference_nodes :: (graph: *Concept_Graph) {
    missing_ids: [..] string;
    defer array_reset(*missing_ids);

    check_list :: (graph: *Concept_Graph, list: [] string, missing: *[..] string) {
        for ref_id: list {
            _, found := table_find(*graph.index_by_id, ref_id);
            if found continue;
            already := false;
            for m: missing.* {
                if m == ref_id {
                    already = true;
                    break;
                }
            }
            if !already array_add(missing, ref_id);
        }
    }

    for node: graph.nodes {
        if node.is_external continue;
        check_list(graph, node.prerequisites, *missing_ids);
        check_list(graph, node.composed_of, *missing_ids);
        check_list(graph, node.related, *missing_ids);
    }

    for ext_id: missing_ids {
        ext: Concept_Node;
        ext.id = copy_string(ext_id);
        ext.title = copy_string(ext_id);
        ext.is_external = true;
        ext.size = .{150, 42};
        idx := graph.nodes.count;
        array_add(*graph.nodes, ext);
        table_set(*graph.index_by_id, ext.id, idx);
    }
}
