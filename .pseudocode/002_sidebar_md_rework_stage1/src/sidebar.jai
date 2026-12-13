// <~>
// Renders the docked left side-navigation panel with a collapsible folder tree,
// an All Cards list tab, live text filtering, and a right-edge drag splitter.
// Selecting any card opens it in the right Card Reader and focuses the graph canvas.
// <~>
#import "Basic";
#import "String";
#import "Math";
#import "ImGui";
#import "Hash_Table";
#import "Sort";

#scope_file

// <~>
// Tests whether a folder subtree contains at least one card matching filter_str
// so non-matching branches stay hidden while matching folders auto-expand.
// <~>
tree_node_matches_filter :: (graph: *Concept_Graph, tree: *Folder_Tree_Node, filter_str: string) -> bool {
    // if filter_str is empty, return true
    // if tree is a leaf card
        // look up Concept_Node by tree.concept_idx
        // return true if filter_str matches title, id, domain, or rel_path (case-insensitive)
    // if tree is a directory
        for *child: tree.children {
            // if tree_node_matches_filter(graph, child, filter_str) is true, return true
        }
        // return false
}

// <~>
// Recursively draws folder headers (with child card counts) and selectable card
// leaves inside the Folders navigation tab.
// <~>
render_folder_tree_node :: (app: *App_State, tree: *Folder_Tree_Node, filter_str: string, canvas_size: Vector2) {
    // skip node entirely if tree_node_matches_filter returns false

    // if tree.is_dir
        // build tree node flags (SpanAvailWidth | FramePadding)
        // when filter_str is non-empty, force node open via SetNextItemOpen(true, .Always)
        // otherwise apply persisted tree.expanded state via SetNextItemOpen(tree.expanded, .Once)
        // render ImGui.TreeNodeEx with folder label and right-aligned muted count badge "(card_count)"
        // update tree.expanded and persist in app.sidebar.expanded_dirs when filter_str is empty
        // if tree node is open
            for *child: tree.children {
                // call render_folder_tree_node(app, child, filter_str, canvas_size)
            }
            // call ImGui.TreePop()
    // else (card leaf)
        // look up Concept_Node from app.graph.nodes[tree.concept_idx]
        // determine is_selected = (app.reader.selected_node_idx == tree.concept_idx)
        // render full-width ImGui.Selectable with node.title and muted ".md"/".yaml" format tag on right
        // if clicked
            // call select_concept_card(app, tree.concept_idx, push_history=true, center_camera=true, canvas_size)
}

// <~>
// Draws the flat, domain-grouped All Cards tab so users can browse or filter
// every local concept without expanding nested folders.
// <~>
render_all_cards_list :: (app: *App_State, filter_str: string, canvas_size: Vector2) {
    // collect indices of all local (non-external) nodes matching filter_str (title, id, domain)
    // sort matching indices alphabetically by node.title (case-insensitive)
    // if no cards match
        // show centered muted label "No matching cards" and return

    for node_idx: matching_indices {
        // look up node = *app.graph.nodes[node_idx]
        // render full-width ImGui.Selectable highlighted when node_idx == app.reader.selected_node_idx
        // display node.title on left and subtle muted role/format hint on right
        // if clicked
            // call select_concept_card(app, node_idx, push_history=true, center_camera=true, canvas_size)
    }
}

#scope_export

// <~>
// Renders the docked left navigation sidebar pinned under the toolbar, plus a
// 6px vertical splitter on its right edge to resize sidebar.width (180..480px).
// <~>
render_sidebar :: (app: *App_State, sidebar_pos: Vector2, sidebar_height: float, canvas_size: Vector2) {
    // return early if !app.sidebar.is_open

    // clamp app.sidebar.width within 180.0..480.0
    // position fixed borderless ImGui window at sidebar_pos with size (sidebar.width, sidebar_height)
    // use darker panel background (0.106, 0.118, 0.145, 1.0) and subtle 1px right border line

    // top header strip: show active folder basename in accent color on left and collapse "<" button on right
    // if collapse button clicked, set app.sidebar.is_open = false

    // navigation tab strip ("Folders" | "All") switching app.sidebar.active_tab between .FOLDERS and .ALL_CARDS
    // live filter row: full-width InputTextWithHint("##SidebarFilter", "Filter cards...") plus small "x" clear button when non-empty
    // draw horizontal separator

    // scrollable content region filling remaining sidebar height
    // if app.graph.nodes.count == 0
        // show muted text "No concept folder loaded" and "Open Folder..." button opening app.show_folder_modal
    // else if app.sidebar.active_tab == .FOLDERS
        // if sidebar.root_tree.children is empty, show muted label "No concept files found"
        // else render each top-level child of sidebar.root_tree via render_folder_tree_node
    // else
        // render flat sorted list via render_all_cards_list

    // end sidebar ImGui window

    // <~> Right-edge vertical resize splitter overlays the seam between sidebar and graph canvas. <~>
    // place 6px-wide invisible drag window/handle centered on sidebar_pos.x + sidebar.width
    // show ResizeEW cursor and subtle accent highlight line on hover or active drag
    // while dragging left mouse button, update app.sidebar.width += io.MouseDelta.x clamped to 180.0..480.0
}
