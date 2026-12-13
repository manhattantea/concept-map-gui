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

yaml_watcher_callback :: (fw: *File_Watcher(Concept_Watcher), change: *File_Change, cw: *Concept_Watcher) {
    if !cw return;
    if change.events & .SCAN_CHILDREN {
        cw.full_rescan = true;
    }
    if ends_with(change.full_path, ".yaml") || ends_with(change.full_path, ".yml") {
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

#scope_export

parse_concept_yaml_file :: (file_path: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    content, read_ok := read_entire_file(file_path);
    if !read_ok {
        return false, tprint("Failed to read file: %", file_path);
    }
    defer free(content);

    lines := split(content, "\n");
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

    if out_node.id.count == 0 {
        out_node.id = filename_stem(file_path);
    }
    if out_node.title.count == 0 {
        out_node.title = copy_string(out_node.id);
    }
    out_node.file_path = copy_string(file_path);
    out_node.is_external = false;
    return true, "";
}

load_concept_folder :: (graph: *Concept_Graph, watcher: *Concept_Watcher, root_dir: string) -> bool {
    if watcher.is_watching {
        deinit(watcher.watcher);
        watcher.is_watching = false;
    }
    array_reset(*watcher.dirty_paths);
    watcher.full_rescan = false;

    array_reset(*graph.nodes);
    table_reset(*graph.index_by_id);
    graph.last_reload_err = "";

    clean_root := trim_right(root_dir, "/\\");
    graph.root_dir = copy_string(clean_root);

    candidate_concepts := tprint("%/concepts", clean_root);
    if is_directory(candidate_concepts) {
        graph.concepts_dir = copy_string(candidate_concepts);
    } else if is_directory(clean_root) {
        graph.concepts_dir = copy_string(clean_root);
    } else {
        graph.last_reload_err = copy_string(tprint("Directory not found: %", clean_root));
        return false;
    }

    yaml_files: [..] string;
    defer array_reset(*yaml_files);

    Visitor_Ctx :: struct {
        files: *[..] string;
    }
    ctx := Visitor_Ctx.{ files = *yaml_files };

    visit_files(graph.concepts_dir, false, *ctx, (info: *File_Visit_Info, c: *Visitor_Ctx) {
        if info.is_directory return;
        if ends_with(info.short_name, ".yaml") || ends_with(info.short_name, ".yml") {
            array_add(c.files, copy_string(info.full_name));
        }
    });

    quick_sort(yaml_files, (a: string, b: string) -> int {
        return compare_strings(a, b);
    });

    for yaml_path: yaml_files {
        node: Concept_Node;
        ok, err := parse_concept_yaml_file(yaml_path, *node);
        if ok {
            node.size = .{180, 56};
            node.card.window_size = .{520, 460};
            parse_node_markdown_content(*node);
            idx := graph.nodes.count;
            array_add(*graph.nodes, node);
            table_set(*graph.index_by_id, node.id, idx);
        } else {
            graph.last_reload_err = copy_string(err);
        }
    }

    ensure_external_reference_nodes(graph);
    compute_initial_layout(graph);

    if init(*watcher.watcher, yaml_watcher_callback, watcher, events_to_watch = .ALL_EVENTS, merge_window_seconds = 0.05, watch_recursively = false) {
        if add_directories(*watcher.watcher, graph.concepts_dir) {
            watcher.is_watching = true;
        }
    }

    graph.revision += 1;
    return true;
}

poll_and_reload_changes :: (graph: *Concept_Graph, watcher: *Concept_Watcher, now_ms: s64) -> bool {
    if !watcher.is_watching return false;

    process_changes(*watcher.watcher);
    if watcher.dirty_paths.count == 0 && !watcher.full_rescan return false;
    if now_ms - watcher.last_event_ms < 150 return false;

    for changed_path: watcher.dirty_paths {
        if !file_exists(changed_path) {
            for *node: graph.nodes {
                if node.file_path == changed_path {
                    node.is_external = true;
                    node.file_path = "";
                    node.card.is_open = false;
                    break;
                }
            }
            continue;
        }

        temp_node: Concept_Node;
        ok, err := parse_concept_yaml_file(changed_path, *temp_node);
        if !ok {
            graph.last_reload_err = copy_string(err);
            continue;
        }

        graph.last_reload_err = "";
        existing_idx, found := table_find(*graph.index_by_id, temp_node.id);
        if found && existing_idx >= 0 && existing_idx < graph.nodes.count {
            existing := *graph.nodes[existing_idx];
            old_hash := existing.parsed.content_hash;

            existing.title         = temp_node.title;
            existing.domain        = temp_node.domain;
            existing.role          = temp_node.role;
            existing.depth_tier    = temp_node.depth_tier;
            existing.file_path     = temp_node.file_path;
            existing.is_external   = false;
            existing.prerequisites = temp_node.prerequisites;
            existing.composed_of   = temp_node.composed_of;
            existing.related       = temp_node.related;
            existing.definition    = temp_node.definition;
            existing.mechanics     = temp_node.mechanics;
            existing.rules         = temp_node.rules;
            existing.notes         = temp_node.notes;

            parse_node_markdown_content(existing);
            _ = old_hash;
        } else {
            temp_node.size = .{180, 56};
            temp_node.card.window_size = .{520, 460};
            temp_node.pos = .{0, 0};
            parse_node_markdown_content(*temp_node);
            idx := graph.nodes.count;
            array_add(*graph.nodes, temp_node);
            table_set(*graph.index_by_id, temp_node.id, idx);
        }
    }

    array_reset(*watcher.dirty_paths);
    watcher.full_rescan = false;
    ensure_external_reference_nodes(graph);
    graph.revision += 1;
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
