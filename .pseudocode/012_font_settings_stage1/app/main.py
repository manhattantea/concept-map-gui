from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path


def _configure_wsl_gpu_backend() -> None:
    # Must run before imgui_bundle loads libGL so Mesa uses D3D12 instead of llvmpipe
    if os.path.exists("/dev/dxg") and "GALLIUM_DRIVER" not in os.environ:
        os.environ["GALLIUM_DRIVER"] = "d3d12"


_configure_wsl_gpu_backend()

from imgui_bundle import hello_imgui, icons_fontawesome_4, imgui, imgui_md, immapp

from app.fonts import (
    CODE_SCALE_MAX,
    CODE_SCALE_MIN,
    LESSON_FONT_MAX,
    LESSON_FONT_MIN,
    SIDEBAR_FONT_MAX,
    SIDEBAR_FONT_MIN,
    TREE_FONT_MAX,
    TREE_FONT_MIN,
    UI_FONT_MAX,
    UI_FONT_MIN,
    FontRegistry,
    clamp_font_float,
    render_font_settings_window,
)
from app.lesson_reader import CONCEPT_URL_PREFIX, render_lesson_reader
from app.loader import (
    discover_concept_maps,
    load_concept_folder,
)
from app.models import AppState, CardStatus, SidebarSortMode, TreeDirection, TreeStyle
from app.prereq_tree import build_prereq_tree
from app.sidebar import render_file_browser
from app.tree_view import render_prereq_tree_window

LAYOUT_INI_FILENAME = "concept_map_layout.ini"


def ensure_tree_up_to_date(state: AppState) -> None:
    if not state.tree_dirty:
        return
    if state.locked_root_id is None or state.locked_root_id not in state.cards:
        state.cached_tree = None
        state.tree_dirty = False
        return
    state.cached_tree = build_prereq_tree(
        state.locked_root_id,
        state.cards,
        state.tree_style,
        state.tree_direction,
        state.use_transitive_reduction,
        state.pin_basics_to_outer,
    )
    state.tree_version += 1
    state.cached_highlight_key = None
    state.tree_dirty = False


def navigate_to_card(
    state: AppState,
    concept_id: str,
    lock_as_root: bool,
    record_history: bool = True,
) -> None:
    if concept_id not in state.cards:
        return

    state.active_card_id = concept_id
    state.reader_scroll_to_top = True

    if lock_as_root or state.locked_root_id is None:
        state.locked_root_id = concept_id
        state.prereq_trail = [concept_id]
        state.tree_dirty = True
        state.canvas_needs_center = True
    else:
        if concept_id in state.prereq_trail:
            existing_idx = state.prereq_trail.index(concept_id)
            state.prereq_trail = state.prereq_trail[: existing_idx + 1]
        else:
            state.prereq_trail.append(concept_id)

    if record_history:
        current_hist = (
            state.nav_history[state.nav_index]
            if 0 <= state.nav_index < len(state.nav_history)
            else None
        )
        if current_hist != concept_id:
            state.nav_history = state.nav_history[: state.nav_index + 1]
            state.nav_history.append(concept_id)
            state.nav_index = len(state.nav_history) - 1


def step_history(state: AppState, delta: int) -> None:
    target_idx = state.nav_index + delta
    if target_idx < 0 or target_idx >= len(state.nav_history):
        return
    state.nav_index = target_idx
    navigate_to_card(
        state,
        state.nav_history[target_idx],
        lock_as_root=False,
        record_history=False,
    )


def step_up_prereq_trail(state: AppState) -> None:
    if len(state.prereq_trail) <= 1:
        return
    state.prereq_trail.pop()
    navigate_to_card(
        state, state.prereq_trail[-1], lock_as_root=False, record_history=True
    )


def _choose_initial_card_id(state: AppState) -> str | None:
    if not state.cards:
        return None
    non_external = sorted(
        (card for card in state.cards.values() if not card.is_external),
        key=lambda card: card.id,
    )
    for card in non_external:
        if (
            card.status in (CardStatus.GENERATED, CardStatus.EDITED)
            and card.prerequisites
        ):
            return card.id
    for card in non_external:
        if card.prerequisites:
            return card.id
    if non_external:
        return non_external[0].id
    return sorted(state.cards.keys())[0]


def open_concept_folder(state: AppState, folder_path: Path) -> None:
    if not folder_path.is_absolute():
        candidate = (state.workspace_root / folder_path).resolve()
        resolved_path = candidate if candidate.exists() else folder_path.resolve()
    else:
        resolved_path = folder_path.resolve()

    cards, error_msg = load_concept_folder(resolved_path)
    state.current_folder = resolved_path
    state.folder_input_text = str(resolved_path)
    state.cards = cards
    state.load_error = error_msg
    state.cards_version += 1
    state.cached_sidebar_key = None
    state.cached_md_key = None

    state.nav_history = []
    state.nav_index = -1
    state.prereq_trail = []
    state.locked_root_id = None
    state.active_card_id = None

    initial_id = _choose_initial_card_id(state)
    if initial_id is not None:
        navigate_to_card(state, initial_id, lock_as_root=True)

    state.tree_dirty = True
    state.canvas_needs_center = True


def _reload_current_folder(state: AppState) -> None:
    if state.current_folder is None:
        return
    state.discovered_maps = discover_concept_maps(state.workspace_root)
    cards, error_msg = load_concept_folder(state.current_folder)
    state.cards = cards
    state.load_error = error_msg
    state.cards_version += 1
    state.cached_sidebar_key = None
    state.cached_md_key = None

    if state.nav_history:
        pruned_history: list[str] = []
        new_nav_index = -1
        for idx, cid in enumerate(state.nav_history):
            if cid in state.cards:
                pruned_history.append(cid)
                if idx <= state.nav_index:
                    new_nav_index = len(pruned_history) - 1
        state.nav_history = pruned_history
        if pruned_history and new_nav_index < 0:
            new_nav_index = 0
        state.nav_index = new_nav_index
    else:
        state.nav_index = -1
    if state.locked_root_id not in state.cards:
        state.locked_root_id = _choose_initial_card_id(state)
        state.prereq_trail = [state.locked_root_id] if state.locked_root_id else []
        state.canvas_needs_center = True

    if state.active_card_id not in state.cards:
        state.active_card_id = state.locked_root_id

    state.prereq_trail = [cid for cid in state.prereq_trail if cid in state.cards]
    state.tree_dirty = True


def _parse_bool_pref(raw: str, default: bool) -> bool:
    cleaned = raw.strip().lower()
    if cleaned in ("1", "true", "yes", "on"):
        return True
    if cleaned in ("0", "false", "no", "off"):
        return False
    return default


def _parse_float_pref(raw: str, default: float, low: float, high: float) -> float:
    # parse stripped float string from hello_imgui pref; on empty or ValueError return default
    # clamp parsed value to low..high via clamp_font_float
    pass


def load_user_prefs(state: AppState, font_registry: FontRegistry | None = None) -> None:
    saved_folder = hello_imgui.load_user_pref("last_folder").strip()
    saved_locked_root = hello_imgui.load_user_pref("locked_root").strip()
    saved_style = hello_imgui.load_user_pref("tree_style").strip()
    saved_direction = hello_imgui.load_user_pref("tree_direction").strip()
    saved_tr = hello_imgui.load_user_pref("use_transitive_reduction")
    saved_pin = hello_imgui.load_user_pref("pin_basics_to_outer")
    saved_sort_mode = hello_imgui.load_user_pref("sidebar_sort_mode").strip()
    saved_flat_mode = hello_imgui.load_user_pref("sidebar_flat_mode")

    # <~>
    # Restores persisted font family choices and per-area font sizes from
    # concept_map_layout.ini, validating families against discovered fonts and
    # clamping sizes to safe slider bounds.
    # <~>
    # load ui_font_family and lesson_font_family prefs; keep only if present in font_registry
    # load and clamp ui_font_size, sidebar_font_size, lesson_font_size, tree_font_size, code_font_scale via _parse_float_pref

    try:
        if saved_style:
            state.tree_style = TreeStyle(saved_style)
    except ValueError:
        pass

    try:
        if saved_direction:
            state.tree_direction = TreeDirection(saved_direction)
    except ValueError:
        pass

    try:
        if saved_sort_mode:
            state.sidebar_sort_mode = SidebarSortMode(saved_sort_mode)
    except ValueError:
        pass

    state.sidebar_flat_mode = _parse_bool_pref(saved_flat_mode, state.sidebar_flat_mode)

    state.use_transitive_reduction = _parse_bool_pref(
        saved_tr, state.use_transitive_reduction
    )
    state.pin_basics_to_outer = _parse_bool_pref(saved_pin, state.pin_basics_to_outer)

    if saved_folder and Path(saved_folder).is_dir():
        open_concept_folder(state, Path(saved_folder))
    elif state.discovered_maps:
        open_concept_folder(state, state.discovered_maps[0])

    if saved_locked_root and saved_locked_root in state.cards:
        navigate_to_card(state, saved_locked_root, lock_as_root=True)


def save_user_prefs(state: AppState) -> None:
    hello_imgui.save_user_pref(
        "last_folder",
        str(state.current_folder) if state.current_folder is not None else "",
    )
    hello_imgui.save_user_pref("locked_root", state.locked_root_id or "")
    hello_imgui.save_user_pref("tree_style", state.tree_style.value)
    hello_imgui.save_user_pref("tree_direction", state.tree_direction.value)
    hello_imgui.save_user_pref(
        "use_transitive_reduction",
        "1" if state.use_transitive_reduction else "0",
    )
    hello_imgui.save_user_pref(
        "pin_basics_to_outer",
        "1" if state.pin_basics_to_outer else "0",
    )
    hello_imgui.save_user_pref("sidebar_sort_mode", state.sidebar_sort_mode.value)
    hello_imgui.save_user_pref(
        "sidebar_flat_mode",
        "1" if state.sidebar_flat_mode else "0",
    )
    # save ui_font_family, lesson_font_family, ui_font_size, sidebar_font_size, lesson_font_size, tree_font_size, code_font_scale prefs


def build_docking_params(
    state: AppState,
    font_registry: FontRegistry,
    on_open_link: Callable[[str], None],
) -> hello_imgui.DockingParams:
    docking_params = hello_imgui.DockingParams()
    docking_params.layout_condition = hello_imgui.DockingLayoutCondition.first_use_ever

    split_left = hello_imgui.DockingSplit()
    split_left.initial_dock = "MainDockSpace"
    split_left.new_dock = "FileBrowserSpace"
    split_left.direction = imgui.Dir.left
    split_left.ratio = 0.22

    split_right = hello_imgui.DockingSplit()
    split_right.initial_dock = "MainDockSpace"
    split_right.new_dock = "LessonReaderSpace"
    split_right.direction = imgui.Dir.right
    split_right.ratio = 0.52

    docking_params.docking_splits = [split_left, split_right]

    file_browser_win = hello_imgui.DockableWindow()
    file_browser_win.label = "File Browser"
    file_browser_win.dock_space_name = "FileBrowserSpace"
    file_browser_win.can_be_closed = True
    file_browser_win.include_in_view_menu = True
    file_browser_win.remember_is_visible = True
    file_browser_win.gui_function = lambda: render_file_browser(
        state,
        on_select_root=lambda cid: navigate_to_card(state, cid, lock_as_root=True),
        on_open_folder=lambda path: open_concept_folder(state, path),
        on_reload=lambda: _reload_current_folder(state),
        ui_font=font_registry.get_ui_font(state.ui_font_family),
    )

    prereq_tree_win = hello_imgui.DockableWindow()
    prereq_tree_win.label = "Prerequisite Tree"
    prereq_tree_win.dock_space_name = "MainDockSpace"
    prereq_tree_win.can_be_closed = True
    prereq_tree_win.include_in_view_menu = True
    prereq_tree_win.remember_is_visible = True
    prereq_tree_win.gui_function = lambda: render_prereq_tree_window(
        state,
        on_read_card=lambda cid: navigate_to_card(state, cid, lock_as_root=False),
        on_lock_root=lambda cid: navigate_to_card(state, cid, lock_as_root=True),
        ui_font=font_registry.get_ui_font(state.ui_font_family),
    )

    lesson_reader_win = hello_imgui.DockableWindow()
    lesson_reader_win.label = "Lesson Reader"
    lesson_reader_win.dock_space_name = "LessonReaderSpace"
    lesson_reader_win.can_be_closed = True
    lesson_reader_win.include_in_view_menu = True
    lesson_reader_win.remember_is_visible = True
    lesson_reader_win.gui_function = lambda: render_lesson_reader(
        state,
        on_read_card=lambda cid: navigate_to_card(state, cid, lock_as_root=False),
        on_lock_root=lambda cid: navigate_to_card(state, cid, lock_as_root=True),
        on_history_step=lambda delta: step_history(state, delta),
        on_step_up_trail=lambda: step_up_prereq_trail(state),
        ui_font=font_registry.get_ui_font(state.ui_font_family),
        on_prepare_markdown_font=lambda: font_registry.apply_lesson_markdown_font(
            state, on_open_link
        ),
    )

    docking_params.dockable_windows = [
        file_browser_win,
        prereq_tree_win,
        lesson_reader_win,
    ]
    return docking_params


def main() -> None:
    workspace_root = Path(__file__).resolve().parent.parent
    state = AppState(workspace_root=workspace_root)
    state.discovered_maps = discover_concept_maps(workspace_root)
    font_registry = FontRegistry()

    runner_params = hello_imgui.RunnerParams()
    runner_params.app_window_params.window_title = "Concept Map Studio"
    runner_params.app_window_params.window_geometry.size = (1440, 900)
    runner_params.imgui_window_params.default_imgui_window_type = (
        hello_imgui.DefaultImGuiWindowType.provide_full_screen_dock_space
    )
    # Keep single-OS-window docking for Linux/WSL window manager stability
    runner_params.imgui_window_params.enable_viewports = False
    runner_params.ini_folder_type = hello_imgui.IniFolderType.current_folder
    runner_params.ini_filename = LAYOUT_INI_FILENAME
    runner_params.imgui_window_params.show_menu_bar = True
    runner_params.imgui_window_params.show_menu_view = False
    runner_params.imgui_window_params.show_status_bar = True

    md_options = imgui_md.MarkdownOptions()

    def handle_open_link(url: str) -> None:
        if url.startswith(CONCEPT_URL_PREFIX):
            concept_id = url[len(CONCEPT_URL_PREFIX) :].strip()
            if concept_id:
                navigate_to_card(state, concept_id, lock_as_root=False)
        else:
            imgui_md.on_open_link_default(url)

    md_options.callbacks.on_open_link = handle_open_link
    runner_params.docking_params = build_docking_params(
        state, font_registry, handle_open_link
    )

    def on_pre_new_frame() -> None:
        # <~>
        # Applies the active UI font size and default font family before Dear ImGui
        # starts the frame so menus, status bar, and tooltips reflect settings live.
        # <~>
        # update imgui.get_style().font_size_base = state.ui_font_size
        # update imgui.get_io().font_default to font_registry.get_ui_font(state.ui_font_family) when loaded
        io = imgui.get_io()
        if imgui.is_key_pressed(imgui.Key.f5, False) or (
            io.key_ctrl
            and imgui.is_key_pressed(imgui.Key.r, False)
            and not io.want_text_input
        ):
            _reload_current_folder(state)
        ensure_tree_up_to_date(state)
        if state.request_layout_reset:
            runner_params.docking_params.layout_reset = True
            state.request_layout_reset = False

    def on_show_menus() -> None:
        if imgui.begin_menu("File"):
            if imgui.menu_item_simple("Reload Folder", "F5 / Ctrl+R"):
                _reload_current_folder(state)
            imgui.end_menu()

        if imgui.begin_menu("View"):
            for win in runner_params.docking_params.dockable_windows:
                clicked, visible = imgui.menu_item(win.label, "", win.is_visible)
                if clicked:
                    win.is_visible = visible
            imgui.separator()
            # render toggle menu item "Font Settings..." bound to state.show_font_settings
            if imgui.menu_item_simple("Reset Window Layout"):
                state.request_layout_reset = True
            imgui.end_menu()

        # <~>
        # Pins the gear icon button to the far-right end of the top menu bar so font
        # settings stay reachable regardless of dockable window layout.
        # <~>
        # compute right-aligned cursor_x in the menu bar for the gear button (icons_fontawesome_4.ICON_FA_COG)
        # highlight button with accent color when state.show_font_settings is True
        # clicking the gear button toggles state.show_font_settings
        # show hover tooltip "Font & Appearance Settings"

    def on_show_gui() -> None:
        # render floating Font Settings window when state.show_font_settings is True via render_font_settings_window(state, font_registry)
        pass

    def on_before_exit() -> None:
        # persist user prefs including font settings via save_user_prefs(state)
        # release managed imgui_md contexts via font_registry.destroy_md_contexts()
        pass

    def on_show_status() -> None:
        folder_name = (
            state.current_folder.name if state.current_folder is not None else "None"
        )
        locked_str = state.locked_root_id or "-"
        active_str = state.active_card_id or "-"
        imgui.text_unformatted(
            f"Folder: {folder_name}  |  Cards: {len(state.cards)}  |  "
            f"Locked Root: {locked_str}  |  Active: {active_str}"
        )

    runner_params.callbacks.load_additional_fonts = font_registry.load_all_fonts
    runner_params.callbacks.post_init = lambda: load_user_prefs(state, font_registry)
    runner_params.callbacks.before_exit = on_before_exit
    runner_params.callbacks.pre_new_frame = on_pre_new_frame
    runner_params.callbacks.show_menus = on_show_menus
    runner_params.callbacks.show_gui = on_show_gui
    runner_params.callbacks.show_status = on_show_status

    addons = immapp.AddOnsParams(
        with_markdown=True,
        with_markdown_options=md_options,
    )
    immapp.run(runner_params, addons)


if __name__ == "__main__":
    main()
