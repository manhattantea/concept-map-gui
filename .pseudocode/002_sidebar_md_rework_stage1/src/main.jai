// <~>
// Application entry point orchestrating the 3-pane layout: top toolbar, docked
// left folder-navigation sidebar, center graph canvas, and docked right Card Reader.
// Also initializes typography fonts, theme styling, and shared card-selection helpers.
// <~>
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

// <~>
// Loads system DejaVu TTF font variants (regular, bold, italic/oblique, mono,
// and H1/H2/H3 sizes) into the ImGui font atlas so Markdown cards render crisply.
// Falls back gracefully to ImGui's built-in font if any TTF file is unavailable.
// <~>
load_app_fonts :: (fonts: *Font_Set) {
    // get io := ImGui.GetIO() and atlas := io.Fonts
    // check /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf; if present load regular (16px), h1 (24px), h2 (20px), h3 (17.5px)
    // check /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf; if present load bold (16px) and use bold for h1/h2/h3
    // check /usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf; if present load mono (15px)
    // check /usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf (or italic sans if present); load italic (16px)
    // if regular is loaded, set io.FontDefault = fonts.regular
    // any missing variant stays null so callers safely skip PushFont and fall back to default
}

apply_app_theme :: () {
    // start from ImGui.StyleColorsDark()
    // set subtle rounding (WindowRounding = 0, ChildRounding = 6, FrameRounding = 5, GrabRounding = 4)
    // tune WindowBorderSize = 0, FramePadding = (8, 4), ItemSpacing = (8, 5) for modern IDE/reader spacing
    // align panel, accent, hover, and active colors with the dark slate + cyan palette
}

// <~>
// Centralizes card selection across the left sidebar, center graph canvas, and
// right Card Reader wikilinks/chips so history, reader pane, and camera stay in sync.
// <~>
select_concept_card :: (app: *App_State, node_idx: int, push_history: bool, center_camera: bool, canvas_size: Vector2) {
    // guard bounds on node_idx and ignore external placeholder nodes
    // update app.reader.selected_node_idx = node_idx, app.reader.is_open = true, app.reader.scroll_to_top = true
    // if push_history is true and node_idx differs from current history entry
        // truncate forward history entries after app.reader.history_pos
        // append node_idx to app.reader.history and set app.reader.history_pos = history.count - 1
    // if center_camera is true
        // call center_canvas_on_node(app, *app.graph.nodes[node_idx], canvas_size)
}

navigate_reader_history :: (app: *App_State, delta: int, canvas_size: Vector2) {
    // compute next_pos = app.reader.history_pos + delta
    // if next_pos is within 0..app.reader.history.count-1
        // set app.reader.history_pos = next_pos
        // call select_concept_card(app, app.reader.history[next_pos], push_history=false, center_camera=true, canvas_size)
}

// <~>
// Renders the 40px top toolbar with sidebar toggle, folder picker, layout reset,
// edge visibility filters, reload error badge, and right-aligned Card Reader toggle.
// <~>
render_toolbar :: (app: *App_State, watcher: *Concept_Watcher, viewport_w: float, canvas_size: Vector2) {
    ImGui.SetNextWindowPos(.{0, 0});
    ImGui.SetNextWindowSize(.{viewport_w, 40});
    flags := ImGui.WindowFlags.NoTitleBar | .NoResize | .NoMove | .NoScrollbar | .NoCollapse | .NoSavedSettings;

    ImGui.PushStyleVar(.WindowPadding, .{10, 7});
    ImGui.PushStyleColor(.WindowBg, .{0.118, 0.133, 0.161, 1.0});
    ImGui.Begin("##Toolbar", null, flags);
    ImGui.PopStyleColor();
    ImGui.PopStyleVar();

    // render compact sidebar toggle button ("Sidebar" or "[=]") flipping app.sidebar.is_open
    // ImGui.SameLine()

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
        // center camera origin inside actual canvas_size instead of hardcoded 720x420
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

    // right-align "Reader" toggle button pinned to right edge of toolbar
    // clicking toggles app.reader.is_open (showing active accent tint when open)

    ImGui.End();

    if app.show_folder_modal {
        ImGui.SetNextWindowPos(.{viewport_w * 0.5, 220}, .Always, .{0.5, 0.5});
        ImGui.SetNextWindowSize(.{540, 125}, .Always);
        if ImGui.Begin("Open Concept Map Folder", *app.show_folder_modal, .NoResize | .NoCollapse) {
            ImGui.Text("Folder path (containing .md or .yaml concept files):");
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

    // initialize docked sidebar and reader pane defaults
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
    // call apply_app_theme() and load_app_fonts(*app.fonts) before entering main frame loop
    io := ImGui.GetIO();

    args := get_command_line_arguments();
    initial_folder := ifx args.count >= 2 then args[1] else "data-indexing-concept-map";
    set_c_buf(app.folder_buf, initial_folder);
    load_concept_folder(*app, *watcher, initial_folder);

    // Center initial camera inside the center canvas pane (accounting for initial 260px sidebar)
    app.canvas.pan_offset = .{ (1440.0 - app.sidebar.width) * 0.5, (900.0 - 40.0) * 0.5 };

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
                alt  := (mod & KMOD_ALT) != 0;
                // <~> Keyboard shortcuts for toggling sidebar (Ctrl+B), opening folders (Ctrl+O), and card history (Alt+Left/Right). <~>
                // if ctrl && sym == SDLK_b, toggle app.sidebar.is_open
                // else if ctrl && sym == SDLK_o, copy root_dir into folder_buf and open app.show_folder_modal
                // else if alt && sym == SDLK_LEFT, call navigate_reader_history(*app, -1, last_canvas_size)
                // else if alt && sym == SDLK_RIGHT, call navigate_reader_history(*app, +1, last_canvas_size)
                // else if sym == SDLK_ESCAPE && app.show_folder_modal, close folder modal
            }
        }

        now_ms := to_milliseconds(current_time_monotonic());
        poll_and_reload_changes(*app, *watcher, now_ms);

        ImGui_ImplSdl_NewFrame(window);
        ImGui.NewFrame();

        vw := io.DisplaySize.x;
        vh := io.DisplaySize.y;

        // <~>
        // Computes the non-overlapping 3-pane geometry below the 40px toolbar:
        // left sidebar | center graph canvas | right docked Card Reader.
        // <~>
        // toolbar_h = 40.0; body_h = max(vh - toolbar_h, 1.0)
        // left_w = app.sidebar.is_open ? clamp(app.sidebar.width, 180.0, max(vw * 0.45, 180.0)) : 0.0
        // right_w = app.reader.is_open ? clamp(app.reader.width, 300.0, max(vw * 0.55, 300.0)) : 0.0
        // canvas_pos = .{left_w, toolbar_h}; canvas_size = .{max(vw - left_w - right_w, 120.0), body_h}
        // call render_toolbar(*app, *watcher, vw, canvas_size)
        // call render_sidebar(*app, .{0, toolbar_h}, body_h, canvas_size)
        // call render_graph_canvas(*app, canvas_pos, canvas_size)
        // call render_card_reader_pane(*app, .{vw - right_w, toolbar_h}, .{right_w, body_h}, canvas_size)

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
