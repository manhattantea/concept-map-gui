#import "Basic";
#import "Math";
#import "ImGui";
#import "Hash_Table";
#import "String";

#scope_file

rgba_u32 :: (r: u8, g: u8, b: u8, a: u8 = 255) -> u32 {
    return (cast(u32) a << 24) | (cast(u32) b << 16) | (cast(u32) g << 8) | cast(u32) r;
}

canvas_ascii_lower :: (c: u8) -> u8 {
    if c >= #char "A" && c <= #char "Z" return c + 32;
    return c;
}

canvas_contains_nocase :: (haystack: string, needle: string) -> bool {
    if needle.count == 0 return true;
    if haystack.count < needle.count return false;
    limit := haystack.count - needle.count;
    for i: 0..limit {
        matched := true;
        for j: 0..needle.count-1 {
            if canvas_ascii_lower(haystack[i + j]) != canvas_ascii_lower(needle[j]) {
                matched = false;
                break;
            }
        }
        if matched return true;
    }
    return false;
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

refresh_prereq_chain_cache :: (app: *App_State) {
    sel_idx := app.reader.selected_node_idx;
    if app.canvas.chain_cache_node == sel_idx &&
       app.canvas.chain_cache_rev == app.graph.revision &&
       app.canvas.prereq_chain_depth.count == app.graph.nodes.count {
        return;
    }

    array_resize(*app.canvas.prereq_chain_depth, app.graph.nodes.count);
    for i: 0..app.canvas.prereq_chain_depth.count-1 {
        app.canvas.prereq_chain_depth[i] = -1;
    }
    app.canvas.chain_cache_node = sel_idx;
    app.canvas.chain_cache_rev = app.graph.revision;

    if sel_idx < 0 || sel_idx >= app.graph.nodes.count return;

    // Cycle-safe BFS over backward prerequisites starting from the selected card.
    queue: [..] int;
    defer array_reset(*queue);

    app.canvas.prereq_chain_depth[sel_idx] = 0;
    array_add(*queue, sel_idx);

    head := 0;
    while head < queue.count {
        curr_idx := queue[head];
        head += 1;
        curr_depth := app.canvas.prereq_chain_depth[curr_idx];

        for prereq_id: app.graph.nodes[curr_idx].prerequisites {
            p_idx, found := table_find(*app.graph.index_by_id, prereq_id);
            if found && p_idx >= 0 && p_idx < app.graph.nodes.count && app.canvas.prereq_chain_depth[p_idx] == -1 {
                app.canvas.prereq_chain_depth[p_idx] = curr_depth + 1;
                array_add(*queue, p_idx);
            }
        }
    }
}

is_node_visible_on_canvas :: (app: *App_State, node_idx: int) -> bool {
    if node_idx < 0 || node_idx >= app.graph.nodes.count return false;
    if !app.graph.nodes[node_idx].is_external return true;
    if app.canvas.show_external_refs return true;
    return node_idx < app.canvas.prereq_chain_depth.count && app.canvas.prereq_chain_depth[node_idx] >= 0;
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
    refresh_prereq_chain_cache(app);

    sel_idx := app.reader.selected_node_idx;
    has_selection := sel_idx >= 0 && sel_idx < app.graph.nodes.count;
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
        if !is_node_visible_on_canvas(app, src_idx) continue;
        p1 := world_to_screen(*app.canvas, canvas_pos, node.pos);
        src_depth := ifx src_idx < app.canvas.prereq_chain_depth.count then app.canvas.prereq_chain_depth[src_idx] else -1;

        if app.canvas.show_prerequisites {
            for target_id: node.prerequisites {
                t_idx, found := table_find(*app.graph.index_by_id, target_id);
                if !found || !is_node_visible_on_canvas(app, t_idx) continue;
                p2 := world_to_screen(*app.canvas, canvas_pos, app.graph.nodes[t_idx].pos);
                dst_depth := ifx t_idx < app.canvas.prereq_chain_depth.count then app.canvas.prereq_chain_depth[t_idx] else -1;

                col := col_prereq;
                thick := 1.6 * app.canvas.zoom;
                if has_selection {
                    if src_idx == sel_idx || t_idx == sel_idx {
                        col = col_prereq_hi;
                        thick = 2.2 * app.canvas.zoom;
                    } else if src_depth >= 0 && dst_depth >= 0 {
                        col = col_prereq_chain;
                        thick = 2.0 * app.canvas.zoom;
                    } else {
                        col = col_prereq_dim;
                        thick = 1.3 * app.canvas.zoom;
                    }
                }
                draw_directed_edge(draw_list, p1, p2, col, thick, true);
            }
        }

        if app.canvas.show_composed_of {
            for target_id: node.composed_of {
                t_idx, found := table_find(*app.graph.index_by_id, target_id);
                if !found || !is_node_visible_on_canvas(app, t_idx) continue;
                p2 := world_to_screen(*app.canvas, canvas_pos, app.graph.nodes[t_idx].pos);

                col := col_comp;
                thick := 1.6 * app.canvas.zoom;
                if has_selection {
                    if src_idx == sel_idx || t_idx == sel_idx {
                        col = col_comp_hi;
                        thick = 2.2 * app.canvas.zoom;
                    } else {
                        col = col_comp_dim;
                        thick = 1.3 * app.canvas.zoom;
                    }
                }
                draw_directed_edge(draw_list, p1, p2, col, thick, true);
            }
        }

        if app.canvas.show_related {
            for target_id: node.related {
                t_idx, found := table_find(*app.graph.index_by_id, target_id);
                if !found || !is_node_visible_on_canvas(app, t_idx) continue;
                p2 := world_to_screen(*app.canvas, canvas_pos, app.graph.nodes[t_idx].pos);

                col := col_rel;
                thick := 1.4 * app.canvas.zoom;
                if has_selection {
                    if src_idx == sel_idx || t_idx == sel_idx {
                        col = col_rel_hi;
                        thick = 2.0 * app.canvas.zoom;
                    } else {
                        col = col_rel_dim;
                        thick = 1.1 * app.canvas.zoom;
                    }
                }
                draw_directed_edge(draw_list, p1, p2, col, thick, false);
            }
        }
    }

    // Pass 2: Concept nodes
    app.canvas.hovered_node_idx = -1;
    search_str := to_string(app.sidebar.filter_buf.data);

    for *node, idx: app.graph.nodes {
        if !is_node_visible_on_canvas(app, idx) continue;

        sc := world_to_screen(*app.canvas, canvas_pos, node.pos);
        hw := node.size.x * 0.5 * app.canvas.zoom;
        hh := node.size.y * 0.5 * app.canvas.zoom;
        r_min := Vector2.{ sc.x - hw, sc.y - hh };
        r_max := Vector2.{ sc.x + hw, sc.y + hh };

        if r_max.x < canvas_pos.x || r_min.x > canvas_pos.x + canvas_size.x ||
           r_max.y < canvas_pos.y || r_min.y > canvas_pos.y + canvas_size.y {
            continue;
        }

        if canvas_hovered &&
           io.MousePos.x >= r_min.x && io.MousePos.x <= r_max.x &&
           io.MousePos.y >= r_min.y && io.MousePos.y <= r_max.y {
            app.canvas.hovered_node_idx = idx;
            if ImGui.IsMouseClicked(.Left) {
                app.canvas.dragging_node_idx = idx;
                app.canvas.drag_start_mouse = io.MousePos;
                app.canvas.drag_moved = false;
                mouse_world := screen_to_world(*app.canvas, canvas_pos, io.MousePos);
                app.canvas.drag_grab_offset = .{ mouse_world.x - node.pos.x, mouse_world.y - node.pos.y };
            }
        }

        matches_search := false;
        if search_str.count > 0 {
            if canvas_contains_nocase(node.title, search_str) || canvas_contains_nocase(node.id, search_str) {
                matches_search = true;
            } else {
                for tag: node.tags {
                    if canvas_contains_nocase(tag, search_str) {
                        matches_search = true;
                        break;
                    }
                }
            }
        }

        chain_depth := ifx idx < app.canvas.prereq_chain_depth.count then app.canvas.prereq_chain_depth[idx] else -1;
        is_sel := (idx == sel_idx);
        is_hov := (idx == app.canvas.hovered_node_idx);

        fill_col := rgba_u32(34, 39, 48, 245);
        if node.is_external {
            fill_col = rgba_u32(28, 32, 39, 215);
        } else if !node.in_scope {
            fill_col = rgba_u32(36, 38, 48, 245);
        }

        border_col := rgba_u32(58, 65, 78, 255);
        border_w := 1.4;
        if is_sel {
            border_col = rgba_u32(86, 207, 225, 255);
            border_w = 2.6;
        } else if node.foundational {
            border_col = rgba_u32(74, 214, 146, 255);
            border_w = ifx chain_depth >= 1 then 2.6 else 2.2;
        } else if is_hov || matches_search {
            border_col = rgba_u32(255, 209, 102, 255);
            border_w = 2.0;
        } else if chain_depth >= 1 {
            border_col = rgba_u32(64, 214, 200, 230);
            border_w = 2.0;
        } else if node.is_external {
            border_col = rgba_u32(165, 132, 82, 220);
            border_w = 1.6;
        }

        rounding := 7.0 * app.canvas.zoom;
        draw_list.AddRectFilled(draw_list, r_min, r_max, fill_col, rounding);
        draw_list.AddRect(draw_list, r_min, r_max, border_col, rounding, thickness = border_w);

        if app.canvas.zoom >= 0.45 {
            title_sz := ImGui.CalcTextSize(node.title);
            title_pos := Vector2.{
                sc.x - title_sz.x * 0.5,
                sc.y - title_sz.y * 0.5 - (ifx app.canvas.zoom >= 0.7 then 4.0 else 0.0),
            };
            title_col := ifx node.is_external then rgba_u32(180, 172, 152, 235) else rgba_u32(236, 241, 248, 255);
            draw_list.AddText(draw_list, title_pos, title_col, node.title);

            if app.canvas.zoom >= 0.7 {
                badge_txt := "";
                badge_col := rgba_u32(132, 146, 168, 210);
                if node.foundational {
                    badge_txt = "foundational";
                    badge_col = rgba_u32(74, 214, 146, 235);
                } else if node.is_external {
                    badge_txt = "stub";
                    badge_col = rgba_u32(215, 168, 92, 235);
                } else if node.role.count > 0 && node.depth_tier.count > 0 {
                    badge_txt = tprint("% | %", node.role, node.depth_tier);
                } else if node.role.count > 0 {
                    badge_txt = node.role;
                } else if node.depth_tier.count > 0 {
                    badge_txt = node.depth_tier;
                }

                if badge_txt.count > 0 {
                    badge_sz := ImGui.CalcTextSize(badge_txt);
                    badge_pos := Vector2.{ r_max.x - badge_sz.x - 6.0, r_max.y - badge_sz.y - 3.0 };
                    draw_list.AddText(draw_list, badge_pos, badge_col, badge_txt);
                }

                if chain_depth >= 1 {
                    hop_txt := tprint("-%", chain_depth);
                    hop_sz := ImGui.CalcTextSize(hop_txt);
                    hop_min := Vector2.{ r_min.x + 4.0, r_min.y + 3.0 };
                    hop_max := Vector2.{ hop_min.x + hop_sz.x + 8.0, hop_min.y + hop_sz.y + 2.0 };
                    draw_list.AddRectFilled(draw_list, hop_min, hop_max, rgba_u32(18, 44, 48, 230), 4.0);
                    draw_list.AddText(draw_list, .{ hop_min.x + 4.0, hop_min.y + 1.0 }, rgba_u32(64, 214, 200, 255), hop_txt);
                }
            }
        }

        if !node.is_external {
            dot_r := max(3.5 * app.canvas.zoom, 2.5);
            dot_pos := Vector2.{ r_max.x - 9.0 * app.canvas.zoom, r_min.y + 9.0 * app.canvas.zoom };
            if node.status == .GENERATED {
                draw_list.AddCircleFilled(draw_list, dot_pos, dot_r, rgba_u32(86, 207, 225, 255));
            } else if node.status == .EDITED {
                draw_list.AddCircleFilled(draw_list, dot_pos, dot_r, rgba_u32(255, 209, 102, 255));
            } else {
                draw_list.AddCircle(draw_list, dot_pos, dot_r, rgba_u32(126, 140, 162, 220), thickness = 1.5);
            }
            if node.foundational {
                draw_list.AddCircle(draw_list, dot_pos, dot_r + 2.0, rgba_u32(74, 214, 146, 255), thickness = 1.4);
            }
        }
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
            if !app.canvas.drag_moved {
                origin := Nav_Origin.DIRECT;
                if has_selection && sel_idx != app.canvas.dragging_node_idx {
                    sel_node := *app.graph.nodes[sel_idx];
                    for pid: sel_node.prerequisites {
                        if pid == drag_node.id {
                            origin = .PREREQ_DRILL;
                            break;
                        }
                    }
                    if origin == .DIRECT {
                        for cid: sel_node.composed_of {
                            if cid == drag_node.id {
                                origin = .PREREQ_DRILL;
                                break;
                            }
                        }
                    }
                }
                select_concept_card(app, app.canvas.dragging_node_idx, origin, false, canvas_size);
            }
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
