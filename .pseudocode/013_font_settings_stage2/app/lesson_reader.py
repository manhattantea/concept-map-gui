from __future__ import annotations

import re
from collections.abc import Callable

from imgui_bundle import ImVec2, ImVec4, imgui, imgui_md

from app.models import AppState, CardStatus, ConceptCard

WIKILINK_PATTERN = re.compile(r"\[\[([a-z0-9-]+)(?:\|([^\]]+))?\]\]")
CONCEPT_URL_PREFIX = "concept://"


def _humanize_slug(slug: str) -> str:
    parts = [part.capitalize() for part in slug.replace("_", "-").split("-") if part]
    return " ".join(parts) if parts else slug


def preprocess_lesson_markdown(lesson: str, cards: dict[str, ConceptCard]) -> str:
    lines = lesson.splitlines(keepends=True)
    output: list[str] = []
    in_fence = False
    fence_char = ""

    def replace_wikilink(match: re.Match[str]) -> str:
        concept_id = match.group(1)
        explicit_label = match.group(2)
        if explicit_label and explicit_label.strip():
            label = explicit_label.strip()
        elif concept_id in cards:
            label = cards[concept_id].title
        else:
            label = _humanize_slug(concept_id)
        return f"[{label}]({CONCEPT_URL_PREFIX}{concept_id})"

    for line in lines:
        stripped = line.lstrip()
        if not in_fence:
            if stripped.startswith("```"):
                in_fence = True
                fence_char = "```"
                output.append(line)
                continue
            if stripped.startswith("~~~"):
                in_fence = True
                fence_char = "~~~"
                output.append(line)
                continue
            output.append(WIKILINK_PATTERN.sub(replace_wikilink, line))
        else:
            output.append(line)
            if stripped.startswith(fence_char):
                in_fence = False
                fence_char = ""

    return "".join(output)


def _render_inline_badges(items: list[str], color: ImVec4, prefix: str = "") -> None:
    if not items:
        return
    avail_x = imgui.get_content_region_avail().x
    used_x = 0.0
    gap = 6.0
    for idx, text in enumerate(items):
        label = f"{prefix}{text}"
        w = imgui.calc_text_size(label).x + 12.0
        if idx > 0 and used_x + gap + w <= avail_x:
            imgui.same_line(0.0, gap)
            used_x += gap + w
        else:
            used_x = w
        imgui.text_colored(color, f"[{label}]")


def render_concept_chip_row(
    label: str,
    concept_ids: list[str],
    cards: dict[str, ConceptCard],
    composed_set: set[str],
    active_id: str | None,
    on_click_card: Callable[[str], None],
) -> None:
    if not concept_ids:
        return

    imgui.text_disabled(f"{label} ({len(concept_ids)})")

    avail_x = max(120.0, imgui.get_content_region_avail().x)
    used_x = 0.0
    gap = 6.0
    pad_x = 10.0

    imgui.push_style_var(imgui.StyleVar_.frame_rounding, 12.0)
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ImVec2(pad_x, 4.0))

    for idx, concept_id in enumerate(concept_ids):
        card = cards.get(concept_id)
        title = card.title if card is not None else _humanize_slug(concept_id)
        chip_text = f"{title} [part]" if concept_id in composed_set else title
        btn_w = imgui.calc_text_size(chip_text).x + pad_x * 2.0

        if idx > 0 and used_x + gap + btn_w <= avail_x:
            imgui.same_line(0.0, gap)
            used_x += gap + btn_w
        else:
            used_x = btn_w

        if concept_id == active_id:
            base_col = ImVec4(0.18, 0.48, 0.78, 1.0)
            hover_col = ImVec4(0.24, 0.56, 0.88, 1.0)
        elif card is not None and card.is_external:
            base_col = ImVec4(0.42, 0.31, 0.14, 1.0)
            hover_col = ImVec4(0.54, 0.40, 0.18, 1.0)
        elif card is not None and card.foundational:
            base_col = ImVec4(0.15, 0.38, 0.28, 1.0)
            hover_col = ImVec4(0.20, 0.48, 0.36, 1.0)
        else:
            base_col = ImVec4(0.22, 0.25, 0.32, 1.0)
            hover_col = ImVec4(0.30, 0.35, 0.44, 1.0)

        imgui.push_style_color(imgui.Col_.button, base_col)
        imgui.push_style_color(imgui.Col_.button_hovered, hover_col)
        imgui.push_style_color(imgui.Col_.button_active, hover_col)
        if imgui.button(f"{chip_text}##chip_{label}_{idx}_{concept_id}"):
            on_click_card(concept_id)
        imgui.pop_style_color(3)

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
    imgui.spacing()


def render_lesson_reader(
    state: AppState,
    on_read_card: Callable[[str], None],
    on_lock_root: Callable[[str], None],
    on_history_step: Callable[[int], None],
    on_step_up_trail: Callable[[], None],
    ui_font: imgui.ImFont | None = None,
    on_prepare_markdown_font: Callable[[], None] | None = None,
) -> None:
    imgui.push_font(ui_font, state.ui_font_size)
    try:
        if state.active_card_id is None or state.active_card_id not in state.cards:
            avail = imgui.get_content_region_avail()
            msg = "Select a concept from File Browser or Prerequisite Tree."
            msg_w = imgui.calc_text_size(msg).x
            imgui.set_cursor_pos_x(max(12.0, (avail.x - msg_w) * 0.5))
            imgui.set_cursor_pos_y(max(12.0, avail.y * 0.42))
            imgui.text_disabled(msg)
            return

        card = state.cards[state.active_card_id]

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
        right_w = imgui.calc_text_size(right_label).x + (
            16.0 if not is_locked else 10.0
        )
        avail_right = imgui.get_content_region_avail().x
        if avail_right > right_w + 16.0:
            imgui.same_line(imgui.get_window_width() - right_w - 16.0)
        else:
            imgui.same_line(0.0, 12.0)

        if not is_locked:
            imgui.push_style_color(imgui.Col_.button, ImVec4(0.58, 0.42, 0.12, 1.0))
            imgui.push_style_color(
                imgui.Col_.button_hovered, ImVec4(0.70, 0.52, 0.16, 1.0)
            )
            if imgui.button("Lock as Tree Root"):
                on_lock_root(card.id)
            imgui.pop_style_color(2)
        else:
            imgui.text_colored(ImVec4(0.95, 0.78, 0.30, 1.0), "Locked Root")

        if state.prereq_trail:
            trail_avail = max(120.0, imgui.get_content_region_avail().x)
            trail_x = 0.0
            for idx, trail_id in enumerate(state.prereq_trail):
                trail_card = state.cards.get(trail_id)
                title = (
                    trail_card.title
                    if trail_card is not None
                    else _humanize_slug(trail_id)
                )
                sep_w = 18.0 if idx > 0 else 0.0
                btn_w = imgui.calc_text_size(title).x + 10.0
                if idx > 0:
                    if trail_x + sep_w + btn_w <= trail_avail:
                        imgui.same_line(0.0, 4.0)
                        imgui.text_disabled(">")
                        imgui.same_line(0.0, 4.0)
                        trail_x += sep_w + btn_w
                    else:
                        trail_x = btn_w
                else:
                    trail_x = btn_w

                is_tail = idx == len(state.prereq_trail) - 1
                if is_tail:
                    imgui.text_colored(ImVec4(0.45, 0.80, 1.0, 1.0), title)
                elif imgui.small_button(f"{title}##trail_{idx}_{trail_id}"):
                    on_read_card(trail_id)

        imgui.separator()

        imgui.begin_child("##lesson_reader_scroll", ImVec2(0.0, 0.0))
        if state.reader_scroll_to_top:
            imgui.set_scroll_y(0.0)
            state.reader_scroll_to_top = False

        if on_prepare_markdown_font is not None:
            on_prepare_markdown_font()
        imgui_md.render(f"## {card.title}")

        meta_parts: list[tuple[str, ImVec4]] = [
            (
                card.status.value,
                ImVec4(0.38, 0.84, 0.52, 1.0)
                if card.status in (CardStatus.GENERATED, CardStatus.EDITED)
                else ImVec4(0.75, 0.78, 0.84, 1.0),
            ),
        ]
        if card.role:
            meta_parts.append((card.role, ImVec4(0.55, 0.78, 0.98, 1.0)))
        if card.depth_tier:
            meta_parts.append((card.depth_tier, ImVec4(0.78, 0.68, 0.96, 1.0)))
        if card.domain:
            meta_parts.append((card.domain, ImVec4(0.68, 0.72, 0.78, 1.0)))
        if card.foundational:
            meta_parts.append(("foundational", ImVec4(0.32, 0.85, 0.62, 1.0)))

        for idx, (badge_text, badge_col) in enumerate(meta_parts):
            if idx > 0:
                imgui.same_line(0.0, 8.0)
            imgui.text_colored(badge_col, f"[{badge_text}]")

        if card.description:
            imgui.spacing()
            imgui.push_style_color(imgui.Col_.text, ImVec4(0.84, 0.88, 0.94, 1.0))
            imgui.text_wrapped(card.description)
            imgui.pop_style_color()

        if card.tags:
            imgui.spacing()
            _render_inline_badges(card.tags, ImVec4(0.60, 0.74, 0.88, 1.0), prefix="#")
        if card.lesson_tags:
            _render_inline_badges(
                card.lesson_tags, ImVec4(0.76, 0.66, 0.90, 1.0), prefix="lesson:"
            )

        imgui.spacing()
        imgui.separator()
        imgui.spacing()

        if card.lesson.strip():
            md_key = (state.cards_version, card.id)
            if state.cached_md_key != md_key:
                state.cached_md_text = preprocess_lesson_markdown(
                    card.lesson, state.cards
                )
                state.cached_md_key = md_key
            imgui_md.render(state.cached_md_text)
        elif card.is_external:
            imgui.push_style_color(imgui.Col_.text, ImVec4(0.95, 0.74, 0.30, 1.0))
            imgui.text_wrapped(
                "External prerequisite stub: this foundational concept is referenced by cards in this map "
                "but does not yet have a JSON card on disk. Run /concept-map Mode B to materialize its card and lesson."
            )
            imgui.pop_style_color()
        else:
            imgui.text_disabled("status: skeleton — lesson body is currently empty.")
            if card.lesson_tags:
                imgui.text_disabled(
                    "Expected lesson sections: " + ", ".join(card.lesson_tags)
                )

        imgui.spacing()
        imgui.separator()
        imgui.spacing()

        render_concept_chip_row(
            "Prerequisites",
            card.prerequisites,
            state.cards,
            set(card.composed_of),
            state.active_card_id,
            on_read_card,
        )
        render_concept_chip_row(
            "Related Concepts",
            card.related,
            state.cards,
            set(),
            state.active_card_id,
            on_read_card,
        )
        render_concept_chip_row(
            "Used By (Dependents)",
            card.used_by,
            state.cards,
            set(),
            state.active_card_id,
            on_read_card,
        )

        imgui.end_child()
    finally:
        imgui.pop_font()
