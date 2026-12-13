// <~>
// Loads concept-map YAML files from a folder's `concepts/` directory and watches
// for live edits on disk. Preserves node positions and open card window states
// across reloads so editing YAML files updates the graph and cards in real time.
// <~>

#import "Basic";
#import "File";
#import "File_Utilities";
#import "File_Watcher";
#import "String";
#import "Hash";
#import "Hash_Table";

Concept_Watcher :: struct {
    watcher:       File_Watcher(void);
    is_watching:   bool;
    dirty_paths:   [..] string;
    full_rescan:   bool;
    last_event_ms: s64;
}

// <~>
// Parses a single concept-map YAML file into a Concept_Node, supporting scalar
// fields, quoted strings, YAML lists (`- item`), and multiline block scalars (`|` and `>`).
// Returns false with an error message if the file cannot be read or lacks an `id`.
// <~>
parse_concept_yaml_file :: (file_path: string, out_node: *Concept_Node) -> (ok: bool, err: string) {
    // read entire UTF-8 file from file_path; if read fails, return false with IO error
    // split content into lines preserving indentation for block scalars and list items
    // initialize parser state: current_key = "", in_block_scalar = false, block_fold = false, block_indent = -1

    for line: lines {
        // if inside a multiline block scalar (| or >)
            // if line is empty or indented at least block_indent spaces
                // strip block_indent leading spaces and append to active field buffer (newline for |, space for >)
                // continue to next line
            // else
                // flush accumulated block scalar into out_node field and exit block scalar mode

        // skip blank lines and comment lines starting with '#' after leading spaces
        // if trimmed line starts with "- " and current_key is a list field (prerequisites, composed_of, related, rules)
            // unquote item value and append to matching array on out_node
            // continue to next line

        // split line on first ':' into key and raw_value (trimmed)
        // set current_key to trimmed key
        // if raw_value is "|" or "|-" or ">" or ">-"
            // enter block scalar mode (block_fold = true for '>' variants) and continue
        // if raw_value is "[]"
            // leave list empty and continue
        // if raw_value is non-empty
            // unquote double/single-quoted string and unescape \n, \t, \"
            // assign to matching scalar field on out_node (id, title, domain, role, depth_tier, definition, mechanics, notes)
    }

    // flush any trailing block scalar buffer at EOF
    // if out_node.id is empty, derive fallback id from filename stem (without .yaml)
    // if out_node.title is empty, set out_node.title to out_node.id
    // set out_node.file_path = copy_string(file_path) and out_node.is_external = false
    // return true, ""
}

// <~>
// Loads all `*.yaml` files from `<root_dir>/concepts/` into `graph`, creates
// lightweight external placeholder nodes for referenced IDs without local YAML files,
// and starts the directory watcher for live updates.
// <~>
load_concept_folder :: (graph: *Concept_Graph, watcher: *Concept_Watcher, root_dir: string) -> bool {
    // tear down any existing File_Watcher instance and clear previous graph nodes and index_by_id
    // resolve concepts_dir as "<root_dir>/concepts" (fallback to root_dir directly if concepts/ subdir does not exist)
    // verify concepts_dir exists; if not, store error in graph.last_reload_err and return false

    // list all files ending in ".yaml" or ".yml" in concepts_dir, sorted alphabetically by filename
    for yaml_path: yaml_files {
        // call parse_concept_yaml_file into a fresh Concept_Node
        // if parse succeeds
            // set default node size (180x56px) and default card window size (520x460px)
            // call parse_node_markdown_content to populate node.parsed blocks and content_hash
            // append node to graph.nodes and register node.id -> index in graph.index_by_id
        // else
            // record warning in graph.last_reload_err and continue loading remaining files
    }

    // resolve external references across all loaded nodes
    // call ensure_external_reference_nodes(graph) so edges to non-local IDs (e.g. "tree", "bit") have target nodes
    // call compute_initial_layout(graph) to arrange nodes cleanly on first load
    // load optional "<root_dir>/.layout" sidecar if present to restore saved manual node positions
    // initialize File_Watcher on concepts_dir with callback marking watcher.dirty_paths or watcher.full_rescan
    // increment graph.revision and return true
}

// <~>
// Polls the File_Watcher each frame with a 150ms debounce window and incrementally
// reloads modified, added, or deleted YAML files without disturbing node positions,
// camera pan/zoom, or open card windows.
// <~>
poll_and_reload_changes :: (graph: *Concept_Graph, watcher: *Concept_Watcher, now_ms: s64) -> bool {
    // if watcher.is_watching is false, return false
    // call process_changes(*watcher.watcher) to collect OS filesystem events into watcher.dirty_paths
    // if watcher.dirty_paths is empty and watcher.full_rescan is false, return false
    // if now_ms - watcher.last_event_ms < 150ms, return false to coalesce editor atomic-save bursts

    // <~> Merges updated YAML content into existing nodes while preserving UI state. <~>
    for changed_path: watcher.dirty_paths {
        // if file no longer exists on disk
            // find node matching changed_path; if found, mark it removed or convert to external if still referenced
            // continue
        // call parse_concept_yaml_file(changed_path) into temp_node
        // if parse fails
            // store parse error in graph.last_reload_err (keep previous valid node intact) and continue
        // look up temp_node.id in graph.index_by_id
        // if existing node found
            // copy updated metadata, edges, and text fields into existing node
            // preserve existing node.pos, node.has_manual_pos, node.is_selected, and node.card window state
            // recompute content_hash; if hash changed, call parse_node_markdown_content to refresh Rich_Blocks
        // else
            // place new node near center of current canvas view or neighbor centroid
            // call parse_node_markdown_content and append to graph.nodes and graph.index_by_id
    }

    // clear watcher.dirty_paths and reset watcher.full_rescan = false
    // call ensure_external_reference_nodes(graph) to add any newly referenced external IDs
    // increment graph.revision and return true
}

// <~>
// Scans all loaded nodes' prerequisite, composed_of, and related lists and creates
// ghost placeholder nodes (`is_external = true`) for any ID not backed by a local YAML file.
// <~>
ensure_external_reference_nodes :: (graph: *Concept_Graph) {
    // collect missing IDs into a temporary list to avoid mutating graph.nodes during iteration
    for node: graph.nodes {
        // if node.is_external is true, continue
        // check every ID in node.prerequisites, node.composed_of, and node.related
        // if ID is not in graph.index_by_id and not yet in missing_ids
            // append ID to missing_ids
    }

    for ext_id: missing_ids {
        // create Concept_Node with id = ext_id, title = ext_id, is_external = true, size = (150x42px)
        // append to graph.nodes and insert ext_id -> index into graph.index_by_id
    }
}
