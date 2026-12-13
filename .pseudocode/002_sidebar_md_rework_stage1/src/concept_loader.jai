// <~>
// Loads concept folders recursively from native Markdown (.md with YAML frontmatter)
// and read-only legacy .yaml files, builds the sidebar folder tree, and live-reloads
// file edits without losing layout positions or card selection.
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

count_leading_spaces :: (s: string) -> int {
    // count leading ASCII space bytes from index 0 and return count
}

unquote_yaml_string :: (raw: string) -> string {
    // trim surrounding whitespace from raw
    // if wrapped in double quotes, unescape \n, \t, \r, \", \\ and return heap copy
    // if wrapped in single quotes, return heap copy of inner slice
    // otherwise return heap copy of trimmed string
}

assign_scalar_field :: (node: *Concept_Node, key: string, value: string) {
    // assign value to matching metadata or legacy prose field on node
    // fields: id, title, domain, role, depth_tier, definition, mechanics, notes
    // free value when key is unrecognized
}

append_list_field :: (node: *Concept_Node, key: string, value: string) {
    // append value to matching list field on node (prerequisites, composed_of, related, rules)
    // free value when key is unrecognized
}

is_list_field :: (key: string) -> bool {
    // return true when key is prerequisites, composed_of, related, or rules
}

filename_stem :: (path: string) -> string {
    // extract filename without final dot extension and return heap copy
}

compute_relative_path :: (root_dir: string, full_path: string) -> string {
    // normalize forward slashes on both paths and strip trailing slash from root_dir
    // if full_path starts with root_dir + "/", return heap copy of trailing relative slice
    // otherwise return heap copy of filename only
}

is_hidden_segment :: (name: string) -> bool {
    // return true when directory or file name starts with "." (skips .git, .design-index, .pseudocode, .build)
}

is_supported_concept_file :: (path: string) -> bool {
    // return true when path ends with .md, .yaml, or .yml (case-insensitive)
}

// <~>
// Parses YAML key/value scalars, block scalars (|, >), and list items from a
// slice of lines. Shared by Markdown frontmatter parsing and legacy .yaml loading.
// <~>
parse_yaml_metadata_lines :: (lines: [] string, out_node: *Concept_Node) {
    // track current_key, block scalar state (literal vs folded, indent), and block buffer
    for raw_line: lines {
        // strip trailing \r from raw_line
        // if inside a block scalar
            // append blank lines as newline; detect first non-empty line indent
            // if line indent >= block_indent, append content with newline (literal) or space (folded)
            // else flush accumulated block scalar to current_key and process line normally

        // skip empty lines and lines starting with "#"
        // if trimmed line starts with "- " and current_key is a list field
            // unquote item text and append via append_list_field
            // continue

        // split on first ":" into key and raw_value; skip line if no colon exists
        // if raw_value is "|", "|-", ">", or ">-"
            // start block scalar capture for current_key
        // else if raw_value is "[]"
            // leave list empty and continue
        // else if raw_value is non-empty
            // unquote and assign via assign_scalar_field
    }
    // flush any trailing open block scalar into out_node
}

// <~>
// Converts legacy .yaml prose fields (definition, mechanics, rules, notes) into a
// single Markdown document so the Card Reader renders .md and .yaml identically.
// <~>
synthesize_yaml_markdown_body :: (node: *Concept_Node) -> string {
    // build markdown text with String_Builder
    // if node.definition is non-empty
        // append "## Definition\n" followed by node.definition and blank line
    // if node.mechanics is non-empty
        // append "## Mechanics\n" followed by node.mechanics and blank line
    // if node.rules is non-empty
        // append "## Rules\n" then each rule as a numbered item "1. ...", "2. ...", followed by blank line
    // if node.notes is non-empty
        // append "## Notes\n" followed by node.notes and blank line
    // return heap string from builder (empty string when all fields are empty)
}

extract_first_h1_title :: (markdown_body: string) -> string {
    // scan lines of markdown_body skipping empty leading lines
    // if a line starts with "# ", return trimmed heap copy of heading text
    // return empty string if no top-level heading is found
}

concept_watcher_callback :: (fw: *File_Watcher(Concept_Watcher), change: *File_Change, cw: *Concept_Watcher) {
    // return early if cw is null
    // ignore events whose path contains any hidden segment (starts with ".")
    // if change.events includes SCAN_CHILDREN, set cw.full_rescan = true
    // if change.full_path is a supported concept file (.md, .yaml, .yml)
        // deduplicate against cw.dirty_paths and append copy_string(change.full_path)
        // record current monotonic timestamp in milliseconds into cw.last_event_ms
}

sort_folder_tree_recursive :: (dir: *Folder_Tree_Node) {
    // sort dir.children placing directories before files, then case-insensitive alphabetical by name
    // compute dir.card_count as sum of direct leaf cards plus recursive child card_count
    for *child: dir.children {
        // if child.is_dir, recurse sort_folder_tree_recursive(child)
    }
}

#scope_export

// <~>
// Parses a native Markdown concept file with optional leading YAML frontmatter
// delimited by "---" lines. Falls back to first H1 heading or filename stem for title.
// <~>
parse_concept_markdown_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    // read entire file from disk; on failure return false with readable error message
    // split content into lines

    // detect optional YAML frontmatter starting on line 0 with trimmed "---"
    // if line 0 is "---"
        // scan forward for closing trimmed "---" or "..." line
        // if closing delimiter found
            // call parse_yaml_metadata_lines on frontmatter slice between delimiters
            // set body_start_line to closing delimiter + 1
        // else
            // treat entire file as body (body_start_line = 0) so malformed frontmatter never hides content
    // else
        // set body_start_line = 0

    // join remaining lines from body_start_line..end with "\n" into out_node.raw_body
    // finalize identity defaults
    // if out_node.id is empty, set id to filename_stem(file_path)
    // if out_node.title is empty, try extract_first_h1_title(out_node.raw_body), else copy out_node.id
    // set out_node.file_path, out_node.rel_path via compute_relative_path, format = .MARKDOWN, is_external = false
    // return true, ""
}

// <~>
// Parses a legacy read-only .yaml concept file and synthesizes its Markdown body
// so both formats share one rendering and navigation pipeline.
// <~>
parse_concept_yaml_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    // read entire file from disk; on failure return false with readable error message
    // split content into lines and call parse_yaml_metadata_lines(lines, out_node)
    // set out_node.raw_body = synthesize_yaml_markdown_body(out_node)
    // if out_node.id is empty, set id to filename_stem(file_path)
    // if out_node.title is empty, copy out_node.id
    // set out_node.file_path, out_node.rel_path via compute_relative_path, format = .YAML, is_external = false
    // return true, ""
}

parse_concept_file :: (file_path: string, root_dir: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    // if file_path ends with ".md" (case-insensitive), call parse_concept_markdown_file
    // otherwise call parse_concept_yaml_file
}

// <~>
// Rebuilds the hierarchical Folder_Tree_Node structure from all local Concept_Nodes'
// relative paths, restoring previously expanded folder states across reloads.
// <~>
rebuild_folder_tree :: (graph: *Concept_Graph, sidebar: *Sidebar_State) {
    // reset sidebar.root_tree children and metadata (name = path_filename(graph.root_dir), is_dir = true, expanded = true)
    for node, idx: graph.nodes {
        // skip external placeholder nodes
        // split node.rel_path on "/" into path segments
        // walk/create intermediate Folder_Tree_Node directory entries under sidebar.root_tree
            // set expanded from sidebar.expanded_dirs table (default true for top-level folders)
        // append leaf Folder_Tree_Node with name = node.title, rel_path = node.rel_path, is_dir = false, concept_idx = idx
    }
    // sort every directory recursively and compute aggregate card_count badges via sort_folder_tree_recursive
}

// <~>
// Loads a concept root folder recursively (.md preferred over .yaml on duplicate id),
// builds the graph and sidebar folder tree, and starts a recursive file watcher.
// <~>
load_concept_folder :: (app: *App_State, watcher: *Concept_Watcher, root_dir: string) -> bool {
    // stop and reset any existing File_Watcher and clear dirty_paths/full_rescan
    // reset graph.nodes, graph.index_by_id, graph.last_reload_err, and reader selection/history

    // trim trailing slashes from root_dir and verify directory exists; record error and return false if missing
    // recursively collect all supported files (.md, .yaml, .yml) under root_dir, skipping hidden dirs/files
    // sort collected paths so .md files are processed before .yaml/.yml files (ensuring .md takes precedence per id)

    for file_path: discovered_files {
        // parse concept file into temporary Concept_Node via parse_concept_file
        // if parse succeeds
            // if node.id already exists in graph.index_by_id (e.g. .md already loaded), skip duplicate .yaml
            // set default node.size = .{180, 56} and call parse_node_markdown_content(*node)
            // append node to graph.nodes and register id -> idx in graph.index_by_id
        // else
            // store error in graph.last_reload_err and continue loading remaining files
    }

    // add external placeholder nodes via ensure_external_reference_nodes(*app.graph)
    // compute initial force-directed layout via compute_initial_layout(*app.graph)
    // build sidebar folder tree via rebuild_folder_tree(*app.graph, *app.sidebar)
    // init recursive File_Watcher on graph.root_dir (merge_window_seconds = 0.05, watch_recursively = true)
    // increment graph.revision and return true
}

// <~>
// Debounces recursive file-watcher events (150ms) and reloads changed, added, or
// deleted concept files in place while preserving layout positions and card selection.
// <~>
poll_and_reload_changes :: (app: *App_State, watcher: *Concept_Watcher, now_ms: s64) -> bool {
    // return false if watcher is not active
    // call process_changes(*watcher.watcher)
    // return false if no dirty_paths and no full_rescan, or if elapsed time since last_event_ms < 150ms

    // track tree_dirty flag (true when files are added, deleted, or retitled)
    for changed_path: watcher.dirty_paths {
        // if changed_path no longer exists on disk
            // find matching local node by file_path, convert it to external placeholder, clear file_path/rel_path
            // if reader.selected_node_idx pointed to it, clear selection (-1)
            // mark tree_dirty = true and continue

        // parse changed_path via parse_concept_file; on error store in graph.last_reload_err and continue
        // if node.id already exists in graph.index_by_id
            // update metadata, edges, format, file_path, rel_path, and raw_body in place (preserving node.pos)
            // re-parse markdown blocks via parse_node_markdown_content(existing)
            // if title or rel_path changed, mark tree_dirty = true
        // else
            // initialize new node size = .{180, 56}, pos = .{0, 0}, parse markdown blocks, append to graph.nodes
            // mark tree_dirty = true
    }

    // clear watcher.dirty_paths and full_rescan
    // update external reference placeholders via ensure_external_reference_nodes(*app.graph)
    // if tree_dirty, call rebuild_folder_tree(*app.graph, *app.sidebar)
    // increment graph.revision and return true
}

ensure_external_reference_nodes :: (graph: *Concept_Graph) {
    // scan prerequisites, composed_of, and related across all local nodes
    // collect unique referenced ids not yet present in graph.index_by_id
    for ext_id: missing_ids {
        // create placeholder Concept_Node (is_external = true, size = .{150, 42}) and register in graph.index_by_id
    }
}
