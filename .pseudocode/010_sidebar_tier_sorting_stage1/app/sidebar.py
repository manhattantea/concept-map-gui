from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from imgui_bundle import ImVec2, ImVec4, imgui

from app.models import AppState, CardStatus, ConceptCard, SidebarSortMode

STATUS_BADGE_MAP: dict[CardStatus, tuple[str, ImVec4]] = {
    CardStatus.GENERATED: ("[G]", ImVec4(0.30, 0.84, 0.48, 1.0)),
    CardStatus.EDITED: ("[E]", ImVec4(0.38, 0.72, 0.98, 1.0)),
    CardStatus.SKELETON: ("[S]", ImVec4(0.62, 0.66, 0.72, 1.0)),
    CardStatus.EXTERNAL_STUB: ("[X]", ImVec4(0.94, 0.70, 0.28, 1.0)),
}

TIER_BADGE_COLOR = ImVec4(0.56, 0.74, 0.84, 1.0)

SORT_OPTIONS: tuple[tuple[str, SidebarSortMode], ...] = (
    ("Tier (High -> Low)", SidebarSortMode.TIER_DESC),
    ("Tier (Low -> High)", SidebarSortMode.TIER_ASC),
    ("Name (A-Z)", SidebarSortMode.NAME_ASC),
)

FILTER_CHIPS: tuple[tuple[str, str], ...] = (
    ("All", "all"),
    ("Lessons", "generated"),
    ("Skeleton", "skeleton"),
    ("External", "external"),
)


def card_matches_filters(
    card: ConceptCard,
    query: str,
    status_filter: str,
) -> bool:
    normalized_query = query.strip().lower()

    if status_filter == "generated":
        if card.status not in (CardStatus.GENERATED, CardStatus.EDITED):
            return False
    elif status_filter == "skeleton":
        if card.status != CardStatus.SKELETON:
            return False
    elif status_filter == "external":
        if not card.is_external:
            return False
    elif status_filter == "all":
        if card.is_external and not normalized_query:
            return False

    if normalized_query:
        in_text = (
            normalized_query in card.id.lower()
            or normalized_query in card.title.lower()
            or normalized_query in card.domain.lower()
            or normalized_query in card.description.lower()
            or any(normalized_query in tag.lower() for tag in card.tags)
        )
        if not in_text:
            return False

    return True


def _sort_key_for_mode(
    card: ConceptCard,
    sort_mode: SidebarSortMode,
) -> tuple[int, str]:
    # if sort_mode is SidebarSortMode.TIER_DESC
        # return (-card.tier, card.id) so highest longest-path tier comes first, ties A-Z by id
    # if sort_mode is SidebarSortMode.TIER_ASC
        # return (card.tier, card.id) so lowest tier (basics) comes first, ties A-Z by id
    # return (0, card.id) for alphabetical A-Z ordering


def _render_card_row(
    card: ConceptCard,
    state: AppState,
    on_select_root: Callable[[str], None],
) -> None:
    badge_text, badge_color = STATUS_BADGE_MAP.get(
        card.status,
        ("[S]", ImVec4(0.62, 0.66, 0.72, 1.0)),
    )
    imgui.text_colored(badge_color, badge_text)
    # <~>
    # Displays a compact tier badge between the status tag and card title so users can
    # scan each concept's longest-path depth at a glance in both flat and grouped views.
    # <~>
    # stay on same line with 4px gap and render colored text "T{card.tier}" in TIER_BADGE_COLOR
    imgui.same_line(0.0, 6.0)

    root_suffix = " [ROOT]" if card.id == state.locked_root_id else ""
    is_selected = card.id == state.active_card_id
    clicked, _ = imgui.selectable(
        f"{card.title}{root_suffix}##card_{card.id}",
        is_selected,
    )
    if clicked:
        on_select_root(card.id)

    if imgui.is_item_hovered():
        imgui.begin_tooltip()
        imgui.push_text_wrap_pos(320.0)
        imgui.text_unformatted(card.title)
        # render disabled metadata line: "id: {card.id}  |  tier: {card.tier}  |  role: {card.role or '-'}  |  prereqs: {len(card.prerequisites)}"
        if card.description:
            imgui.spacing()
            imgui.text_wrapped(card.description)
        imgui.pop_text_wrap_pos()
        imgui.end_tooltip()


# <~>
# Rebuilds the cached File Browser lists only when cards, filters, view mode, or sort
# mode change. Pre-sorts matching cards and builds both folder and tier buckets so
# rendering stays zero-allocation per frame.
# <~>
def _refresh_sidebar_cache(state: AppState) -> None:
    # build cache_key tuple from (cards_version, sidebar_filter, sidebar_status_filter, sidebar_flat_mode, sidebar_sort_mode)
    # if state.cached_sidebar_key equals cache_key
        # return early

    # collect all cards passing card_matches_filters, sorted by _sort_key_for_mode(card, state.sidebar_sort_mode)

    # partition matching cards into folders_map (by relative_folder), tiers_map (by card.tier), and external_cards
    # for each card in matching
        # if card.is_external
            # append card to external_cards
        # else
            # append card to folders_map[card.relative_folder or "."]
            # append card to tiers_map[card.tier]

    # sort folders_map entries alphabetically by folder path
    # sort tiers_map entries descending when sidebar_sort_mode is TIER_DESC, otherwise ascending
    # store matching, sorted folder groups, sorted tier groups, external_cards, and cache_key on state


def render_file_browser(
    state: AppState,
    on_select_root: Callable[[str], None],
    on_open_folder: Callable[[Path], None],
    on_reload: Callable[[], None],
) -> None:
    if state.discovered_maps:
        preview = (
            state.current_folder.name
            if state.current_folder is not None
            else "Select map..."
        )
        imgui.set_next_item_width(-1.0)
        if imgui.begin_combo("##discovered_maps", f"Map: {preview}"):
            for map_path in state.discovered_maps:
                is_current = state.current_folder == map_path
                clicked, _ = imgui.selectable(
                    f"{map_path.name}##map_{map_path}", is_current
                )
                if clicked:
                    on_open_folder(map_path)
            imgui.end_combo()

    avail_w = imgui.get_content_region_avail().x
    imgui.set_next_item_width(max(80.0, avail_w - 116.0))
    enter_pressed, updated_path = imgui.input_text_with_hint(
        "##folder_path",
        "Concept map folder...",
        state.folder_input_text,
        imgui.InputTextFlags_.enter_returns_true,
    )
    state.folder_input_text = updated_path
    imgui.same_line(0.0, 4.0)
    load_clicked = imgui.button("Load")
    imgui.same_line(0.0, 4.0)
    if imgui.button("Reload"):
        on_reload()
    if imgui.is_item_hovered():
        imgui.set_tooltip("Reload concept JSON files from disk (F5 / Ctrl+R)")

    if (enter_pressed or load_clicked) and state.folder_input_text.strip():
        on_open_folder(Path(state.folder_input_text.strip()))

    if state.load_error:
        imgui.push_style_color(imgui.Col_.text, ImVec4(0.96, 0.48, 0.30, 1.0))
        imgui.text_wrapped(state.load_error)
        imgui.pop_style_color()

    imgui.separator()

    imgui.set_next_item_width(-1.0)
    _, updated_filter = imgui.input_text_with_hint(
        "##sidebar_filter",
        "Filter concepts, tags...",
        state.sidebar_filter,
    )
    state.sidebar_filter = updated_filter

    for idx, (chip_label, chip_key) in enumerate(FILTER_CHIPS):
        if idx > 0:
            imgui.same_line(0.0, 4.0)
        is_active = state.sidebar_status_filter == chip_key
        if is_active:
            imgui.push_style_color(imgui.Col_.button, ImVec4(0.22, 0.48, 0.78, 1.0))
            imgui.push_style_color(
                imgui.Col_.button_hovered, ImVec4(0.28, 0.56, 0.88, 1.0)
            )
        if imgui.small_button(f"{chip_label}##filter_{chip_key}"):
            state.sidebar_status_filter = chip_key
        if is_active:
            imgui.pop_style_color(2)

    # <~>
    # Adds a full-width Sort selector directly beneath the status filter chips in File
    # Browser so users can switch between longest-path tier order and alphabetical order.
    # <~>
    # resolve active sort label from SORT_OPTIONS matching state.sidebar_sort_mode
    # render full-width combo "##sidebar_sort" with preview "Sort: {active_label}"
        # for each (option_label, option_mode) in SORT_OPTIONS
            # render selectable "{option_label}##sort_{option_mode.value}" marked selected when matching state.sidebar_sort_mode
            # if clicked
                # set state.sidebar_sort_mode = option_mode
        # end combo

    _refresh_sidebar_cache(state)
    matching = state.cached_sidebar_matching
    folder_groups = state.cached_sidebar_folders
    tier_groups = state.cached_sidebar_tiers
    external_cards = state.cached_sidebar_external

    _, flat_mode = imgui.checkbox("Flat list", state.sidebar_flat_mode)
    state.sidebar_flat_mode = flat_mode
    imgui.same_line(0.0, 10.0)
    imgui.text_disabled(f"{len(matching)}/{len(state.cards)} cards")

    imgui.separator()

    imgui.begin_child(
        "##file_browser_cards",
        ImVec2(0.0, 0.0),
        imgui.ChildFlags_.none,
        imgui.WindowFlags_.none,
    )
    if not matching:
        avail = imgui.get_content_region_avail()
        msg = "No matching concept cards"
        msg_w = imgui.calc_text_size(msg).x
        imgui.set_cursor_pos_x(max(8.0, (avail.x - msg_w) * 0.5))
        imgui.set_cursor_pos_y(max(12.0, avail.y * 0.25))
        imgui.text_disabled(msg)
        imgui.end_child()
        return

    if state.sidebar_flat_mode:
        for card in matching:
            _render_card_row(card, state, on_select_root)
    else:
        # <~>
        # Groups non-external cards into collapsible "Tier N" headers when sorting by
        # tier, falling back to folder grouping when sorting alphabetically by name.
        # <~>
        # if state.sidebar_sort_mode is TIER_DESC or TIER_ASC
            # for each (tier_val, group_cards) in tier_groups
                # render collapsible tree node "Tier {tier_val} ({len(group_cards)})##tier_{tier_val}" expanded by default
                # if node is open
                    # for each card in group_cards
                        # call _render_card_row(card, state, on_select_root)
                    # pop tree node
        # else
            # for each (folder_name, group_cards) in folder_groups
                # render collapsible tree node "{folder_name} ({len(group_cards)})##dir_{folder_name}" expanded by default
                # if node is open
                    # for each card in group_cards
                        # call _render_card_row(card, state, on_select_root)
                    # pop tree node

        if external_cards:
            # use default_open flag when sidebar_status_filter == "external", else collapsed (none)
            ext_label = f"[External References] ({len(external_cards)})##dir_external"
            if imgui.tree_node_ex(ext_label, ext_flags):
                for card in external_cards:
                    _render_card_row(card, state, on_select_root)
                imgui.tree_pop()

    imgui.end_child()
