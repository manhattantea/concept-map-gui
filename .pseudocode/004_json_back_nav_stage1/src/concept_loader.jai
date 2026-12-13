// <~>
// Recursive .json concept loader, zero-dependency RFC 8259 JSON card parser, reverse
// dependent-link builder, folder tree builder, and live File_Watcher for concept maps.
// Replaces the previous .md frontmatter and .yaml fallback parsers while keeping
// recursive discovery, hidden-path filtering, and position-preserving hot reload intact.
// <~>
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
        // advance past space, tab, carriage return, and newline while tracking line and column
        // stop on first non-whitespace byte
    }
}

json_append_utf8 :: (sb: *String_Builder, codepoint: u32) {
    // encode Unicode scalar value into 1-to-4 UTF-8 bytes and append to sb
    // substitute U+FFFD replacement bytes if codepoint exceeds 0x10FFFF
}

json_parse_hex4 :: (c: *Json_Cursor) -> (val: u32, ok: bool) {
    // read exactly 4 hexadecimal digits starting at c.pos and advance pos and col by 4
    // if fewer than 4 digits remain or any byte is not 0-9/a-f/A-F, record error at line:col and return false
}

json_parse_string :: (c: *Json_Cursor) -> (val: string, ok: bool) {
    // skip leading whitespace and require opening double quote '"'
    // accumulate unescaped bytes into a String_Builder until closing unescaped '"'
    while c.pos < c.src.count {
        // if byte is '"' -> advance past quote and return owned string
        // if byte is control char < 0x20 -> record unescaped control char error and return false
        // if byte is '\\' -> decode escape sequence: '"', '\\', '/', 'b', 'f', 'n', 'r', 't', or 'uXXXX'
            // for '\uXXXX', parse 4 hex digits; if high surrogate (0xD800..0xDBFF) followed by '\u' low surrogate (0xDC00..0xDFFF), combine into supplemental codepoint
            // encode codepoint to UTF-8 via json_append_utf8
        // otherwise append raw byte and advance pos and col
    }
    // if loop ends without closing quote, record unterminated string error and return false
}

json_parse_bool :: (c: *Json_Cursor) -> (val: bool, ok: bool) {
    // skip whitespace
    // if remaining bytes start with "true" -> advance 4 bytes and return true, true
    // if remaining bytes start with "false" -> advance 5 bytes and return false, true
    // otherwise record expected boolean error at line:col and return false, false
}

json_parse_string_array :: (c: *Json_Cursor, out: *[..] string) -> bool {
    // skip whitespace and require '['
    // skip whitespace; if immediate ']' -> advance and return true (empty array)
    while c.pos < c.src.count {
        // parse element via json_parse_string; abort on error
        // append owned string to out
        // skip whitespace
        // if next byte is ',' -> advance and continue to next element
        // if next byte is ']' -> advance and return true
        // otherwise record expected ',' or ']' error and return false
    }
    // if EOF reached before ']', record unterminated array error and return false
}

json_skip_value :: (c: *Json_Cursor, depth := 0) -> bool {
    // guard against runaway nesting (max depth 64) for forward-compatible skipping of unknown keys
    // skip whitespace and dispatch on next byte:
    // '"' -> parse string and discard freed result
    // '{' -> loop key ':' value pairs separated by ',' until '}'
    // '[' -> loop values via recursive json_skip_value separated by ',' until ']'
    // 't' / 'f' / 'n' -> consume exact literal "true", "false", or "null"
    // '-' or '0'..'9' -> consume JSON number grammar (optional '-', digits, optional frac, optional exp)
    // otherwise record unexpected token error at line:col and return false
}

parse_card_status :: (raw: string) -> Card_Status {
    // map "generated" -> .GENERATED, "edited" -> .EDITED, anything else (including "skeleton") -> .SKELETON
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

// <~>
// Parses a single 15-key /concept-map JSON card into a Concept_Node, falling back
// cleanly on omitted optional fields while surfacing line:col errors for invalid JSON.
// Called by load_concept_folder on startup and poll_and_reload_changes on live edits.
// <~>
parse_concept_json_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    // read entire file from disk; return read error if unreadable
    // initialize Json_Cursor at pos 0, line 1, col 1; set defaults in_scope = true, status = .SKELETON
    // track saw_foundational = false so omitted foundational key can be inferred from prerequisites.count == 0

    // require opening '{' after skipping leading whitespace (and optional UTF-8 BOM)
    // handle empty object '{}' cleanly
    while true {
        // parse field key via json_parse_string and require ':' separator
        // dispatch known 15 schema keys into out_node:
            // "id", "title", "domain", "description", "role", "depth_tier", "lesson" -> json_parse_string
            // "in_scope" -> json_parse_bool
            // "foundational" -> json_parse_bool and set saw_foundational = true
            // "status" -> json_parse_string then parse_card_status
            // "tags", "lesson_tags", "prerequisites", "composed_of", "related" -> json_parse_string_array
            // any unknown key -> skip cleanly via json_skip_value for forward compatibility
        // on any parse error, return false with formatted "file_path:line:col: err"
        // expect ',' to continue or '}' to finish object; fail on any other token
    }

    // finalize fallback metadata:
    // if out_node.id is empty -> derive from filename_stem(file_path)
    // if out_node.title is empty -> copy out_node.id
    // if !saw_foundational -> set out_node.foundational = (out_node.prerequisites.count == 0)
    // populate out_node.file_path, out_node.rel_path via compute_relative_path, and out_node.is_external = false
    // return true, ""
}

// <~>
// Rebuilds reverse prerequisite pointers (node.dependents) across all loaded cards so
// the Card Reader can show "Used By" chips on foundational cards and uncreated stubs.
// <~>
rebuild_dependent_links :: (graph: *Concept_Graph) {
    for *node: graph.nodes {
        // reset node.dependents array without reallocating backing buffer
    }

    for node, src_idx: graph.nodes {
        // skip external stubs since they carry no prerequisite list of their own
        for prereq_id: node.prerequisites {
            // resolve prereq_id in graph.index_by_id
            // if found and src_idx is not already in target.dependents, append src_idx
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

    // <~>
    // Loads every discovered .json card into the graph, builds stub nodes for
    // unmaterialized prerequisites, and computes reverse dependent links for navigation.
    // <~>
    for file_path: discovered_files {
        // parse .json card via parse_concept_json_file into a fresh Concept_Node
        // if ok and node.id is not yet in app.graph.index_by_id
            // set default card size .{180, 56}, parse node.lesson via parse_node_markdown_content
            // append node to app.graph.nodes and register id -> idx in index_by_id
        // else on parse failure
            // store formatted error in app.graph.last_reload_err without aborting remaining cards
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

    // <~>
    // Applies hot-reloaded .json edits, deletions, and newly created Mode B prerequisite
    // cards in place while preserving manual graph positions, selection, and trail state.
    // <~>
    tree_dirty := false;
    for changed_path: watcher.dirty_paths {
        // if changed_path no longer exists on disk
            // find matching node by file_path, demote it back to an external stub (is_external = true, clear file_path/rel_path/lesson/parsed blocks/foundational)
            // keep selected_node_idx intact so the Reader smoothly shows the stub state instead of closing abruptly
            // mark tree_dirty = true and continue

        // parse updated .json card via parse_concept_json_file
        // if parse fails -> store error in app.graph.last_reload_err and keep previous card state intact

        // clear last_reload_err and look up temp_node.id in app.graph.index_by_id
        // if found in graph.nodes
            // if title, rel_path, in_scope, foundational, status, or is_external changed -> mark tree_dirty = true
            // if upgrading an existing is_external stub (e.g. Mode B just created concepts/<id>.json) -> resize node to .{180, 56}
            // overwrite all 15 JSON schema fields (title, domain, description, role, depth_tier, in_scope, foundational, status, tags, lesson_tags, prerequisites, composed_of, related, lesson, file_path, rel_path) and set is_external = false
            // re-parse existing.lesson via parse_node_markdown_content
        // else (brand-new .json card)
            // assign size .{180, 56} and pos .{0, 0}, parse lesson via parse_node_markdown_content
            // append to app.graph.nodes, register in index_by_id, and mark tree_dirty = true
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
