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

Json_Cursor :: struct {
    src:  string;
    pos:  int;
    line: int;
    col:  int;
    err:  string;
}

json_skip_ws :: (c: *Json_Cursor) {
    while c.pos < c.src.count {
        ch := c.src[c.pos];
        if ch == #char " " || ch == #char "\t" || ch == #char "\r" {
            c.pos += 1;
            c.col += 1;
        } else if ch == #char "\n" {
            c.pos += 1;
            c.line += 1;
            c.col = 1;
        } else {
            break;
        }
    }
}

json_append_utf8 :: (sb: *String_Builder, codepoint: u32) {
    cp := ifx codepoint <= 0x10FFFF then codepoint else cast(u32) 0xFFFD;
    if cp <= 0x7F {
        append(sb, cast(u8) cp);
    } else if cp <= 0x7FF {
        append(sb, cast(u8) (0xC0 | (cp >> 6)));
        append(sb, cast(u8) (0x80 | (cp & 0x3F)));
    } else if cp <= 0xFFFF {
        append(sb, cast(u8) (0xE0 | (cp >> 12)));
        append(sb, cast(u8) (0x80 | ((cp >> 6) & 0x3F)));
        append(sb, cast(u8) (0x80 | (cp & 0x3F)));
    } else {
        append(sb, cast(u8) (0xF0 | (cp >> 18)));
        append(sb, cast(u8) (0x80 | ((cp >> 12) & 0x3F)));
        append(sb, cast(u8) (0x80 | ((cp >> 6) & 0x3F)));
        append(sb, cast(u8) (0x80 | (cp & 0x3F)));
    }
}

json_parse_hex4 :: (c: *Json_Cursor) -> (val: u32, ok: bool) {
    if c.pos + 4 > c.src.count {
        c.err = "incomplete \\uXXXX escape";
        return 0, false;
    }
    val: u32 = 0;
    for i: 0..3 {
        ch := c.src[c.pos + i];
        digit: u32 = 0;
        if ch >= #char "0" && ch <= #char "9" {
            digit = cast(u32) (ch - #char "0");
        } else if ch >= #char "a" && ch <= #char "f" {
            digit = cast(u32) (10 + ch - #char "a");
        } else if ch >= #char "A" && ch <= #char "F" {
            digit = cast(u32) (10 + ch - #char "A");
        } else {
            c.err = "invalid hex digit in \\uXXXX escape";
            return 0, false;
        }
        val = (val << 4) | digit;
    }
    c.pos += 4;
    c.col += 4;
    return val, true;
}

json_parse_string :: (c: *Json_Cursor) -> (val: string, ok: bool) {
    json_skip_ws(c);
    if c.pos >= c.src.count || c.src[c.pos] != #char "\"" {
        c.err = "expected '\"'";
        return "", false;
    }
    c.pos += 1;
    c.col += 1;

    sb: String_Builder;
    while c.pos < c.src.count {
        ch := c.src[c.pos];
        if ch == #char "\"" {
            c.pos += 1;
            c.col += 1;
            return builder_to_string(*sb), true;
        }
        if ch < 0x20 {
            reset(*sb);
            c.err = "unescaped control character in string";
            return "", false;
        }
        if ch == #char "\\" {
            c.pos += 1;
            c.col += 1;
            if c.pos >= c.src.count {
                reset(*sb);
                c.err = "unterminated escape sequence";
                return "", false;
            }
            esc := c.src[c.pos];
            c.pos += 1;
            c.col += 1;
            if esc == {
                case #char "\""; append(*sb, #char "\"");
                case #char "\\"; append(*sb, #char "\\");
                case #char "/";  append(*sb, #char "/");
                case #char "b";  append(*sb, cast(u8) 0x08);
                case #char "f";  append(*sb, cast(u8) 0x0C);
                case #char "n";  append(*sb, #char "\n");
                case #char "r";  append(*sb, #char "\r");
                case #char "t";  append(*sb, #char "\t");
                case #char "u";
                    u1, ok1 := json_parse_hex4(c);
                    if !ok1 {
                        reset(*sb);
                        return "", false;
                    }
                    cp := u1;
                    if u1 >= 0xD800 && u1 <= 0xDBFF {
                        if c.pos + 2 <= c.src.count && c.src[c.pos] == #char "\\" && c.src[c.pos + 1] == #char "u" {
                            saved_pos := c.pos;
                            saved_col := c.col;
                            c.pos += 2;
                            c.col += 2;
                            u2, ok2 := json_parse_hex4(c);
                            if !ok2 {
                                reset(*sb);
                                return "", false;
                            }
                            if u2 >= 0xDC00 && u2 <= 0xDFFF {
                                cp = 0x10000 + ((u1 - 0xD800) << 10) + (u2 - 0xDC00);
                            } else {
                                c.pos = saved_pos;
                                c.col = saved_col;
                                cp = 0xFFFD;
                            }
                        } else {
                            cp = 0xFFFD;
                        }
                    }
                    json_append_utf8(*sb, cp);
                case;
                    reset(*sb);
                    c.err = "invalid escape sequence";
                    return "", false;
            }
        } else {
            append(*sb, ch);
            c.pos += 1;
            c.col += 1;
        }
    }
    reset(*sb);
    c.err = "unterminated string";
    return "", false;
}

json_parse_bool :: (c: *Json_Cursor) -> (val: bool, ok: bool) {
    json_skip_ws(c);
    rem := slice(c.src, c.pos, c.src.count - c.pos);
    if starts_with(rem, "true") {
        c.pos += 4;
        c.col += 4;
        return true, true;
    }
    if starts_with(rem, "false") {
        c.pos += 5;
        c.col += 5;
        return false, true;
    }
    c.err = "expected boolean";
    return false, false;
}

json_parse_string_array :: (c: *Json_Cursor, out: *[..] string) -> bool {
    json_skip_ws(c);
    if c.pos >= c.src.count || c.src[c.pos] != #char "[" {
        c.err = "expected '['";
        return false;
    }
    c.pos += 1;
    c.col += 1;

    json_skip_ws(c);
    if c.pos < c.src.count && c.src[c.pos] == #char "]" {
        c.pos += 1;
        c.col += 1;
        return true;
    }

    while c.pos < c.src.count {
        elem, ok := json_parse_string(c);
        if !ok return false;
        array_add(out, elem);

        json_skip_ws(c);
        if c.pos < c.src.count && c.src[c.pos] == #char "," {
            c.pos += 1;
            c.col += 1;
            continue;
        }
        if c.pos < c.src.count && c.src[c.pos] == #char "]" {
            c.pos += 1;
            c.col += 1;
            return true;
        }
        c.err = "expected ',' or ']'";
        return false;
    }
    c.err = "unterminated array";
    return false;
}

json_skip_value :: (c: *Json_Cursor, depth := 0) -> bool {
    // Cap nesting depth for forward-compatible skipping of unknown keys.
    if depth > 64 {
        c.err = "JSON nesting exceeds maximum depth (64)";
        return false;
    }
    json_skip_ws(c);
    if c.pos >= c.src.count {
        c.err = "unexpected end of input";
        return false;
    }

    ch := c.src[c.pos];
    if ch == #char "\"" {
        s, ok := json_parse_string(c);
        if ok free(s);
        return ok;
    }
    if ch == #char "{" {
        c.pos += 1;
        c.col += 1;
        json_skip_ws(c);
        if c.pos < c.src.count && c.src[c.pos] == #char "}" {
            c.pos += 1;
            c.col += 1;
            return true;
        }
        while c.pos < c.src.count {
            k, kok := json_parse_string(c);
            if !kok return false;
            free(k);
            json_skip_ws(c);
            if c.pos >= c.src.count || c.src[c.pos] != #char ":" {
                c.err = "expected ':'";
                return false;
            }
            c.pos += 1;
            c.col += 1;
            if !json_skip_value(c, depth + 1) return false;
            json_skip_ws(c);
            if c.pos < c.src.count && c.src[c.pos] == #char "," {
                c.pos += 1;
                c.col += 1;
                continue;
            }
            if c.pos < c.src.count && c.src[c.pos] == #char "}" {
                c.pos += 1;
                c.col += 1;
                return true;
            }
            c.err = "expected ',' or '}'";
            return false;
        }
        c.err = "unterminated object";
        return false;
    }
    if ch == #char "[" {
        c.pos += 1;
        c.col += 1;
        json_skip_ws(c);
        if c.pos < c.src.count && c.src[c.pos] == #char "]" {
            c.pos += 1;
            c.col += 1;
            return true;
        }
        while c.pos < c.src.count {
            if !json_skip_value(c, depth + 1) return false;
            json_skip_ws(c);
            if c.pos < c.src.count && c.src[c.pos] == #char "," {
                c.pos += 1;
                c.col += 1;
                continue;
            }
            if c.pos < c.src.count && c.src[c.pos] == #char "]" {
                c.pos += 1;
                c.col += 1;
                return true;
            }
            c.err = "expected ',' or ']'";
            return false;
        }
        c.err = "unterminated array";
        return false;
    }
    if ch == #char "t" {
        rem := slice(c.src, c.pos, c.src.count - c.pos);
        if starts_with(rem, "true") {
            c.pos += 4;
            c.col += 4;
            return true;
        }
        c.err = "invalid literal";
        return false;
    }
    if ch == #char "f" {
        rem := slice(c.src, c.pos, c.src.count - c.pos);
        if starts_with(rem, "false") {
            c.pos += 5;
            c.col += 5;
            return true;
        }
        c.err = "invalid literal";
        return false;
    }
    if ch == #char "n" {
        rem := slice(c.src, c.pos, c.src.count - c.pos);
        if starts_with(rem, "null") {
            c.pos += 4;
            c.col += 4;
            return true;
        }
        c.err = "invalid literal";
        return false;
    }
    if ch == #char "-" || (ch >= #char "0" && ch <= #char "9") {
        if c.src[c.pos] == #char "-" {
            c.pos += 1;
            c.col += 1;
            if c.pos >= c.src.count || c.src[c.pos] < #char "0" || c.src[c.pos] > #char "9" {
                c.err = "expected digit after '-'";
                return false;
            }
        }
        if c.src[c.pos] == #char "0" {
            c.pos += 1;
            c.col += 1;
        } else {
            while c.pos < c.src.count && c.src[c.pos] >= #char "0" && c.src[c.pos] <= #char "9" {
                c.pos += 1;
                c.col += 1;
            }
        }
        if c.pos < c.src.count && c.src[c.pos] == #char "." {
            c.pos += 1;
            c.col += 1;
            if c.pos >= c.src.count || c.src[c.pos] < #char "0" || c.src[c.pos] > #char "9" {
                c.err = "expected digit in fraction";
                return false;
            }
            while c.pos < c.src.count && c.src[c.pos] >= #char "0" && c.src[c.pos] <= #char "9" {
                c.pos += 1;
                c.col += 1;
            }
        }
        if c.pos < c.src.count && (c.src[c.pos] == #char "e" || c.src[c.pos] == #char "E") {
            c.pos += 1;
            c.col += 1;
            if c.pos < c.src.count && (c.src[c.pos] == #char "+" || c.src[c.pos] == #char "-") {
                c.pos += 1;
                c.col += 1;
            }
            if c.pos >= c.src.count || c.src[c.pos] < #char "0" || c.src[c.pos] > #char "9" {
                c.err = "expected digit in exponent";
                return false;
            }
            while c.pos < c.src.count && c.src[c.pos] >= #char "0" && c.src[c.pos] <= #char "9" {
                c.pos += 1;
                c.col += 1;
            }
        }
        return true;
    }

    c.err = "unexpected token";
    return false;
}

parse_card_status :: (raw: string) -> Card_Status {
    if raw == "generated" return .GENERATED;
    if raw == "edited"    return .EDITED;
    return .SKELETON;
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
    return ends_with_nocase(path, ".json");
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

    // Sort discovered .json concept files deterministically by path.
    quick_sort(out_files.*, (a: string, b: string) -> int {
        return compare_strings(a, b);
    });
}

#scope_export

parse_concept_json_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    raw_bytes, read_ok := read_entire_file(file_path);
    if !read_ok {
        return false, copy_string(tprint("Could not read file: %", file_path));
    }
    defer free(raw_bytes);

    src := raw_bytes;
    if src.count >= 3 && src[0] == 0xEF && src[1] == 0xBB && src[2] == 0xBF {
        src = slice(src, 3, src.count - 3);
    }

    c := Json_Cursor.{ src = src, pos = 0, line = 1, col = 1 };
    out_node.* = .{};
    out_node.in_scope = true;
    out_node.status = .SKELETON;
    saw_foundational := false;

    json_skip_ws(*c);
    if c.pos >= c.src.count || c.src[c.pos] != #char "{" {
        return false, copy_string(tprint("%:%:%: expected '{'", file_path, c.line, c.col));
    }
    c.pos += 1;
    c.col += 1;

    json_skip_ws(*c);
    if c.pos < c.src.count && c.src[c.pos] == #char "}" {
        c.pos += 1;
        c.col += 1;
    } else {
        while true {
            key, key_ok := json_parse_string(*c);
            if !key_ok {
                return false, copy_string(tprint("%:%:%: %", file_path, c.line, c.col, c.err));
            }
            defer free(key);

            json_skip_ws(*c);
            if c.pos >= c.src.count || c.src[c.pos] != #char ":" {
                return false, copy_string(tprint("%:%:%: expected ':' after key '%'", file_path, c.line, c.col, key));
            }
            c.pos += 1;
            c.col += 1;

            field_ok := true;
            if key == "id" {
                out_node.id, field_ok = json_parse_string(*c);
            } else if key == "title" {
                out_node.title, field_ok = json_parse_string(*c);
            } else if key == "domain" {
                out_node.domain, field_ok = json_parse_string(*c);
            } else if key == "description" {
                out_node.description, field_ok = json_parse_string(*c);
            } else if key == "role" {
                out_node.role, field_ok = json_parse_string(*c);
            } else if key == "depth_tier" {
                out_node.depth_tier, field_ok = json_parse_string(*c);
            } else if key == "lesson" {
                out_node.lesson, field_ok = json_parse_string(*c);
            } else if key == "in_scope" {
                out_node.in_scope, field_ok = json_parse_bool(*c);
            } else if key == "foundational" {
                out_node.foundational, field_ok = json_parse_bool(*c);
                saw_foundational = true;
            } else if key == "status" {
                raw_status: string;
                raw_status, field_ok = json_parse_string(*c);
                if field_ok {
                    out_node.status = parse_card_status(raw_status);
                    free(raw_status);
                }
            } else if key == "tags" {
                field_ok = json_parse_string_array(*c, *out_node.tags);
            } else if key == "lesson_tags" {
                field_ok = json_parse_string_array(*c, *out_node.lesson_tags);
            } else if key == "prerequisites" {
                field_ok = json_parse_string_array(*c, *out_node.prerequisites);
            } else if key == "composed_of" {
                field_ok = json_parse_string_array(*c, *out_node.composed_of);
            } else if key == "related" {
                field_ok = json_parse_string_array(*c, *out_node.related);
            } else {
                field_ok = json_skip_value(*c);
            }

            if !field_ok {
                return false, copy_string(tprint("%:%:%: %", file_path, c.line, c.col, c.err));
            }

            json_skip_ws(*c);
            if c.pos < c.src.count && c.src[c.pos] == #char "," {
                c.pos += 1;
                c.col += 1;
                continue;
            }
            if c.pos < c.src.count && c.src[c.pos] == #char "}" {
                c.pos += 1;
                c.col += 1;
                break;
            }
            return false, copy_string(tprint("%:%:%: expected ',' or '}'", file_path, c.line, c.col));
        }
    }

    if out_node.id.count == 0 {
        out_node.id = filename_stem(file_path);
    }
    if out_node.title.count == 0 {
        out_node.title = copy_string(out_node.id);
    }
    if !saw_foundational {
        out_node.foundational = (out_node.prerequisites.count == 0);
    }
    out_node.file_path = copy_string(file_path);
    out_node.rel_path = compute_relative_path(root_dir, file_path);
    out_node.is_external = false;
    return true, "";
}

rebuild_dependent_links :: (graph: *Concept_Graph) {
    for *node: graph.nodes {
        array_reset_keeping_memory(*node.dependents);
    }

    for node, src_idx: graph.nodes {
        if node.is_external continue;
        for prereq_id: node.prerequisites {
            dst_idx, found := table_find(*graph.index_by_id, prereq_id);
            if !found || dst_idx < 0 || dst_idx >= graph.nodes.count continue;

            target := *graph.nodes[dst_idx];
            already := false;
            for dep: target.dependents {
                if dep == src_idx {
                    already = true;
                    break;
                }
            }
            if !already {
                array_add(*target.dependents, src_idx);
            }
        }
    }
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
    array_reset(*app.reader.prereq_trail);
    app.canvas.chain_cache_node = -1;
    app.canvas.chain_cache_rev = 0;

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
        ok, err := parse_concept_json_file(file_path, clean_root, *node);
        if ok {
            _, dup := table_find(*app.graph.index_by_id, node.id);
            if !dup {
                node.size = .{180, 56};
                parse_node_markdown_content(*node);
                idx := app.graph.nodes.count;
                array_add(*app.graph.nodes, node);
                table_set(*app.graph.index_by_id, node.id, idx);
            }
        } else {
            app.graph.last_reload_err = err;
        }
    }

    ensure_external_reference_nodes(*app.graph);
    rebuild_dependent_links(*app.graph);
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
            for *node: app.graph.nodes {
                if !node.is_external && node.file_path == changed_path {
                    node.is_external = true;
                    node.file_path = "";
                    node.rel_path = "";
                    node.domain = "";
                    node.description = "";
                    node.role = "";
                    node.depth_tier = "";
                    node.in_scope = false;
                    node.foundational = false;
                    node.status = .SKELETON;
                    node.lesson = "";
                    node.size = .{150, 42};
                    array_reset(*node.tags);
                    array_reset(*node.lesson_tags);
                    array_reset(*node.prerequisites);
                    array_reset(*node.composed_of);
                    array_reset(*node.related);
                    array_reset(*node.parsed.body_blocks);
                    node.parsed.content_hash = 0;
                    tree_dirty = true;
                    break;
                }
            }
            continue;
        }

        temp_node: Concept_Node;
        ok, err := parse_concept_json_file(changed_path, app.graph.root_dir, *temp_node);
        if !ok {
            app.graph.last_reload_err = err;
            continue;
        }

        app.graph.last_reload_err = "";
        existing_idx, found := table_find(*app.graph.index_by_id, temp_node.id);
        if found && existing_idx >= 0 && existing_idx < app.graph.nodes.count {
            existing := *app.graph.nodes[existing_idx];
            if existing.title != temp_node.title ||
               existing.rel_path != temp_node.rel_path ||
               existing.in_scope != temp_node.in_scope ||
               existing.foundational != temp_node.foundational ||
               existing.status != temp_node.status ||
               existing.is_external {
                tree_dirty = true;
            }
            if existing.is_external {
                existing.size = .{180, 56};
            }
            existing.title        = temp_node.title;
            existing.domain       = temp_node.domain;
            existing.description  = temp_node.description;
            existing.role         = temp_node.role;
            existing.depth_tier   = temp_node.depth_tier;
            existing.in_scope     = temp_node.in_scope;
            existing.foundational = temp_node.foundational;
            existing.status       = temp_node.status;
            existing.tags         = temp_node.tags;
            existing.lesson_tags  = temp_node.lesson_tags;
            existing.prerequisites = temp_node.prerequisites;
            existing.composed_of  = temp_node.composed_of;
            existing.related      = temp_node.related;
            existing.lesson       = temp_node.lesson;
            existing.file_path    = temp_node.file_path;
            existing.rel_path     = temp_node.rel_path;
            existing.is_external  = false;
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
    rebuild_dependent_links(*app.graph);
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
