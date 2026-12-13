#import "Basic";
#import "String";
#import "Math";
#import "File";
#import "File_Utilities";
#import "GL";
#import "SDL";
#import "ImGui";

#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";
#load "model.jai";
#load "concept_loader.jai";
#load "sidebar.jai";
#load "graph_canvas.jai";
#load "card_renderer.jai";

set_c_buf :: (buf: [] u8, src: string) {
    memset(buf.data, 0, buf.count);
    n := min(src.count, buf.count - 1);
    if n > 0 memcpy(buf.data, src.data, n);
}

load_app_fonts :: (fonts: *Font_Set) {
    io := ImGui.GetIO();
    atlas := io.Fonts;

    sans_path   :: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf";
    bold_path   :: "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf";
    mono_path   :: "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf";
    italic_path :: "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf";

    if file_exists(sans_path) {
        fonts.regular = atlas.AddFontFromFileTTF(atlas, sans_path, 16.0);
        fonts.h1      = atlas.AddFontFromFileTTF(atlas, sans_path, 24.0);
        fonts.h2      = atlas.AddFontFromFileTTF(atlas, sans_path, 20.0);
        fonts.h3      = atlas.AddFontFromFileTTF(atlas, sans_path, 17.5);
    }
    if file_exists(bold_path) {
        fonts.bold = atlas.AddFontFromFileTTF(atlas, bold_path, 16.0);
        fonts.h1   = atlas.AddFontFromFileTTF(atlas, bold_path, 24.0);
        fonts.h2   = atlas.AddFontFromFileTTF(atlas, bold_path, 20.0);
        fonts.h3   = atlas.AddFontFromFileTTF(atlas, bold_path, 17.5);
    }
    if file_exists(mono_path) {
        fonts.mono = atlas.AddFontFromFileTTF(atlas, mono_path, 15.0);
    }
    if file_exists(italic_path) {
        fonts.italic = atlas.AddFontFromFileTTF(atlas, italic_path, 16.0);
    }
    if fonts.regular {
        io.FontDefault = fonts.regular;
    }
}

apply_app_theme :: () {
    ImGui.StyleColorsDark();
    style := ImGui.GetStyle();
    style.WindowRounding = 0.0;
    style.ChildRounding  = 6.0;
    style.FrameRounding  = 5.0;
    style.GrabRounding   = 4.0;
    style.WindowBorderSize = 0.0;
    style.FramePadding = .{8, 4};
    style.ItemSpacing  = .{8, 5};

    style.Colors[ImGui.Col.WindowBg]        = .{0.106, 0.118, 0.145, 1.0};
    style.Colors[ImGui.Col.ChildBg]         = .{0.094, 0.106, 0.129, 1.0};
    style.Colors[ImGui.Col.FrameBg]         = .{0.145, 0.165, 0.204, 1.0};
    style.Colors[ImGui.Col.FrameBgHovered]  = .{0.188, 0.216, 0.267, 1.0};
    style.Colors[ImGui.Col.FrameBgActive]   = .{0.212, 0.255, 0.318, 1.0};
    style.Colors[ImGui.Col.Button]          = .{0.165, 0.192, 0.239, 1.0};
    style.Colors[ImGui.Col.ButtonHovered]   = .{0.220, 0.310, 0.410, 1.0};
    style.Colors[ImGui.Col.ButtonActive]    = .{0.240, 0.450, 0.590, 1.0};
    style.Colors[ImGui.Col.Header]          = .{0.165, 0.310, 0.420, 0.85};
    style.Colors[ImGui.Col.HeaderHovered]   = .{0.200, 0.380, 0.510, 0.95};
    style.Colors[ImGui.Col.HeaderActive]    = .{0.240, 0.450, 0.590, 1.0};
    style.Colors[ImGui.Col.Separator]       = .{0.200, 0.235, 0.290, 1.0};
    style.Colors[ImGui.Col.CheckMark]       = .{0.340, 0.810, 0.880, 1.0};
}

select_concept_card :: (app: *App_State, node_idx: int, origin: Nav_Origin, center_camera: bool, canvas_size: Vector2) {
    if node_idx < 0 || node_idx >= app.graph.nodes.count return;

    prev_idx := app.reader.selected_node_idx;
    app.reader.selected_node_idx = node_idx;
    app.reader.is_open = true;
    app.reader.scroll_to_top = true;

    trail_pos := -1;
    for existing_idx, k: app.reader.prereq_trail {
        if existing_idx == node_idx {
            trail_pos = k;
            break;
        }
    }

    if origin == .DIRECT {
        if trail_pos >= 0 {
            app.reader.prereq_trail.count = trail_pos + 1;
        } else {
            array_reset_keeping_memory(*app.reader.prereq_trail);
            array_add(*app.reader.prereq_trail, node_idx);
        }
    } else if origin == .PREREQ_DRILL {
        if app.reader.prereq_trail.count == 0 && prev_idx >= 0 && prev_idx < app.graph.nodes.count && prev_idx != node_idx {
            array_add(*app.reader.prereq_trail, prev_idx);
        }
        // Re-scan after seeding prev_idx so prerequisite cycles truncate instead of looping.
        cycle_pos := -1;
        for existing_idx, k: app.reader.prereq_trail {
            if existing_idx == node_idx {
                cycle_pos = k;
                break;
            }
        }
        if cycle_pos >= 0 {
            app.reader.prereq_trail.count = cycle_pos + 1;
        } else {
            array_add(*app.reader.prereq_trail, node_idx);
        }
    } else if origin == .BREADCRUMB {
        if trail_pos >= 0 {
            app.reader.prereq_trail.count = trail_pos + 1;
        } else {
            array_reset_keeping_memory(*app.reader.prereq_trail);
            array_add(*app.reader.prereq_trail, node_idx);
        }
    } else {
        if trail_pos >= 0 {
            app.reader.prereq_trail.count = trail_pos + 1;
        } else {
            array_reset_keeping_memory(*app.reader.prereq_trail);
            array_add(*app.reader.prereq_trail, node_idx);
        }
    }

    if origin != .HISTORY {
        same_as_current := app.reader.history_pos >= 0 &&
            app.reader.history_pos < app.reader.history.count &&
            app.reader.history[app.reader.history_pos] == node_idx;
        if !same_as_current {
            if app.reader.history_pos + 1 < app.reader.history.count {
                app.reader.history.count = app.reader.history_pos + 1;
            }
            array_add(*app.reader.history, node_idx);
            app.reader.history_pos = app.reader.history.count - 1;
        }
    }

    if center_camera {
        center_canvas_on_node(app, *app.graph.nodes[node_idx], canvas_size);
    }
}

navigate_reader_history :: (app: *App_State, delta: int, canvas_size: Vector2) {
    next_pos := app.reader.history_pos + delta;
    if next_pos >= 0 && next_pos < app.reader.history.count {
        app.reader.history_pos = next_pos;
        select_concept_card(app, app.reader.history[next_pos], .HISTORY, true, canvas_size);
    }
}

step_up_prereq_trail :: (app: *App_State, canvas_size: Vector2) {
    if app.reader.prereq_trail.count <= 1 return;
    target_idx := app.reader.prereq_trail[app.reader.prereq_trail.count - 2];
    select_concept_card(app, target_idx, .BREADCRUMB, true, canvas_size);
}

render_toolbar :: (app: *App_State, watcher: *Concept_Watcher, viewport_w: float, canvas_size: Vector2) {
    ImGui.SetNextWindowPos(.{0, 0});
    ImGui.SetNextWindowSize(.{viewport_w, 40});
    flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoCollapse | .NoSavedSettings;

    ImGui.PushStyleVar(.WindowPadding, .{10, 7});
    ImGui.PushStyleColor(.WindowBg, .{0.118, 0.133, 0.161, 1.0});
    ImGui.Begin("##Toolbar", null, flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

    if app.sidebar.is_open {
        ImGui.PushStyleColor(.Button, .{0.20, 0.44, 0.58, 1.0});
    } else {
        ImGui.PushStyleColor(.Button, .{0.165, 0.192, 0.239, 1.0});
    }
    if ImGui.Button("Sidebar##ToggleSidebar") {
        app.sidebar.is_open = !app.sidebar.is_open;
    }
    ImGui.PopStyleColor();
    ImGui.SameLine();

    if ImGui.Button("Open Folder...") {
        set_c_buf(app.folder_buf, app.graph.root_dir);
        app.show_folder_modal = true;
    }

    ImGui.SameLine();
    local_count := 0;
    for node: app.graph.nodes if !node.is_external local_count += 1;
    folder_label := ifx app.graph.root_dir.count > 0 then path_filename(app.graph.root_dir) else "(none)";
    ImGui.TextColored(.{0.62, 0.85, 0.96, 1.0}, "% (% concepts)", folder_label, local_count);

    ImGui.SameLine(0, 16);
    if ImGui.Button("Reset Layout") {
        for *node: app.graph.nodes node.has_manual_pos = false;
        compute_initial_layout(*app.graph);
        app.canvas.pan_offset = .{ (canvas_size.x * 0.5) / app.canvas.zoom, (canvas_size.y * 0.5) / app.canvas.zoom };
    }

    ImGui.SameLine(0, 16);
    ImGui.Checkbox("Prerequisites", *app.canvas.show_prerequisites);
    ImGui.SameLine();
    ImGui.Checkbox("Composed Of", *app.canvas.show_composed_of);
    ImGui.SameLine();
    ImGui.Checkbox("Related", *app.canvas.show_related);
    ImGui.SameLine();
    ImGui.Checkbox("External Refs", *app.canvas.show_external_refs);

    if app.graph.last_reload_err.count > 0 {
        ImGui.SameLine(0, 12);
        ImGui.TextColored(.{0.96, 0.36, 0.36, 1.0}, "[Load Error]");
        if ImGui.IsItemHovered() {
            ImGui.SetTooltip("%", app.graph.last_reload_err);
        }
    }

    reader_btn_w := ImGui.CalcTextSize("Reader").x + 18.0;
    ImGui.SameLine(max(viewport_w - reader_btn_w - 10.0, ImGui.GetCursorPosX() + 8.0));
    if app.reader.is_open {
        ImGui.PushStyleColor(.Button, .{0.20, 0.44, 0.58, 1.0});
    } else {
        ImGui.PushStyleColor(.Button, .{0.165, 0.192, 0.239, 1.0});
    }
    if ImGui.Button("Reader##ToggleReader") {
        app.reader.is_open = !app.reader.is_open;
    }
    ImGui.PopStyleColor();

    ImGui.End();

    if app.show_folder_modal {
        ImGui.SetNextWindowPos(.{viewport_w * 0.5, 220}, .Always, .{0.5, 0.5});
        ImGui.SetNextWindowSize(.{540, 125}, .Always);
        if ImGui.Begin("Open Concept Map Folder", *app.show_folder_modal, .NoResize | .NoCollapse) {
            ImGui.Text("Folder path (containing .json concept files):");
            ImGui.PushItemWidth(510);
            enter := ImGui.InputText("##FolderPath", app.folder_buf.data, app.folder_buf.count, .EnterReturnsTrue);
            ImGui.PopItemWidth();

            if ImGui.Button("Load", .{100, 0}) || enter {
                path := to_string(app.folder_buf.data);
                if load_concept_folder(app, watcher, path) {
                    app.show_folder_modal = false;
                }
            }
            ImGui.SameLine();
            if ImGui.Button("Cancel", .{100, 0}) {
                app.show_folder_modal = false;
            }
        }
        ImGui.End();
    }
}

main :: () {
    app: App_State;
    app.canvas.zoom = 1.0;
    app.canvas.dragging_node_idx = -1;
    app.canvas.hovered_node_idx = -1;
    app.canvas.show_prerequisites = true;
    app.canvas.show_composed_of = true;
    app.canvas.show_related = true;
    app.canvas.show_external_refs = false;
    app.canvas.chain_cache_node = -1;
    app.canvas.chain_cache_rev = 0;

    app.sidebar.is_open = true;
    app.sidebar.width = 260.0;
    app.sidebar.active_tab = .FOLDERS;
    app.reader.is_open = false;
    app.reader.width = 460.0;
    app.reader.selected_node_idx = -1;
    app.reader.history_pos = -1;

    watcher: Concept_Watcher;

    SDL_Init(SDL_INIT_VIDEO);
    window := SDL_CreateWindow(
        "Concept Map Visualizer",
        SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
        1440, 900,
        SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE,
    );
    if window == null {
        log_error("Could not create window: %", to_string(SDL_GetError()));
        exit(1);
    }

    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, xx SDL_GL_CONTEXT_PROFILE_CORE);
    gl_context := SDL_GL_CreateContext(window);
    if !gl_context {
        log_error("Could not create OpenGL context: %", to_string(SDL_GetError()));
        exit(1);
    }
    gl_load(*gl, SDL_GL_GetProcAddress);

    imgui_context := ImGui.CreateContext();
    ImGui_ImplSdl_Init(window);
    apply_app_theme();
    load_app_fonts(*app.fonts);
    io := ImGui.GetIO();

    args := get_command_line_arguments();
    initial_folder := ifx args.count >= 2 then args[1] else "data-indexing-concept-map";
    set_c_buf(app.folder_buf, initial_folder);
    load_concept_folder(*app, *watcher, initial_folder);

    last_canvas_size := Vector2.{1440.0 - app.sidebar.width, 900.0 - 40.0};
    app.canvas.pan_offset = .{ last_canvas_size.x * 0.5, last_canvas_size.y * 0.5 };

    while !app.should_quit {
        event: SDL_Event;
        while SDL_PollEvent(*event) {
            ImGui_ImplSdl_ProcessEvent(*event);
            if event.type == SDL_QUIT app.should_quit = true;
            if event.type == SDL_WINDOWEVENT && event.window.event == SDL_WINDOWEVENT_CLOSE && event.window.windowID == SDL_GetWindowID(window) {
                app.should_quit = true;
            }
            if event.type == SDL_KEYDOWN && !io.WantTextInput {
                mod := event.key.keysym.mod;
                sym := event.key.keysym.sym;
                ctrl := (mod & KMOD_CTRL) != 0;
                alt  := (mod & KMOD_ALT) != 0;
                if ctrl && sym == SDLK_b {
                    app.sidebar.is_open = !app.sidebar.is_open;
                } else if ctrl && sym == SDLK_o {
                    set_c_buf(app.folder_buf, app.graph.root_dir);
                    app.show_folder_modal = true;
                } else if alt && sym == SDLK_LEFT {
                    navigate_reader_history(*app, -1, last_canvas_size);
                } else if alt && sym == SDLK_RIGHT {
                    navigate_reader_history(*app, 1, last_canvas_size);
                } else if sym == SDLK_BACKSPACE {
                    navigate_reader_history(*app, -1, last_canvas_size);
                } else if sym == SDLK_ESCAPE && app.show_folder_modal {
                    app.show_folder_modal = false;
                }
            }
        }

        now_ms := to_milliseconds(current_time_monotonic());
        poll_and_reload_changes(*app, *watcher, now_ms);

        ImGui_ImplSdl_NewFrame(window);
        ImGui.NewFrame();

        vw := io.DisplaySize.x;
        vh := io.DisplaySize.y;

        toolbar_h :: 40.0;
        body_h := max(vh - toolbar_h, 1.0);
        left_w := ifx app.sidebar.is_open then clamp(app.sidebar.width, 180.0, max(vw * 0.45, 180.0)) else 0.0;
        right_w := ifx app.reader.is_open then clamp(app.reader.width, 300.0, max(vw * 0.55, 300.0)) else 0.0;
        canvas_pos := Vector2.{left_w, toolbar_h};
        canvas_size := Vector2.{max(vw - left_w - right_w, 120.0), body_h};
        last_canvas_size = canvas_size;

        render_toolbar(*app, *watcher, vw, canvas_size);
        render_sidebar(*app, .{0, toolbar_h}, body_h, canvas_size);
        render_graph_canvas(*app, canvas_pos, canvas_size);
        render_card_reader_pane(*app, .{vw - right_w, toolbar_h}, .{right_w, body_h}, canvas_size);

        ImGui.Render();
        glViewport(0, 0, xx vw, xx vh);
        glClearColor(0.094, 0.106, 0.125, 1.0);
        glClear(GL_COLOR_BUFFER_BIT);
        ImGui_ImplSdl_RenderDrawLists(ImGui.GetDrawData());
        SDL_GL_SwapWindow(window);

        reset_temporary_storage();
    }

    if watcher.is_watching deinit(watcher.watcher);
    ImGui_ImplSdl_Shutdown();
    ImGui.DestroyContext(imgui_context);
    SDL_GL_DeleteContext(gl_context);
    SDL_DestroyWindow(window);
    SDL_Quit();
}
