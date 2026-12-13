// <~>
// Defines shared data types for the 3-pane concept map app: Markdown/YAML concept
// nodes, recursive folder-tree sidebar state, docked card reader with history,
// typography font handles, and graph canvas state.
// <~>
#import "Basic";
#import "Hash_Table";
#import "Math";
#import "ImGui";

Concept_Format :: enum {
    MARKDOWN;
    YAML;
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

// <~>
// Unifies parsed card content into a single ordered list of Markdown rich blocks
// used by both native .md cards and read-only .yaml fallback cards.
// <~>
Parsed_Card_Content :: struct {
    body_blocks:  [..] Rich_Block;
    content_hash: u64;
}

// <~>
// Represents a directory or concept leaf in the left folder-navigation tree.
// Leaf entries point into Concept_Graph.nodes via concept_idx (-1 for directories).
// <~>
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

// <~>
// Tracks the docked right-hand Card Reader pane, active card selection, and
// back/forward navigation history when following wikilinks or relationship chips.
// <~>
Reader_State :: struct {
    is_open:           bool;
    width:             float;
    selected_node_idx: int;
    history:           [..] int;
    history_pos:       int;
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
    role:           string;
    depth_tier:     string;
    file_path:      string;
    rel_path:       string;
    format:         Concept_Format;
    is_external:    bool;

    prerequisites:  [..] string;
    composed_of:    [..] string;
    related:        [..] string;

    raw_body:       string;
    definition:     string;
    mechanics:      string;
    rules:          [..] string;
    notes:          string;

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
