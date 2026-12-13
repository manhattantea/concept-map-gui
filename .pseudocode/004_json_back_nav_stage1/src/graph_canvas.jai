#import "Basic";
#import "Math";
#import "ImGui";
#import "Hash_Table";
#import "String";

#scope_file

rgba_u32 :: (r: u8, g: u8, b: u8, a: u8 = 255) -> u32 {
    return (cast(u32) a << 24) | (cast(u32) b << 16) | (cast(u32) g << 8) | cast(u32) r;
}

world_to_screen :: (canvas: *Canvas_State, canvas_pos: Vector2, world_pos: Vector2) -> Vector2 {
    return .{
        canvas_pos.x + (world_pos.x + canvas.pan_offset.x) * canvas.zoom,
        canvas_pos.y + (world_pos.y + canvas.pan_offset.y) * canvas.zoom,
    };
}

screen_to_world :: (canvas: *Canvas_State, canvas_pos: Vector2, screen_pos: Vector2) -> Vector2 {
    return .{
        (screen_pos.x - canvas_pos.x) / canvas.zoom - canvas.pan_offset.x,
        (screen_pos.y - canvas_pos.y) / canvas.zoom - canvas.pan_offset.y,
    };
}

draw_directed_edge :: (draw_list: *ImGui.ImDrawList, p1: Vector2, p2: Vector2, color: u32, thickness: float, with_arrow: bool) {
    dx := p2.x - p1.x;
    dy := p2.y - p1.y;
    dist := sqrt(dx * dx + dy * dy);
    if dist < 1.0 return;

    draw_list.AddLine(draw_list, p1, p2, color, thickness);

    if with_arrow {
        nx := dx / dist;
        ny := dy / dist;
        tip := Vector2.{ p2.x - nx * 24.0, p2.y - ny * 24.0 };
        arrow_len := 8.0;
        arrow_w := 4.5;
        left := Vector2.{ tip.x - nx * arrow_len - ny * arrow_w, tip.y - ny * arrow_len + nx * arrow_w };
        right := Vector2.{ tip.x - nx * arrow_len + ny * arrow_w, tip.y - ny * arrow_len - nx * arrow_w };
        draw_list.AddTriangleFilled(draw_list, tip, left, right, color);
    }
}

// <~>
// Computes shortest backward hop depth from the currently selected concept through
// prerequisites using cycle-safe BFS, caching the depth array until selection or
// graph revision changes. Drives canvas chain highlighting and external stub visibility.
// <~>
refresh_prereq_chain_cache :: (app: *App_State) {
    // return early if chain_cache_node == app.reader.selected_node_idx, chain_cache_rev == app.graph.revision, and prereq_chain_depth.count == app.graph.nodes.count
    // resize prereq_chain_depth to app.graph.nodes.count and initialize every entry to -1 (unvisited)
    // record chain_cache_node and chain_cache_rev
    // if selected_node_idx is out of range -> return early

    // run cycle-safe BFS from selected_node_idx (depth 0) using a queue of node indices
    // set prereq_chain_depth[selected_node_idx] = 0 and enqueue selected_node_idx
    // while queue head < queue count
        // pop curr_idx and read curr_depth = prereq_chain_depth[curr_idx]
        // for each prereq_id in graph.nodes[curr_idx].prerequisites
            // look up p_idx in graph.index_by_id
            // if found and prereq_chain_depth[p_idx] == -1
                // set prereq_chain_depth[p_idx] = curr_depth + 1 and enqueue p_idx
}

is_node_visible_on_canvas :: (app: *App_State, node_idx: int) -> bool {
    // return true if node is not external, or show_external_refs is enabled, or node is inside the active prerequisite chain (prereq_chain_depth[node_idx] >= 0)
}

#scope_export

compute_initial_layout :: (graph: *Concept_Graph) {
    n := graph.nodes.count;
    if n == 0 return;

    local_idx := 0;
    ext_idx := 0;
    cols := max(cast(int) sqrt(cast(float) n), 4);

    for *node: graph.nodes {
        if node.has_manual_pos continue;
        if node.is_external {
            angle := cast(float) ext_idx * 0.45;
            radius := 900.0 + cast(float)(ext_idx % 3) * 140.0;
            node.pos = .{ cos(angle) * radius, sin(angle) * radius };
            ext_idx += 1;
        } else {
            col := local_idx % cols;
            row := local_idx / cols;
            node.pos = .{
                cast(float)(col - cols / 2) * 260.0,
                cast(float)(row - (n / cols) / 2) * 130.0,
            };
            local_idx += 1;
        }
    }

    disp := NewArray(n, Vector2);
    defer array_free(disp);

    ideal_len :: 240.0;
    repulsion_k :: ideal_len * ideal_len;

    for iter: 0..79 {
        for i: 0..n-1 {
            disp[i] = .{0, 0};
        }

        // Pairwise Coulomb repulsion
        for i: 0..n-1 {
            for j: i+1..n-1 {
                dx := graph.nodes[i].pos.x - graph.nodes[j].pos.x;
                dy := graph.nodes[i].pos.y - graph.nodes[j].pos.y;
                dist := sqrt(dx * dx + dy * dy);
                if dist < 16.0 {
                    dist = 16.0;
                    dx = 16.0;
                    dy = 0.0;
                }
                force := repulsion_k / dist;
                fx := (dx / dist) * force * 0.04;
                fy := (dy / dist) * force * 0.04;
                disp[i].x += fx;
                disp[i].y += fy;
                disp[j].x -= fx;
                disp[j].y -= fy;
            }
        }

        // Hooke spring attraction along edges
        apply_springs :: (graph: *Concept_Graph, disp: [] Vector2, src_idx: int, targets: [] string, strength: float) {
            for target_id: targets {
                dst_idx, found := table_find(*graph.index_by_id, target_id);
                if !found || dst_idx == src_idx continue;
                dx := graph.nodes[dst_idx].pos.x - graph.nodes[src_idx].pos.x;
                dy := graph.nodes[dst_idx].pos.y - graph.nodes[src_idx].pos.y;
                dist := sqrt(dx * dx + dy * dy);
                if dist < 1.0 continue;
                force := (dist - ideal_len) * strength;
                fx := (dx / dist) * force;
                fy := (dy / dist) * force;
                disp[src_idx].x += fx;
                disp[src_idx].y += fy;
                disp[dst_idx].x -= fx;
                disp[dst_idx].y -= fy;
            }
        }

        for i: 0..n-1 {
            apply_springs(graph, disp, i, graph.nodes[i].prerequisites, 0.035);
            apply_springs(graph, disp, i, graph.nodes[i].composed_of, 0.030);
            apply_springs(graph, disp, i, graph.nodes[i].related, 0.012);
        }

        // Gentle center gravity + capped integration
        for i: 0..n-1 {
            if graph.nodes[i].has_manual_pos continue;
            disp[i].x -= graph.nodes[i].pos.x * 0.02;
            disp[i].y -= graph.nodes[i].pos.y * 0.02;

            dlen := sqrt(disp[i].x * disp[i].x + disp[i].y * disp[i].y);
            if dlen > 24.0 {
                disp[i].x = (disp[i].x / dlen) * 24.0;
                disp[i].y = (disp[i].y / dlen) * 24.0;
            }
            graph.nodes[i].pos.x += disp[i].x;
            graph.nodes[i].pos.y += disp[i].y;
        }
    }
}

center_canvas_on_node :: (app: *App_State, node: *Concept_Node, canvas_size: Vector2) {
    app.canvas.pan_offset = .{
        (canvas_size.x * 0.5) / app.canvas.zoom - node.pos.x,
        (canvas_size.y * 0.5) / app.canvas.zoom - node.pos.y,
    };
}

render_graph_canvas :: (app: *App_State, canvas_pos: Vector2, canvas_size: Vector2) {
    ImGui.SetNextWindowPos(canvas_pos);
    ImGui.SetNextWindowSize(canvas_size);
    win_flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoScrollWithMouse | .NoCollapse | .NoBringToFrontOnFocus | .NoNavFocus;

    ImGui.PushStyleVar(.WindowPadding, .{0, 0});
    ImGui.PushStyleColor(.WindowBg, .{0.094, 0.106, 0.125, 1.0});
    ImGui.Begin("##GraphCanvas", null, win_flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

    draw_list := ImGui.GetWindowDrawList();
    io := ImGui.GetIO();
    canvas_hovered := ImGui.IsWindowHovered();

    // Background dot grid
    grid_step := 48.0 * app.canvas.zoom;
    if grid_step >= 8.0 {
        grid_col := rgba_u32(45, 52, 64, 140);
        off_x := fmod_cycling(app.canvas.pan_offset.x * app.canvas.zoom, grid_step);
        off_y := fmod_cycling(app.canvas.pan_offset.y * app.canvas.zoom, grid_step);
        x := canvas_pos.x + off_x;
        while x < canvas_pos.x + canvas_size.x {
            y := canvas_pos.y + off_y;
            while y < canvas_pos.y + canvas_size.y {
                draw_list.AddCircleFilled(draw_list, .{x, y}, 1.3, grid_col);
                y += grid_step;
            }
            x += grid_step;
        }
    }

    // Pan & cursor-anchored zoom
    if canvas_hovered {
        if ImGui.IsMouseDragging(.Middle, 0.0) || ImGui.IsMouseDragging(.Right, 0.0) {
            app.canvas.pan_offset.x += io.MouseDelta.x / app.canvas.zoom;
            app.canvas.pan_offset.y += io.MouseDelta.y / app.canvas.zoom;
        }
        if io.MouseWheel != 0.0 {
            before_world := screen_to_world(*app.canvas, canvas_pos, io.MousePos);
            new_zoom := clamp(app.canvas.zoom * (1.0 + io.MouseWheel * 0.12), 0.25, 2.5);
            app.canvas.zoom = new_zoom;
            app.canvas.pan_offset.x = (io.MousePos.x - canvas_pos.x) / new_zoom - before_world.x;
            app.canvas.pan_offset.y = (io.MousePos.y - canvas_pos.y) / new_zoom - before_world.y;
        }
    }

    // Pass 1: Directed edges
    // <~>
    // Refreshes the backward prerequisite chain cache before drawing edges and nodes so
    // the entire drill-down chain toward foundational/smallest concepts stays highlighted
    // and any external prerequisite stubs in that chain remain visible even when global
    // External Refs are toggled off.
    // <~>
    refresh_prereq_chain_cache(app);

    has_selection := app.reader.selected_node_idx >= 0 && app.reader.selected_node_idx < app.graph.nodes.count;
    col_prereq       := rgba_u32(78, 168, 222, 190);
    col_prereq_hi    := rgba_u32(78, 168, 222, 255);
    col_prereq_chain := rgba_u32(64, 214, 200, 225);
    col_prereq_dim   := rgba_u32(78, 168, 222, 66);
    col_comp         := rgba_u32(244, 162, 97, 190);
    col_comp_hi      := rgba_u32(244, 162, 97, 255);
    col_comp_dim     := rgba_u32(244, 162, 97, 66);
    col_rel          := rgba_u32(155, 137, 179, 120);
    col_rel_hi       := rgba_u32(155, 137, 179, 255);
    col_rel_dim      := rgba_u32(155, 137, 179, 42);

    for *node, src_idx: app.graph.nodes {
        // skip src_idx when !is_node_visible_on_canvas(app, src_idx)
        // compute screen point p1 via world_to_screen and read src_depth from prereq_chain_depth

        // if app.canvas.show_prerequisites
            // for each target_id in node.prerequisites: resolve t_idx and skip if !is_node_visible_on_canvas(app, t_idx)
            // classify edge highlight tier:
                // direct edge from/to selected node -> col_prereq_hi (thickness 2.2 * zoom)
                // deeper edge on backward chain (src_depth >= 0 and dst_depth >= 0) -> col_prereq_chain (thickness 2.0 * zoom)
                // no selection -> col_prereq (1.6 * zoom); unrelated when selected -> col_prereq_dim (1.3 * zoom)
            // draw directed arrow from p1 to target screen point p2

        // if app.canvas.show_composed_of -> same visibility gate via is_node_visible_on_canvas, highlighting direct selected edges in col_comp_hi
        // if app.canvas.show_related -> same visibility gate via is_node_visible_on_canvas, highlighting direct selected edges in col_rel_hi (no arrow)
    }

    // Pass 2: Concept nodes
    app.canvas.hovered_node_idx = -1;
    // read live filter text from app.sidebar.filter_buf to highlight matching nodes on the canvas
    search_str := to_string(app.sidebar.filter_buf.data);

    for *node, idx: app.graph.nodes {
        // skip idx when !is_node_visible_on_canvas(app, idx)

        // compute screen bounding box [r_min, r_max] from node.pos and node.size; cull if outside canvas rect
        // perform hover and left-click drag-start hit test inside [r_min, r_max] when canvas_hovered

        // compute matches_search across node.title, node.id, and node.tags (case-insensitive)
        // read chain_depth = prereq_chain_depth[idx] (-1 outside chain, 0 selected, >= 1 deeper prerequisite)

        // choose node fill and border palette by JSON card state:
            // is_external stub -> dark muted fill (28, 32, 39, 215), dashed-feel muted amber border (165, 132, 82, 220)
            // !in_scope loaded base card -> warm slate fill (36, 38, 48, 245)
            // normal in_scope card -> standard dark fill (34, 39, 48, 245)
            // border priority:
                // selected node -> bright cyan (86, 207, 225, 255), width 2.6
                // foundational node (node.foundational) -> emerald green (74, 214, 146, 255), width 2.2 (or 2.6 if in active chain)
                // hovered or matches_search -> warm gold (255, 209, 102, 255), width 2.0
                // in active backward chain (chain_depth >= 1) -> teal-cyan (64, 214, 200, 230), width 2.0
                // default -> slate border (58, 65, 78, 255), width 1.4
        // draw rounded node rect and border

        // when zoom >= 0.45:
            // draw centered node.title (muted italic-feel color for external stubs, bright white for loaded cards)
            // when zoom >= 0.7:
                // bottom-right badge: "foundational" in emerald when node.foundational, "stub" in amber when is_external, else "role | depth_tier"
                // top-left hop pill: when chain_depth >= 1, draw "-<chain_depth>" in teal-cyan to show prerequisite depth
        // top-right status dot for loaded cards:
            // cyan filled for .GENERATED, gold filled for .EDITED, hollow slate ring for .SKELETON (and emerald ring highlight when foundational)
    }

    // Handle active node drag & click-to-select into docked Card Reader
    if app.canvas.dragging_node_idx >= 0 && app.canvas.dragging_node_idx < app.graph.nodes.count {
        drag_node := *app.graph.nodes[app.canvas.dragging_node_idx];
        if ImGui.IsMouseDown(.Left) {
            dx := io.MousePos.x - app.canvas.drag_start_mouse.x;
            dy := io.MousePos.y - app.canvas.drag_start_mouse.y;
            if sqrt(dx * dx + dy * dy) > 4.0 {
                app.canvas.drag_moved = true;
            }
            if app.canvas.drag_moved {
                mouse_world := screen_to_world(*app.canvas, canvas_pos, io.MousePos);
                drag_node.pos = .{
                    mouse_world.x - app.canvas.drag_grab_offset.x,
                    mouse_world.y - app.canvas.drag_grab_offset.y,
                };
                drag_node.has_manual_pos = true;
            }
        } else {
            // <~>
            // Clicking any visible node (including external prerequisite stubs) selects it in
            // the Reader; if the clicked node is a direct prerequisite of the active card,
            // extend the backward prerequisite trail instead of resetting it.
            // <~>
            // if !app.canvas.drag_moved
                // check whether drag_node.id appears in currently selected node's prerequisites or composed_of
                // pick origin = .PREREQ_DRILL if direct prerequisite/component, else .DIRECT
                // call select_concept_card(app, app.canvas.dragging_node_idx, origin, false, canvas_size)
            app.canvas.dragging_node_idx = -1;
        }
    }

    if app.graph.nodes.count == 0 {
        hint := "No concept map loaded. Click 'Open Folder' in the toolbar.";
        hint_sz := ImGui.CalcTextSize(hint);
        hint_pos := Vector2.{
            canvas_pos.x + (canvas_size.x - hint_sz.x) * 0.5,
            canvas_pos.y + (canvas_size.y - hint_sz.y) * 0.5,
        };
        draw_list.AddText(draw_list, hint_pos, rgba_u32(160, 170, 185, 220), hint);
    }

    ImGui.End();
}
