// <~>
// Core data structures shared across the YAML loader, interactive graph canvas,
// and resizable Markdown/LaTeX card windows. Owns the in-memory concept graph,
// per-node layout/fold state, parsed rich-text blocks, and math texture cache entries.
// <~>

#import "Basic";
#import "Hash_Table";
#import "Math";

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
}

Inline_Span :: struct {
    kind: Inline_Span_Kind;
    text: string;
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
    kind: Rich_Block_Kind;
    heading_level: int;
    list_index: int;
    raw_text: string;
    language: string;
    spans: [..] Inline_Span;
}

Parsed_Card_Content :: struct {
    definition_blocks: [..] Rich_Block;
    mechanics_blocks:  [..] Rich_Block;
    rules_blocks:      [..] [..] Rich_Block;
    notes_blocks:      [..] Rich_Block;
    content_hash:      u64;
}

Card_Window_State :: struct {
    is_open:      bool;
    has_pos:      bool;
    window_pos:   Vector2;
    window_size:  Vector2;
    scroll_y:     float;
    bring_to_front: bool;
}

Concept_Node :: struct {
    id:            string;
    title:         string;
    domain:        string;
    role:          string;
    depth_tier:    string;
    file_path:     string;
    is_external:   bool;

    prerequisites: [..] string;
    composed_of:   [..] string;
    related:       [..] string;

    definition:    string;
    mechanics:     string;
    rules:         [..] string;
    notes:         string;

    pos:           Vector2;
    size:          Vector2;
    has_manual_pos: bool;
    is_selected:   bool;

    card:          Card_Window_State;
    parsed:        Parsed_Card_Content;
}

Concept_Graph :: struct {
    root_dir:        string;
    concepts_dir:    string;
    nodes:           [..] Concept_Node;
    index_by_id:     Table(string, int);
    last_reload_err: string;
    revision:        u64;
}

Canvas_State :: struct {
    pan_offset:        Vector2;
    zoom:              float;
    dragging_node_idx: int;
    drag_grab_offset:  Vector2;
    is_panning:        bool;
    hovered_node_idx:  int;

    show_prerequisites: bool;
    show_composed_of:   bool;
    show_related:       bool;
    show_external_refs: bool;
    all_nodes_folded:   bool;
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
    entries:       Table(u64, Math_Texture_Entry);
    cache_dir:     string;
    tool_available: bool;
}

App_State :: struct {
    graph:       Concept_Graph;
    canvas:      Canvas_State;
    math_cache:  Math_Renderer_Cache;
    search_buf:  [256] u8;
    folder_buf:  [512] u8;
    show_folder_modal: bool;
    should_quit: bool;
}
