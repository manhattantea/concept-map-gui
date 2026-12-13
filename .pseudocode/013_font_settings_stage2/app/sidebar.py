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
    if sort_mode == SidebarSortMode.TIER_DESC:
        return (-card.tier, card.id)
    if sort_mode == SidebarSortMode.TIER_ASC:
        return (card.tier, card.id)
    return (0, card.id)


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
    imgui.same_line(0.0, 4.0)
    imgui.text_colored(TIER_BADGE_COLOR, f"T{card.tier}")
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
        imgui.text_disabled(
            f"id: {card.id}  |  tier: {card.tier}  |  role: {card.role or '-'}  |  prereqs: {len(card.prerequisites)}"
        )
        if card.description:
            imgui.spacing()
            imgui.text_wrapped(card.description)
        imgui.pop_text_wrap_pos()
        imgui.end_tooltip()


def _refresh_sidebar_cache(state: AppState) -> None:
    cache_key = (
        state.cards_version,
        state.sidebar_filter,
        state.sidebar_status_filter,
        state.sidebar_flat_mode,
        state.sidebar_sort_mode,
    )
    if state.cached_sidebar_key == cache_key:
        return

    matching = sorted(
        (
            card
            for card in state.cards.values()
            if card_matches_filters(
                card, state.sidebar_filter, state.sidebar_status_filter
            )
        ),
        key=lambda card: _sort_key_for_mode(card, state.sidebar_sort_mode),
    )

    folders_map: dict[str, list[ConceptCard]] = {}
    tiers_map: dict[int, list[ConceptCard]] = {}
    external_cards: list[ConceptCard] = []
    for card in matching:
        if card.is_external:
            external_cards.append(card)
        else:
            folder_key = card.relative_folder or "."
            folders_map.setdefault(folder_key, []).append(card)
            tiers_map.setdefault(card.tier, []).append(card)

    state.cached_sidebar_matching = matching
    state.cached_sidebar_folders = sorted(folders_map.items(), key=lambda item: item[0])
    state.cached_sidebar_tiers = sorted(
        tiers_map.items(),
        key=lambda item: item[0],
        reverse=state.sidebar_sort_mode == SidebarSortMode.TIER_DESC,
    )
    state.cached_sidebar_external = external_cards
    state.cached_sidebar_key = cache_key


def render_file_browser(
    state: AppState,
    on_select_root: Callable[[str], None],
    on_open_folder: Callable[[Path], None],
    on_reload: Callable[[], None],
    ui_font: imgui.ImFont | None = None,
) -> None:
    imgui.push_font(ui_font, state.sidebar_font_size)
    try:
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

        active_sort_label = next(
            (label for label, mode in SORT_OPTIONS if mode == state.sidebar_sort_mode),
            SORT_OPTIONS[0][0],
        )
        imgui.set_next_item_width(-1.0)
        if imgui.begin_combo("##sidebar_sort", f"Sort: {active_sort_label}"):
            for option_label, option_mode in SORT_OPTIONS:
                is_current = state.sidebar_sort_mode == option_mode
                clicked, _ = imgui.selectable(
                    f"{option_label}##sort_{option_mode.value}", is_current
                )
                if clicked:
                    state.sidebar_sort_mode = option_mode
            imgui.end_combo()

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
            if state.sidebar_sort_mode in (
                SidebarSortMode.TIER_DESC,
                SidebarSortMode.TIER_ASC,
            ):
                for tier_val, group_cards in tier_groups:
                    tier_label = (
                        f"Tier {tier_val} ({len(group_cards)})##tier_{tier_val}"
                    )
                    if imgui.tree_node_ex(
                        tier_label, imgui.TreeNodeFlags_.default_open
                    ):
                        for card in group_cards:
                            _render_card_row(card, state, on_select_root)
                        imgui.tree_pop()
            else:
                for folder_name, group_cards in folder_groups:
                    folder_label = (
                        f"{folder_name} ({len(group_cards)})##dir_{folder_name}"
                    )
                    if imgui.tree_node_ex(
                        folder_label, imgui.TreeNodeFlags_.default_open
                    ):
                        for card in group_cards:
                            _render_card_row(card, state, on_select_root)
                        imgui.tree_pop()

            if external_cards:
                ext_flags = (
                    imgui.TreeNodeFlags_.default_open
                    if state.sidebar_status_filter == "external"
                    else imgui.TreeNodeFlags_.none
                )
                ext_label = (
                    f"[External References] ({len(external_cards)})##dir_external"
                )
                if imgui.tree_node_ex(ext_label, ext_flags):
                    for card in external_cards:
                        _render_card_row(card, state, on_select_root)
                    imgui.tree_pop()

        imgui.end_child()
    finally:
        imgui.pop_font()
