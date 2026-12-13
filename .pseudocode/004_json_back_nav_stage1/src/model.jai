#import "Basic";
#import "Hash_Table";
#import "Math";
#import "ImGui";

// <~>
// Reworked concept map data model for 15-key /concept-map JSON cards, prerequisite
// drill-down trails, reverse dependent links, and canvas chain-depth caching.
// Shared across concept_loader.jai, main.jai, sidebar.jai, graph_canvas.jai, and card_renderer.jai.
// <~>
Card_Status :: enum {
    SKELETON;
    GENERATED;
    EDITED;
}

Nav_Origin :: enum {
    DIRECT;
    PREREQ_DRILL;
    BREADCRUMB;
    HISTORY;
}

Sidebar_Tab :: enum {
    FOLDERS;
    ALL_CARDS;
}

Edge_Kind :: enum {
    PREREQUISITE;
    COMPOSED_OF;
    RELATED;
}

Inline_Span_Kind :: enum {
    TEXT;
    BOLD;
    ITALIC;
    INLINE_CODE;
    INLINE_MATH;
    CONCEPT_LINK;
    HYPERLINK;
}

Inline_Span :: struct {
    kind:      Inline_Span_Kind;
    text:      string;
    target_id: string;
}

Rich_Block_Kind :: enum {
    HEADING;
    PARAGRAPH;
    BULLET_ITEM;
    NUMBERED_ITEM;
    CODE_BLOCK;
    BLOCKQUOTE;
    DISPLAY_MATH;
    HORIZONTAL_RULE;
}

Rich_Block :: struct {
    kind:          Rich_Block_Kind;
    heading_level: int;
    list_index:    int;
    raw_text:      string;
    language:      string;
    spans:         [..] Inline_Span;
}

Parsed_Card_Content :: struct {
    body_blocks:  [..] Rich_Block;
    content_hash: u64;
}

Folder_Tree_Node :: struct {
    name:        string;
    rel_path:    string;
    is_dir:      bool;
    concept_idx: int;
    card_count:  int;
    expanded:    bool;
    children:    [..] Folder_Tree_Node;
}

Sidebar_State :: struct {
    is_open:         bool;
    width:           float;
    active_tab:      Sidebar_Tab;
    filter_buf:      [256] u8;
    root_tree:       Folder_Tree_Node;
    expanded_dirs:   Table(string, bool);
}

Reader_State :: struct {
    is_open:           bool;
    width:             float;
    selected_node_idx: int;
    history:           [..] int;
    history_pos:       int;
    prereq_trail:      [..] int;
    scroll_to_top:     bool;
}

Font_Set :: struct {
    regular: *ImGui.ImFont;
    bold:    *ImGui.ImFont;
    italic:  *ImGui.ImFont;
    mono:    *ImGui.ImFont;
    h1:      *ImGui.ImFont;
    h2:      *ImGui.ImFont;
    h3:      *ImGui.ImFont;
}

Concept_Node :: struct {
    id:             string;
    title:          string;
    domain:         string;
    description:    string;
    role:           string;
    depth_tier:     string;
    in_scope:       bool;
    foundational:   bool;
    status:         Card_Status;
    file_path:      string;
    rel_path:       string;
    is_external:    bool;

    tags:           [..] string;
    lesson_tags:    [..] string;
    prerequisites:  [..] string;
    composed_of:    [..] string;
    related:        [..] string;
    dependents:     [..] int;

    lesson:         string;

    pos:            Vector2;
    size:           Vector2;
    has_manual_pos: bool;
    is_selected:    bool;

    parsed:         Parsed_Card_Content;
}

Concept_Graph :: struct {
    root_dir:        string;
    nodes:           [..] Concept_Node;
    index_by_id:     Table(string, int);
    last_reload_err: string;
    revision:        u64;
}

Canvas_State :: struct {
    pan_offset:         Vector2;
    zoom:               float;
    dragging_node_idx:  int;
    drag_grab_offset:   Vector2;
    drag_start_mouse:   Vector2;
    drag_moved:         bool;
    is_panning:         bool;
    hovered_node_idx:   int;

    show_prerequisites: bool;
    show_composed_of:   bool;
    show_related:       bool;
    show_external_refs: bool;

    prereq_chain_depth: [..] int;
    chain_cache_node:   int;
    chain_cache_rev:    u64;
}

Math_Tex_Status :: enum {
    PENDING;
    READY;
    FAILED;
}

Math_Texture_Entry :: struct {
    latex_source: string;
    is_display:   bool;
    status:       Math_Tex_Status;
    texture_id:   u32;
    width:        int;
    height:       int;
    fallback_txt: string;
}

Math_Renderer_Cache :: struct {
    entries:        Table(u64, Math_Texture_Entry);
    cache_dir:      string;
    tool_available: bool;
}

App_State :: struct {
    graph:             Concept_Graph;
    canvas:            Canvas_State;
    sidebar:           Sidebar_State;
    reader:            Reader_State;
    fonts:             Font_Set;
    math_cache:        Math_Renderer_Cache;
    folder_buf:        [512] u8;
    show_folder_modal: bool;
    should_quit:       bool;
}
