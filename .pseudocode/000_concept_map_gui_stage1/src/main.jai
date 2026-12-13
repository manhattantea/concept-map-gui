// <~>
// Application entry point for the Jai + ImGui Concept Map Visualizer.
// Initializes the OS window, OpenGL context, ImGui fonts/style, top toolbar,
// live YAML watcher, interactive graph canvas, and resizable topic card windows.
// <~>

#import "Basic";
#import "Window_Creation";
#import "Input";
#import "GL";
#import "ImGui";

#load "model.jai";
#load "yaml_loader.jai";
#load "graph_canvas.jai";
#load "card_renderer.jai";

// <~>
// Draws the top toolbar pinned across the top of the viewport with folder opening,
// live-reload status, global fold/unfold controls, edge-type filters, and quick search.
// <~>
render_toolbar :: (app: *App_State, watcher: *Concept_Watcher) {
    // begin fixed top menu/toolbar bar (height 38px, full window width)
    // render "Open Folder..." button -> sets app.show_folder_modal = true
    // render active folder name and node count badge (e.g. "data-indexing-concept-map (60 concepts)")
    // render "Fold All" and "Unfold All" buttons calling set_all_cards_folded(app, true/false)
    // render "Reset Layout" button clearing has_manual_pos and calling compute_initial_layout(*app.graph)
    // render edge filter checkboxes: "Prerequisites", "Composed Of", "Related", "External Refs"
    // render search input box ("Filter / Jump to concept...") that highlights matching nodes and centers on Enter
    // if app.graph.last_reload_err is non-empty
        // render compact red warning indicator with hover tooltip showing the exact YAML error
    // end toolbar bar

    // if app.show_folder_modal is true
        // render centered modal popup with folder path input (pre-filled with app.folder_buf), "Load" and "Cancel" buttons
        // on "Load", call load_concept_folder(*app.graph, watcher, folder_path) and close modal
}

// <~>
// Bootstraps the window, OpenGL/ImGui backend, default font + bold/italic/monospace
// variants, loads the initial concept-map folder from CLI args (or default
// `data-indexing-concept-map`), and runs the 60fps interactive render loop.
// <~>
main :: () {
    // initialize App_State with default canvas zoom = 1.0, show_prerequisites = true, show_composed_of = true, show_related = true
    // create OS window (1440x900, resizable, title "Concept Map Visualizer") and initialize OpenGL 3.3 context
    // initialize ImGui context, dark theme styling, and load UI/bold/italic/mono fonts
    // initialize Math_Renderer_Cache (set cache_dir under temp/cache and probe if external LaTeX/Typst CLI is available)

    // determine initial folder: first CLI argument if provided, else "data-indexing-concept-map"
    // call load_concept_folder(*app.graph, *watcher, initial_folder)

    while !app.should_quit {
        // poll OS window & input events, forwarding keyboard/mouse events to ImGui
        // handle global shortcuts: Ctrl+Shift+F -> toggle fold/unfold all cards, Ctrl+O -> open folder modal
        // call poll_and_reload_changes(*app.graph, *watcher, current_time_ms) for real-time YAML updates

        // begin new ImGui frame
        // call render_toolbar(*app, *watcher)
        // call render_graph_canvas(*app, canvas_pos, canvas_size) covering viewport below toolbar
        // call render_open_cards(*app) for all unfolded resizable Markdown/LaTeX topic windows
        // render ImGui draw data to OpenGL framebuffer and swap window buffers

        // reset temporary storage at end of frame
    }

    // clean up File_Watcher, OpenGL math textures, ImGui context, and window
}
