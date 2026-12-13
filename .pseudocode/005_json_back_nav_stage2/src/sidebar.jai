#import "Basic";
#import "String";
#import "Math";
#import "ImGui";
#import "Hash_Table";
#import "Sort";

#scope_file

sidebar_ascii_lower :: (c: u8) -> u8 {
    if c >= #char "A" && c <= #char "Z" return c + 32;
    return c;
}

sidebar_compare_nocase :: (a: string, b: string) -> int {
    n := min(a.count, b.count);
    for i: 0..n-1 {
        ca := sidebar_ascii_lower(a[i]);
        cb := sidebar_ascii_lower(b[i]);
        if ca < cb return -1;
        if ca > cb return 1;
    }
    if a.count < b.count return -1;
    if a.count > b.count return 1;
    return 0;
}

sidebar_rgba_u32 :: (r: u8, g: u8, b: u8, a: u8 = 255) -> u32 {
    return (cast(u32) a << 24) | (cast(u32) b << 16) | (cast(u32) g << 8) | cast(u32) r;
}

sidebar_contains_nocase :: (haystack: string, needle: string) -> bool {
    if needle.count == 0 return true;
    if haystack.count < needle.count return false;
    limit := haystack.count - needle.count;
    for i: 0..limit {
        matched := true;
        for j: 0..needle.count-1 {
            if sidebar_ascii_lower(haystack[i + j]) != sidebar_ascii_lower(needle[j]) {
                matched = false;
                break;
            }
        }
        if matched return true;
    }
    return false;
}

node_matches_sidebar_filter :: (node: *Concept_Node, filter_str: string) -> bool {
    if filter_str.count == 0 return true;
    if sidebar_contains_nocase(node.title, filter_str)       return true;
    if sidebar_contains_nocase(node.id, filter_str)          return true;
    if sidebar_contains_nocase(node.domain, filter_str)      return true;
    if sidebar_contains_nocase(node.role, filter_str)        return true;
    if sidebar_contains_nocase(node.description, filter_str) return true;
    if sidebar_contains_nocase(node.rel_path, filter_str)    return true;
    for tag: node.tags {
        if sidebar_contains_nocase(tag, filter_str) return true;
    }
    return false;
}

tree_node_matches_filter :: (graph: *Concept_Graph, tree: *Folder_Tree_Node, filter_str: string) -> bool {
    if filter_str.count == 0 return true;

    if !tree.is_dir {
        if tree.concept_idx < 0 || tree.concept_idx >= graph.nodes.count return false;
        return node_matches_sidebar_filter(*graph.nodes[tree.concept_idx], filter_str);
    }

    for *child: tree.children {
        if tree_node_matches_filter(graph, child, filter_str) return true;
    }
    return false;
}

render_folder_tree_node :: (app: *App_State, tree: *Folder_Tree_Node, filter_str: string, canvas_size: Vector2) {
    if !tree_node_matches_filter(*app.graph, tree, filter_str) return;

    if tree.is_dir {
        flags := ImGui.TreeNodeFlags.SpanAvailWidth | .FramePadding;
        if filter_str.count > 0 {
            ImGui.SetNextItemOpen(true, .Always);
        } else {
            ImGui.SetNextItemOpen(tree.expanded, .Once);
        }

        label := temp_c_string(tprint("%##dir_%", tree.name, tree.rel_path));
        opened := ImGui.TreeNodeEx(label, flags);

        count_txt := tprint("(%)", tree.card_count);
        count_w := ImGui.CalcTextSize(count_txt).x;
        avail_right := ImGui.GetWindowContentRegionMax().x;
        ImGui.SameLine(max(avail_right - count_w, ImGui.GetCursorPosX() + 4.0));
        ImGui.TextColored(.{0.48, 0.54, 0.64, 1.0}, "%", count_txt);

        if filter_str.count == 0 && tree.expanded != opened {
            tree.expanded = opened;
            table_set(*app.sidebar.expanded_dirs, copy_string(tree.rel_path), opened);
        }

        if opened {
            for *child: tree.children {
                render_folder_tree_node(app, child, filter_str, canvas_size);
            }
            ImGui.TreePop();
        }
    } else {
        if tree.concept_idx < 0 || tree.concept_idx >= app.graph.nodes.count return;
        node := *app.graph.nodes[tree.concept_idx];
        is_selected := (app.reader.selected_node_idx == tree.concept_idx);

        badge_txt := "skel";
        badge_col := Vector4.{0.48, 0.54, 0.64, 1.0};
        if node.foundational {
            badge_txt = "[F]";
            badge_col = .{0.29, 0.84, 0.57, 1.0};
        } else if !node.in_scope {
            badge_txt = "[base]";
            badge_col = .{0.92, 0.72, 0.36, 1.0};
        } else if node.status == .GENERATED {
            badge_txt = "gen";
            badge_col = .{0.34, 0.81, 0.88, 1.0};
        } else if node.status == .EDITED {
            badge_txt = "edit";
            badge_col = .{0.98, 0.82, 0.40, 1.0};
        }

        label := temp_c_string(tprint("%##leaf_%", node.title, tree.concept_idx));
        if ImGui.Selectable(label, is_selected) {
            select_concept_card(app, tree.concept_idx, .DIRECT, true, canvas_size);
        }

        badge_w := ImGui.CalcTextSize(badge_txt).x;
        avail_right := ImGui.GetWindowContentRegionMax().x;
        ImGui.SameLine(max(avail_right - badge_w, ImGui.GetCursorPosX() + 4.0));
        ImGui.TextColored(badge_col, "%", badge_txt);
    }
}

render_all_cards_list :: (app: *App_State, filter_str: string, canvas_size: Vector2) {
    matching: [..] int;
    defer array_reset(*matching);

    for node, idx: app.graph.nodes {
        if node.is_external continue;
        if node_matches_sidebar_filter(*app.graph.nodes[idx], filter_str) {
            array_add(*matching, idx);
        }
    }

    if matching.count == 0 {
        ImGui.Spacing();
        ImGui.TextColored(.{0.52, 0.58, 0.68, 1.0}, "No matching cards");
        return;
    }

    // Insertion sort by title (case-insensitive) to avoid capturing app in quick_sort callback.
    for i: 1..matching.count-1 {
        key := matching[i];
        j := i - 1;
        while j >= 0 && sidebar_compare_nocase(app.graph.nodes[matching[j]].title, app.graph.nodes[key].title) > 0 {
            matching[j + 1] = matching[j];
            j -= 1;
        }
        matching[j + 1] = key;
    }

    for node_idx: matching {
        node := *app.graph.nodes[node_idx];
        is_selected := (node_idx == app.reader.selected_node_idx);

        label := temp_c_string(tprint("%##all_%", node.title, node_idx));
        if ImGui.Selectable(label, is_selected) {
            select_concept_card(app, node_idx, .DIRECT, true, canvas_size);
        }

        hint_txt := ".json";
        hint_col := Vector4.{0.48, 0.54, 0.64, 1.0};
        if node.foundational {
            hint_txt = "[F]";
            hint_col = .{0.29, 0.84, 0.57, 1.0};
        } else if !node.in_scope {
            hint_txt = "[base]";
            hint_col = .{0.92, 0.72, 0.36, 1.0};
        } else if node.role.count > 0 {
            hint_txt = node.role;
        }

        hint_w := ImGui.CalcTextSize(hint_txt).x;
        avail_right := ImGui.GetWindowContentRegionMax().x;
        ImGui.SameLine(max(avail_right - hint_w, ImGui.GetCursorPosX() + 4.0));
        ImGui.TextColored(hint_col, "%", hint_txt);
    }
}

#scope_export

render_sidebar :: (app: *App_State, sidebar_pos: Vector2, sidebar_height: float, canvas_size: Vector2) {
    if !app.sidebar.is_open return;

    app.sidebar.width = clamp(app.sidebar.width, 180.0, 480.0);

    ImGui.SetNextWindowPos(sidebar_pos);
    ImGui.SetNextWindowSize(.{app.sidebar.width, sidebar_height});
    win_flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoCollapse | .NoSavedSettings | .NoScrollbar;

    ImGui.PushStyleVar(.WindowPadding, .{10, 8});
    ImGui.PushStyleColor(.WindowBg, .{0.106, 0.118, 0.145, 1.0});
    ImGui.Begin("##Sidebar", null, win_flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

    // Right border divider
    draw_list := ImGui.GetWindowDrawList();
    border_x := sidebar_pos.x + app.sidebar.width - 1.0;
    draw_list.AddLine(draw_list, .{border_x, sidebar_pos.y}, .{border_x, sidebar_pos.y + sidebar_height}, sidebar_rgba_u32(46, 54, 68, 255), 1.0);

    // Top header strip
    folder_name := ifx app.graph.root_dir.count > 0 then path_filename(app.graph.root_dir) else "No Folder";
    ImGui.TextColored(.{0.56, 0.85, 0.96, 1.0}, "%", folder_name);
    ImGui.SameLine(max(app.sidebar.width - 34.0, 40.0));
    if ImGui.SmallButton("<##CollapseSidebar") {
        app.sidebar.is_open = false;
    }

    ImGui.Spacing();

    // Tab strip ("Folders" | "All")
    tab_w := (ImGui.GetContentRegionAvail().x - 6.0) * 0.5;
    if app.sidebar.active_tab == .FOLDERS {
        ImGui.PushStyleColor(.Button, .{0.20, 0.44, 0.58, 1.0});
    } else {
        ImGui.PushStyleColor(.Button, .{0.15, 0.17, 0.21, 1.0});
    }
    if ImGui.Button("Folders##TabFolders", .{tab_w, 0}) {
        app.sidebar.active_tab = .FOLDERS;
    }
    ImGui.PopStyleColor();

    ImGui.SameLine(0, 6);
    if app.sidebar.active_tab == .ALL_CARDS {
        ImGui.PushStyleColor(.Button, .{0.20, 0.44, 0.58, 1.0});
    } else {
        ImGui.PushStyleColor(.Button, .{0.15, 0.17, 0.21, 1.0});
    }
    if ImGui.Button("All##TabAll", .{tab_w, 0}) {
        app.sidebar.active_tab = .ALL_CARDS;
    }
    ImGui.PopStyleColor();

    // Live filter row
    filter_str := to_string(app.sidebar.filter_buf.data);
    avail_w := ImGui.GetContentRegionAvail().x;
    clear_reserve := ifx filter_str.count > 0 then 26.0 else 0.0;
    ImGui.PushItemWidth(max(avail_w - clear_reserve, 40.0));
    ImGui.InputTextWithHint("##SidebarFilter", "Filter cards...", app.sidebar.filter_buf.data, app.sidebar.filter_buf.count);
    ImGui.PopItemWidth();
    if filter_str.count > 0 {
        ImGui.SameLine(0, 4);
        if ImGui.SmallButton("x##ClearFilter") {
            memset(app.sidebar.filter_buf.data, 0, app.sidebar.filter_buf.count);
        }
    }
    filter_str = to_string(app.sidebar.filter_buf.data);

    ImGui.Separator();

    // Scrollable tree/list region
    ImGui.BeginChild("##SidebarScroll", .{0, 0}, false);
    if app.graph.nodes.count == 0 {
        ImGui.Spacing();
        ImGui.TextColored(.{0.56, 0.62, 0.72, 1.0}, "No concept folder loaded");
        ImGui.Spacing();
        if ImGui.Button("Open Folder...##SidebarOpen") {
            set_c_buf(app.folder_buf, app.graph.root_dir);
            app.show_folder_modal = true;
        }
    } else if app.sidebar.active_tab == .FOLDERS {
        if app.sidebar.root_tree.children.count == 0 {
            ImGui.Spacing();
            ImGui.TextColored(.{0.56, 0.62, 0.72, 1.0}, "No concept files found");
        } else {
            for *child: app.sidebar.root_tree.children {
                render_folder_tree_node(app, child, filter_str, canvas_size);
            }
        }
    } else {
        render_all_cards_list(app, filter_str, canvas_size);
    }
    ImGui.EndChild();

    ImGui.End();

    // Right-edge vertical resize splitter
    splitter_x := sidebar_pos.x + app.sidebar.width - 3.0;
    ImGui.SetNextWindowPos(.{splitter_x, sidebar_pos.y});
    ImGui.SetNextWindowSize(.{6.0, sidebar_height});
    split_flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoCollapse | .NoSavedSettings | .NoBackground;
    ImGui.PushStyleVar(.WindowPadding, .{0, 0});
    ImGui.Begin("##SidebarSplitter", null, split_flags);
    ImGui.PopStyleVar();

    ImGui.InvisibleButton("##SidebarSplitBtn", .{6.0, sidebar_height});
    hovered := ImGui.IsItemHovered();
    active := ImGui.IsItemActive();
    if hovered || active {
        ImGui.SetMouseCursor(.ResizeEW);
        sdl := ImGui.GetWindowDrawList();
        line_x := sidebar_pos.x + app.sidebar.width;
        sdl.AddLine(sdl, .{line_x, sidebar_pos.y}, .{line_x, sidebar_pos.y + sidebar_height}, sidebar_rgba_u32(86, 207, 225, 220), 2.0);
    }
    if active && ImGui.IsMouseDragging(.Left, 0.0) {
        io := ImGui.GetIO();
        app.sidebar.width = clamp(app.sidebar.width + io.MouseDelta.x, 180.0, 480.0);
    }
    ImGui.End();
}
