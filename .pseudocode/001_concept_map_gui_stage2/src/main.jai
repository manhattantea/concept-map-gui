#import "Basic";
#import "String";
#import "Math";
#import "GL";
#import "SDL";
#import "ImGui";

#load "/home/linux/projects/jai/jai/modules/ImGui/examples/imgui_sdl_gl.jai";
#load "model.jai";
#load "yaml_loader.jai";
#load "graph_canvas.jai";
#load "card_renderer.jai";

set_c_buf :: (buf: [] u8, src: string) {
    memset(buf.data, 0, buf.count);
    n := min(src.count, buf.count - 1);
    if n > 0 memcpy(buf.data, src.data, n);
}

render_toolbar :: (app: *App_State, watcher: *Concept_Watcher, viewport_w: float) {
    ImGui.SetNextWindowPos(.{0, 0});
    ImGui.SetNextWindowSize(.{viewport_w, 40});
    flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoCollapse | .NoSavedSettings;

    ImGui.PushStyleVar(.WindowPadding, .{10, 7});
    ImGui.PushStyleColor(.WindowBg, .{0.118, 0.133, 0.161, 1.0});
    ImGui.Begin("##Toolbar", null, flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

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
    if ImGui.Button("Fold All") {
        set_all_cards_folded(app, true);
    }
    ImGui.SameLine();
    if ImGui.Button("Unfold All") {
        set_all_cards_folded(app, false);
    }
    ImGui.SameLine();
    if ImGui.Button("Reset Layout") {
        for *node: app.graph.nodes node.has_manual_pos = false;
        compute_initial_layout(*app.graph);
        app.canvas.pan_offset = .{ viewport_w * 0.5 / app.canvas.zoom, 420.0 / app.canvas.zoom };
    }

    ImGui.SameLine(0, 16);
    ImGui.Checkbox("Prerequisites", *app.canvas.show_prerequisites);
    ImGui.SameLine();
    ImGui.Checkbox("Composed Of", *app.canvas.show_composed_of);
    ImGui.SameLine();
    ImGui.Checkbox("Related", *app.canvas.show_related);
    ImGui.SameLine();
    ImGui.Checkbox("External Refs", *app.canvas.show_external_refs);

    ImGui.SameLine(0, 16);
    ImGui.PushItemWidth(190);
    if ImGui.InputText("##Search", app.search_buf.data, app.search_buf.count, .EnterReturnsTrue) {
        q := to_string(app.search_buf.data);
        if q.count > 0 {
            for *node: app.graph.nodes {
                if contains_nocase(node.title, q) || contains_nocase(node.id, q) {
                    app.canvas.pan_offset = .{
                        (viewport_w * 0.5) / app.canvas.zoom - node.pos.x,
                        420.0 / app.canvas.zoom - node.pos.y,
                    };
                    if !node.is_external {
                        node.card.is_open = true;
                        node.card.bring_to_front = true;
                    }
                    break;
                }
            }
        }
    }
    ImGui.PopItemWidth();

    if app.graph.last_reload_err.count > 0 {
        ImGui.SameLine(0, 12);
        ImGui.TextColored(.{0.96, 0.36, 0.36, 1.0}, "[YAML Error]");
        if ImGui.IsItemHovered() {
            ImGui.SetTooltip("%", app.graph.last_reload_err);
        }
    }

    ImGui.End();

    if app.show_folder_modal {
        ImGui.SetNextWindowPos(.{viewport_w * 0.5, 220}, .Always, .{0.5, 0.5});
        ImGui.SetNextWindowSize(.{540, 120}, .Always);
        if ImGui.Begin("Open Concept Map Folder", *app.show_folder_modal, .NoResize | .NoCollapse) {
            ImGui.Text("Folder path (containing concepts/*.yaml):");
            ImGui.PushItemWidth(510);
            enter := ImGui.InputText("##FolderPath", app.folder_buf.data, app.folder_buf.count, .EnterReturnsTrue);
            ImGui.PopItemWidth();

            if ImGui.Button("Load", .{100, 0}) || enter {
                path := to_string(app.folder_buf.data);
                if load_concept_folder(*app.graph, watcher, path) {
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
    ImGui.StyleColorsDark();
    io := ImGui.GetIO();

    args := get_command_line_arguments();
    initial_folder := ifx args.count >= 2 then args[1] else "data-indexing-concept-map";
    set_c_buf(app.folder_buf, initial_folder);
    load_concept_folder(*app.graph, *watcher, initial_folder);

    // Center initial camera on the graph origin
    app.canvas.pan_offset = .{ 720.0, 450.0 };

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
                ctrl := (mod & KMOD_CTRL) != 0;
                shift := (mod & KMOD_SHIFT) != 0;
                if ctrl && shift && event.key.keysym.sym == SDLK_f {
                    set_all_cards_folded(*app, !app.canvas.all_nodes_folded);
                } else if ctrl && event.key.keysym.sym == SDLK_o {
                    set_c_buf(app.folder_buf, app.graph.root_dir);
                    app.show_folder_modal = true;
                }
            }
        }

        now_ms := to_milliseconds(current_time_monotonic());
        poll_and_reload_changes(*app.graph, *watcher, now_ms);

        ImGui_ImplSdl_NewFrame(window);
        ImGui.NewFrame();

        vw := io.DisplaySize.x;
        vh := io.DisplaySize.y;

        render_toolbar(*app, *watcher, vw);
        render_graph_canvas(*app, .{0, 40}, .{vw, max(vh - 40.0, 1.0)});
        render_open_cards(*app);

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
