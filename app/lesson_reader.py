from __future__ import annotations

from collections.abc import Callable

from imgui_bundle import ImVec2, ImVec4, imgui, imgui_md

from app.lesson_blocks import (
    CONCEPT_URL_PREFIX,
    CalloutBlock,
    CodeBlock,
    DiagramBlock,
    HeadingBlock,
    LessonBlock,
    MarkdownBlock,
    MathBlock,
    SolutionDrawerBlock,
    WidgetRefBlock,
    humanize_slug,
    parse_lesson_blocks,
    preprocess_lesson_markdown,
)
from app.lesson_widgets import (
    render_callout_block,
    render_code_block,
    render_diagram_widget,
    render_math_block,
    render_quiz_widget,
    render_stepper_widget,
)
from app.models import AppState, CardStatus, ConceptCard
from app.theme import ThemePalette, col32, get_palette

__all__ = [
    "CONCEPT_URL_PREFIX",
    "preprocess_lesson_markdown",
    "render_concept_chip_row",
    "render_lesson_reader",
]


def _render_pill_badges(
    items: list[str],
    col_x: float,
    col_w: float,
    bg_col: ImVec4,
    text_col: ImVec4,
    border_col: ImVec4,
    prefix: str = "",
    font: imgui.ImFont | None = None,
    font_size: float = 12.0,
) -> None:
    if not items:
        return
    draw_list = imgui.get_window_draw_list()
    imgui.push_font(font, font_size)
    pad_x = 8.0
    pad_y = 3.0
    gap_x = 6.0
    gap_y = 6.0
    line_h = imgui.get_text_line_height() + pad_y * 2.0

    imgui.set_cursor_pos_x(col_x)
    row_start_screen = imgui.get_cursor_screen_pos()
    cur_x = 0.0
    cur_y = 0.0
    active_font = font or imgui.get_font()

    for text in items:
        label = f"{prefix}{text}"
        w = imgui.calc_text_size(label).x + pad_x * 2.0
        if cur_x > 0.0 and cur_x + gap_x + w > col_w:
            cur_x = 0.0
            cur_y += line_h + gap_y
        px = row_start_screen.x + cur_x
        py = row_start_screen.y + cur_y
        draw_list.add_rect_filled(
            ImVec2(px, py), ImVec2(px + w, py + line_h), col32(bg_col), line_h * 0.5
        )
        draw_list.add_rect(
            ImVec2(px, py),
            ImVec2(px + w, py + line_h),
            col32(border_col),
            line_h * 0.5,
            1.0,
        )
        draw_list.add_text(
            active_font,
            font_size,
            ImVec2(px + pad_x, py + pad_y),
            col32(text_col),
            label,
        )
        cur_x += w + gap_x

    imgui.pop_font()
    imgui.dummy(ImVec2(col_w, cur_y + line_h))


def render_concept_chip_row(
    label: str,
    concept_ids: list[str],
    cards: dict[str, ConceptCard],
    composed_set: set[str],
    active_id: str | None,
    on_click_card: Callable[[str], None],
    palette: ThemePalette | None = None,
    col_x: float | None = None,
    col_w: float | None = None,
    heading_font: imgui.ImFont | None = None,
    ui_size: float = 14.0,
) -> None:
    if not concept_ids:
        return
    if palette is None:
        from app.models import ThemeMode

        palette = get_palette(ThemeMode.WARM_PAPER)

    if col_x is not None:
        imgui.set_cursor_pos_x(col_x)
    imgui.push_font(heading_font, max(11.5, ui_size * 0.82))
    imgui.text_colored(palette.text_muted, f"{label.upper()} ({len(concept_ids)})")
    imgui.pop_font()
    imgui.dummy(ImVec2(0.0, 3.0))

    avail_x = (
        col_w if col_w is not None else max(120.0, imgui.get_content_region_avail().x)
    )
    used_x = 0.0
    gap = 7.0
    pad_x = 11.0

    imgui.push_style_var(imgui.StyleVar_.frame_rounding, 12.0)
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ImVec2(pad_x, 5.0))

    for idx, concept_id in enumerate(concept_ids):
        card = cards.get(concept_id)
        title = card.title if card is not None else humanize_slug(concept_id)
        chip_text = f"{title} · part" if concept_id in composed_set else title
        btn_w = imgui.calc_text_size(chip_text).x + pad_x * 2.0

        if idx > 0 and used_x + gap + btn_w <= avail_x:
            imgui.same_line(0.0, gap)
            used_x += gap + btn_w
        else:
            if col_x is not None:
                imgui.set_cursor_pos_x(col_x)
            used_x = btn_w

        if concept_id == active_id:
            base_col = palette.accent
            hover_col = palette.accent_hover
            txt_col = palette.on_accent_text
            bd_col = palette.accent
        elif card is not None and card.is_external:
            base_col = palette.amber_soft
            hover_col = palette.surface_alt_bg
            txt_col = palette.amber
            bd_col = palette.amber
        elif card is not None and card.foundational:
            base_col = palette.green_soft
            hover_col = palette.surface_alt_bg
            txt_col = palette.green
            bd_col = palette.green
        else:
            base_col = palette.surface_bg
            hover_col = palette.surface_alt_bg
            txt_col = palette.text_primary
            bd_col = palette.border

        imgui.push_style_color(imgui.Col_.button, base_col)
        imgui.push_style_color(imgui.Col_.button_hovered, hover_col)
        imgui.push_style_color(imgui.Col_.button_active, hover_col)
        imgui.push_style_color(imgui.Col_.text, txt_col)
        imgui.push_style_color(imgui.Col_.border, bd_col)
        if imgui.button(f"{chip_text}##chip_{label}_{idx}_{concept_id}"):
            on_click_card(concept_id)
        imgui.pop_style_color(5)

        if imgui.is_item_hovered() and card is not None:
            imgui.begin_tooltip()
            imgui.push_text_wrap_pos(320.0)
            imgui.text_unformatted(card.title)
            imgui.text_disabled(
                f"status: {card.status.value}  |  role: {card.role or '-'}"
            )
            if card.description:
                imgui.spacing()
                imgui.text_wrapped(card.description)
            imgui.pop_text_wrap_pos()
            imgui.end_tooltip()

    imgui.pop_style_var(2)
    imgui.dummy(ImVec2(0.0, 10.0))


def _render_editorial_heading(
    block: HeadingBlock,
    col_x: float,
    col_w: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    lesson_size: float,
    is_first: bool,
) -> None:
    if block.level <= 2:
        top_gap = 6.0 if is_first else 26.0
        font_sz = lesson_size * (1.42 if block.level == 1 else 1.28)
        col = palette.heading_text
        draw_rule = True
        bot_gap = 10.0
    elif block.level == 3:
        top_gap = 4.0 if is_first else 20.0
        font_sz = lesson_size * 1.12
        col = palette.heading_text
        draw_rule = False
        bot_gap = 6.0
    else:
        top_gap = 4.0 if is_first else 14.0
        font_sz = lesson_size * 1.02
        col = palette.text_secondary
        draw_rule = False
        bot_gap = 4.0

    imgui.dummy(ImVec2(0.0, top_gap))
    imgui.set_cursor_pos_x(col_x)
    imgui.push_font(heading_font, font_sz)
    imgui.push_style_color(imgui.Col_.text, col)
    imgui.push_text_wrap_pos(col_x + col_w)
    imgui.text_wrapped(block.text)
    imgui.pop_text_wrap_pos()
    imgui.pop_style_color()
    imgui.pop_font()

    if draw_rule:
        imgui.dummy(ImVec2(0.0, 4.0))
        imgui.set_cursor_pos_x(col_x)
        p = imgui.get_cursor_screen_pos()
        imgui.get_window_draw_list().add_line(
            p,
            ImVec2(p.x + col_w, p.y),
            col32(palette.border_subtle),
            1.0,
        )
        imgui.dummy(ImVec2(col_w, 1.0))

    imgui.dummy(ImVec2(0.0, bot_gap))


def _render_block_list(
    blocks: list[LessonBlock],
    card: ConceptCard,
    state: AppState,
    col_x: float,
    col_w: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    body_font: imgui.ImFont | None,
    code_font: imgui.ImFont | None,
    key_prefix: str,
) -> None:
    ui_size = state.ui_font_size
    lesson_size = state.lesson_font_size
    code_size = max(12.0, lesson_size * state.code_font_scale)

    for idx, block in enumerate(blocks):
        b_key = f"{key_prefix}_{idx}"
        is_first = idx == 0

        if isinstance(block, HeadingBlock):
            _render_editorial_heading(
                block, col_x, col_w, palette, heading_font, lesson_size, is_first
            )

        elif isinstance(block, MarkdownBlock):
            imgui.push_style_var(imgui.StyleVar_.item_spacing, ImVec2(8.0, 5.0))
            # Omit push_text_wrap_pos so imgui_md wraps inline spans against the child column width.
            imgui_md.render(block.markdown)
            imgui.pop_style_var()
            imgui.dummy(ImVec2(0.0, 10.0))

        elif isinstance(block, CalloutBlock):
            imgui.dummy(ImVec2(0.0, 4.0))
            imgui.set_cursor_pos_x(col_x)
            render_callout_block(
                block,
                col_w,
                palette,
                heading_font,
                ui_size,
                block_key=b_key,
            )
            imgui.dummy(ImVec2(0.0, 14.0))

        elif isinstance(block, CodeBlock):
            imgui.dummy(ImVec2(0.0, 4.0))
            imgui.set_cursor_pos_x(col_x)
            render_code_block(
                block,
                b_key,
                col_w,
                palette,
                heading_font,
                code_font,
                ui_size,
                code_size,
            )
            imgui.dummy(ImVec2(0.0, 14.0))

        elif isinstance(block, MathBlock):
            imgui.dummy(ImVec2(0.0, 4.0))
            imgui.set_cursor_pos_x(col_x)
            render_math_block(block, col_w, palette, body_font, lesson_size)
            imgui.dummy(ImVec2(0.0, 14.0))

        elif isinstance(block, DiagramBlock):
            imgui.dummy(ImVec2(0.0, 6.0))
            imgui.set_cursor_pos_x(col_x)
            render_diagram_widget(
                block.spec,
                f"{b_key}_{block.source_id}",
                col_w,
                palette,
                heading_font,
                body_font,
                ui_size,
                lesson_size,
            )
            imgui.dummy(ImVec2(0.0, 16.0))

        elif isinstance(block, WidgetRefBlock):
            spec = card.widgets.get(block.widget_id)
            imgui.dummy(ImVec2(0.0, 6.0))
            imgui.set_cursor_pos_x(col_x)
            if not isinstance(spec, dict):
                imgui.push_font(heading_font, max(12.0, ui_size * 0.85))
                imgui.text_colored(
                    palette.amber, f"[Missing widget '{block.widget_id}']"
                )
                imgui.pop_font()
            else:
                w_type = str(spec.get("type", "")).strip().lower()
                w_key = f"{card.id}:{block.widget_id}"
                if w_type == "diagram":
                    render_diagram_widget(
                        spec,
                        w_key,
                        col_w,
                        palette,
                        heading_font,
                        body_font,
                        ui_size,
                        lesson_size,
                    )
                elif w_type == "quiz":
                    render_quiz_widget(
                        spec,
                        w_key,
                        col_w,
                        state,
                        palette,
                        heading_font,
                        body_font,
                        ui_size,
                        lesson_size,
                    )
                elif w_type == "stepper":
                    render_stepper_widget(
                        spec,
                        w_key,
                        col_w,
                        state,
                        palette,
                        heading_font,
                        body_font,
                        code_font,
                        ui_size,
                        lesson_size,
                        code_size,
                    )
                else:
                    imgui.text_colored(
                        palette.amber,
                        f"[Unsupported widget type '{w_type}' for '{block.widget_id}']",
                    )
            imgui.dummy(ImVec2(0.0, 16.0))

        elif isinstance(block, SolutionDrawerBlock):
            sol_key = f"{card.id}:{b_key}"
            is_open = state.solution_open.get(sol_key, False)
            imgui.dummy(ImVec2(0.0, 6.0))
            imgui.set_cursor_pos_x(col_x)
            imgui.push_font(heading_font, max(13.0, ui_size * 0.90))
            arrow = "v" if is_open else ">"
            btn_lbl = f"  {arrow}  {'Hide' if is_open else 'Show'} {block.title}##sol_{sol_key}"
            imgui.push_style_color(
                imgui.Col_.button, palette.green_soft if is_open else palette.surface_bg
            )
            imgui.push_style_color(imgui.Col_.button_hovered, palette.surface_alt_bg)
            imgui.push_style_color(
                imgui.Col_.text, palette.green if is_open else palette.heading_text
            )
            imgui.push_style_color(
                imgui.Col_.border, palette.green if is_open else palette.border
            )
            imgui.push_style_var(imgui.StyleVar_.button_text_align, ImVec2(0.0, 0.5))
            if imgui.button(btn_lbl, ImVec2(col_w, max(32.0, ui_size + 14.0))):
                is_open = not is_open
                state.solution_open[sol_key] = is_open
            imgui.pop_style_var()
            imgui.pop_style_color(4)
            imgui.pop_font()

            if is_open and block.blocks:
                imgui.dummy(ImVec2(0.0, 8.0))
                imgui.set_cursor_pos_x(col_x)
                sol_bg = ImVec4(
                    palette.green_soft.x,
                    palette.green_soft.y,
                    palette.green_soft.z,
                    0.55,
                )
                imgui.push_style_color(imgui.Col_.child_bg, sol_bg)
                imgui.push_style_var(imgui.StyleVar_.child_rounding, 6.0)
                imgui.push_style_var(imgui.StyleVar_.window_padding, ImVec2(16.0, 10.0))
                # Disable child scrollbars/wheel so scroll events bubble to ##lesson_reader_scroll.
                if imgui.begin_child(
                    f"##sol_body_{sol_key}",
                    ImVec2(col_w, 0.0),
                    imgui.ChildFlags_.auto_resize_y
                    | imgui.ChildFlags_.always_use_window_padding,
                    imgui.WindowFlags_.no_scrollbar
                    | imgui.WindowFlags_.no_scroll_with_mouse,
                ):
                    inner_w = max(140.0, col_w - 32.0)
                    _render_block_list(
                        block.blocks,
                        card,
                        state,
                        16.0,
                        inner_w,
                        palette,
                        heading_font,
                        body_font,
                        code_font,
                        key_prefix=f"{b_key}_sol",
                    )
                    win_pos = imgui.get_window_pos()
                    drawer_h = max(
                        imgui.get_window_height(),
                        imgui.get_cursor_screen_pos().y - win_pos.y + 10.0,
                    )
                    imgui.get_window_draw_list().add_rect_filled(
                        win_pos,
                        ImVec2(win_pos.x + 3.5, win_pos.y + drawer_h),
                        col32(palette.green),
                        2.0,
                    )
                imgui.end_child()
                imgui.pop_style_var(2)
                imgui.pop_style_color()

            imgui.dummy(ImVec2(0.0, 14.0))


def render_lesson_reader(
    state: AppState,
    on_read_card: Callable[[str], None],
    on_lock_root: Callable[[str], None],
    on_history_step: Callable[[int], None],
    on_step_up_trail: Callable[[], None],
    ui_font: imgui.ImFont | None = None,
    heading_font: imgui.ImFont | None = None,
    body_font: imgui.ImFont | None = None,
    code_font: imgui.ImFont | None = None,
    on_prepare_markdown_font: Callable[[], None] | None = None,
) -> None:
    palette = get_palette(state.theme_mode)
    h_font = heading_font or ui_font
    b_font = body_font or ui_font

    imgui.push_font(ui_font, state.ui_font_size)
    try:
        if state.active_card_id is None or state.active_card_id not in state.cards:
            avail = imgui.get_content_region_avail()
            msg = "Select a concept from File Browser or Prerequisite Tree."
            msg_w = imgui.calc_text_size(msg).x
            imgui.set_cursor_pos_x(max(12.0, (avail.x - msg_w) * 0.5))
            imgui.set_cursor_pos_y(max(12.0, avail.y * 0.42))
            imgui.text_colored(palette.text_muted, msg)
            return

        card = state.cards[state.active_card_id]

        # Top navigation bar
        can_back = state.nav_index > 0
        can_forward = 0 <= state.nav_index < len(state.nav_history) - 1
        can_up = len(state.prereq_trail) > 1

        imgui.begin_disabled(not can_back)
        if imgui.button("< Back"):
            on_history_step(-1)
        imgui.end_disabled()

        imgui.same_line(0.0, 4.0)
        imgui.begin_disabled(not can_forward)
        if imgui.button("Forward >"):
            on_history_step(1)
        imgui.end_disabled()

        imgui.same_line(0.0, 4.0)
        imgui.begin_disabled(not can_up)
        if imgui.button("^ Up"):
            on_step_up_trail()
        imgui.end_disabled()

        is_locked = card.id == state.locked_root_id
        right_label = "Locked Root" if is_locked else "Lock as Tree Root"
        style = imgui.get_style()
        right_w = imgui.calc_text_size(right_label).x + (
            4.0 if is_locked else style.frame_padding.x * 2.0
        )
        prev_right = (
            imgui.get_item_rect_max().x
            - imgui.get_window_pos().x
            + imgui.get_scroll_x()
        )
        target_x = imgui.get_window_width() - right_w - style.window_padding.x
        if target_x > prev_right + 12.0:
            imgui.same_line(target_x)
        else:
            imgui.same_line(0.0, 12.0)

        if not is_locked:
            imgui.push_style_color(imgui.Col_.button, palette.amber_soft)
            imgui.push_style_color(imgui.Col_.button_hovered, palette.surface_alt_bg)
            imgui.push_style_color(imgui.Col_.text, palette.amber)
            imgui.push_style_color(imgui.Col_.border, palette.amber)
            if imgui.button("Lock as Tree Root"):
                on_lock_root(card.id)
            imgui.pop_style_color(4)
        else:
            imgui.text_colored(palette.amber, "Locked Root")

        if state.prereq_trail:
            trail_avail = max(120.0, imgui.get_content_region_avail().x)
            trail_x = 0.0
            for idx, trail_id in enumerate(state.prereq_trail):
                trail_card = state.cards.get(trail_id)
                title = (
                    trail_card.title
                    if trail_card is not None
                    else humanize_slug(trail_id)
                )
                sep_w = 18.0 if idx > 0 else 0.0
                btn_w = imgui.calc_text_size(title).x + 10.0
                if idx > 0:
                    if trail_x + sep_w + btn_w <= trail_avail:
                        imgui.same_line(0.0, 4.0)
                        imgui.text_colored(palette.text_muted, ">")
                        imgui.same_line(0.0, 4.0)
                        trail_x += sep_w + btn_w
                    else:
                        trail_x = btn_w
                else:
                    trail_x = btn_w

                is_tail = idx == len(state.prereq_trail) - 1
                if is_tail:
                    imgui.text_colored(palette.accent, title)
                elif imgui.small_button(f"{title}##trail_{idx}_{trail_id}"):
                    on_read_card(trail_id)

        imgui.separator()

        # Editorial paper scroll canvas
        imgui.push_style_color(imgui.Col_.child_bg, palette.paper_bg)
        imgui.begin_child("##lesson_reader_scroll", ImVec2(0.0, 0.0))
        if state.reader_scroll_to_top:
            imgui.set_scroll_y(0.0)
            state.reader_scroll_to_top = False

        if on_prepare_markdown_font is not None:
            on_prepare_markdown_font()

        scroll_avail_w = imgui.get_content_region_avail().x
        col_w = max(280.0, min(scroll_avail_w - 48.0, state.lesson_max_width))
        outer_col_x = max(20.0, (scroll_avail_w - col_w) * 0.5)

        imgui.set_cursor_pos_x(outer_col_x)
        imgui.push_style_var(imgui.StyleVar_.window_padding, ImVec2(0.0, 0.0))
        # Disable child scrollbars/wheel so scroll events bubble to ##lesson_reader_scroll.
        imgui.begin_child(
            "##lesson_column",
            ImVec2(col_w, 0.0),
            imgui.ChildFlags_.auto_resize_y,
            imgui.WindowFlags_.no_scrollbar
            | imgui.WindowFlags_.no_scroll_with_mouse
            | imgui.WindowFlags_.no_background,
        )
        col_x = 0.0

        # --- Editorial Lesson Header ---
        imgui.dummy(ImVec2(0.0, 22.0))
        kicker_parts: list[str] = []
        if card.domain:
            kicker_parts.append(card.domain.replace("-", " ").upper())
        if card.depth_tier:
            kicker_parts.append(card.depth_tier.upper())
        if card.role:
            kicker_parts.append(card.role.upper())
        if card.foundational:
            kicker_parts.append("FOUNDATIONAL")

        imgui.set_cursor_pos_x(col_x)
        imgui.push_font(h_font, max(11.5, state.ui_font_size * 0.80))
        if kicker_parts:
            imgui.text_colored(palette.accent, "  ·  ".join(kicker_parts))
            status_lbl = card.status.value.replace("_", " ").upper()
            st_w = imgui.calc_text_size(status_lbl).x
            if col_w > st_w + 180.0:
                imgui.same_line(col_x + col_w - st_w)
                imgui.text_colored(palette.status_color(card.status), status_lbl)
        imgui.pop_font()

        # Big H1 Title
        imgui.dummy(ImVec2(0.0, 4.0))
        imgui.set_cursor_pos_x(col_x)
        imgui.push_font(h_font, state.lesson_font_size * 1.88)
        imgui.push_style_color(imgui.Col_.text, palette.heading_text)
        imgui.push_text_wrap_pos(col_x + col_w)
        imgui.text_wrapped(card.title)
        imgui.pop_text_wrap_pos()
        imgui.pop_style_color()
        imgui.pop_font()

        # Editorial Subtitle (description)
        if card.description:
            imgui.dummy(ImVec2(0.0, 6.0))
            imgui.set_cursor_pos_x(col_x)
            imgui.push_font(b_font, state.lesson_font_size * 1.06)
            imgui.push_style_color(imgui.Col_.text, palette.text_secondary)
            imgui.push_text_wrap_pos(col_x + col_w)
            imgui.text_wrapped(card.description)
            imgui.pop_text_wrap_pos()
            imgui.pop_style_color()
            imgui.pop_font()

        if card.tags:
            imgui.dummy(ImVec2(0.0, 10.0))
            _render_pill_badges(
                card.tags,
                col_x,
                col_w,
                palette.surface_bg,
                palette.text_muted,
                palette.border_subtle,
                prefix="#",
                font=ui_font,
                font_size=max(11.5, state.ui_font_size * 0.78),
            )

        # Clean header rule
        imgui.dummy(ImVec2(0.0, 14.0))
        imgui.set_cursor_pos_x(col_x)
        rule_p = imgui.get_cursor_screen_pos()
        imgui.get_window_draw_list().add_line(
            rule_p,
            ImVec2(rule_p.x + col_w, rule_p.y),
            col32(palette.border),
            1.2,
        )
        imgui.dummy(ImVec2(col_w, 18.0))

        # --- Lesson Body ---
        if card.lesson.strip():
            blocks_key = (state.cards_version, card.id)
            if state.cached_blocks_key != blocks_key:
                state.cached_blocks = parse_lesson_blocks(card.lesson, state.cards)
                state.cached_blocks_key = blocks_key

            _render_block_list(
                state.cached_blocks,
                card,
                state,
                col_x,
                col_w,
                palette,
                h_font,
                b_font,
                code_font,
                key_prefix=card.id,
            )
        elif card.is_external:
            imgui.set_cursor_pos_x(col_x)
            render_callout_block(
                CalloutBlock(
                    kind="warning",
                    title="External Prerequisite Stub",
                    markdown=(
                        "This foundational concept is referenced by cards in this map "
                        "but does not yet have a JSON card on disk. Run `/concept-map` Mode B "
                        "to materialize its card and lesson."
                    ),
                ),
                col_w,
                palette,
                h_font,
                state.ui_font_size,
                block_key=f"external_{card.id}",
            )
        else:
            imgui.set_cursor_pos_x(col_x)
            expected = (
                f"\n\nExpected lesson elements: `{'`, `'.join(card.lesson_tags)}`"
                if card.lesson_tags
                else ""
            )
            render_callout_block(
                CalloutBlock(
                    kind="note",
                    title="Skeleton Card",
                    markdown=f"This card's lesson body is currently empty. Run `/concept-map` Mode B to generate its lesson.{expected}",
                ),
                col_w,
                palette,
                h_font,
                state.ui_font_size,
                block_key=f"skeleton_{card.id}",
            )

        # --- Editorial Footer Navigation ---
        imgui.dummy(ImVec2(0.0, 16.0))
        imgui.set_cursor_pos_x(col_x)
        foot_p = imgui.get_cursor_screen_pos()
        imgui.get_window_draw_list().add_line(
            foot_p,
            ImVec2(foot_p.x + col_w, foot_p.y),
            col32(palette.border),
            1.0,
        )
        imgui.dummy(ImVec2(col_w, 16.0))

        render_concept_chip_row(
            "Prerequisites",
            card.prerequisites,
            state.cards,
            set(card.composed_of),
            state.active_card_id,
            on_read_card,
            palette=palette,
            col_x=col_x,
            col_w=col_w,
            heading_font=h_font,
            ui_size=state.ui_font_size,
        )
        render_concept_chip_row(
            "Related Concepts",
            card.related,
            state.cards,
            set(),
            state.active_card_id,
            on_read_card,
            palette=palette,
            col_x=col_x,
            col_w=col_w,
            heading_font=h_font,
            ui_size=state.ui_font_size,
        )
        render_concept_chip_row(
            "Used By (Dependents)",
            card.used_by,
            state.cards,
            set(),
            state.active_card_id,
            on_read_card,
            palette=palette,
            col_x=col_x,
            col_w=col_w,
            heading_font=h_font,
            ui_size=state.ui_font_size,
        )

        imgui.dummy(ImVec2(col_w, 48.0))
        imgui.end_child()
        imgui.pop_style_var()
        imgui.end_child()
        imgui.pop_style_color()
    finally:
        imgui.pop_font()
