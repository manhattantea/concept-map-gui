from __future__ import annotations

from collections import deque
import math
from typing import Any

from imgui_bundle import ImVec2, ImVec4, imgui, imgui_md

from app.lesson_blocks import (
    CalloutBlock,
    CodeBlock,
    MathBlock,
    format_latex_display,
    tokenize_code_line,
)
from app.models import AppState
from app.theme import ThemePalette, col32

_code_copy_feedback: dict[str, float] = {}


def _wrap_text(text: str, max_width: float) -> list[str]:
    if not text:
        return []
    max_w = max(40.0, max_width)
    lines: list[str] = []
    for raw_para in text.splitlines():
        words = raw_para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            candidate = f"{cur} {word}"
            if imgui.calc_text_size(candidate).x <= max_w:
                cur = candidate
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def _tone_colors(tone: str, palette: ThemePalette) -> tuple[ImVec4, ImVec4, ImVec4]:
    t = (tone or "default").strip().lower()
    if t in ("primary", "accent", "crimson", "red"):
        return (palette.accent_soft, palette.accent, palette.accent)
    if t in ("highlight", "green", "success", "sorted", "found"):
        return (palette.green_soft, palette.green, palette.green)
    if t in ("blue", "info", "active", "compare"):
        return (palette.blue_soft, palette.blue, palette.blue)
    if t in ("warning", "amber", "swap", "pivot"):
        return (palette.amber_soft, palette.amber, palette.amber)
    if t in ("purple", "special"):
        return (palette.purple_soft, palette.purple, palette.purple)
    if t in ("muted", "dim", "visited"):
        return (palette.surface_alt_bg, palette.border, palette.text_muted)
    return (palette.paper_bg, palette.border, palette.heading_text)


def _draw_arrowhead(
    draw_list: imgui.ImDrawList,
    tip: ImVec2,
    dx: float,
    dy: float,
    size: float,
    color: int,
) -> None:
    length = math.hypot(dx, dy)
    if length < 1e-4:
        return
    ux = dx / length
    uy = dy / length
    px = -uy
    py = ux
    base_x = tip.x - ux * size
    base_y = tip.y - uy * size
    wing = size * 0.52
    draw_list.add_triangle_filled(
        tip,
        ImVec2(base_x + px * wing, base_y + py * wing),
        ImVec2(base_x - px * wing, base_y - py * wing),
        color,
    )


def _draw_dashed_line(
    draw_list: imgui.ImDrawList,
    p1: ImVec2,
    p2: ImVec2,
    color: int,
    thickness: float = 1.5,
    dash: float = 6.0,
    gap: float = 4.0,
) -> None:
    dx = p2.x - p1.x
    dy = p2.y - p1.y
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux = dx / dist
    uy = dy / dist
    pos = 0.0
    while pos < dist:
        seg_end = min(dist, pos + dash)
        draw_list.add_line(
            ImVec2(p1.x + ux * pos, p1.y + uy * pos),
            ImVec2(p1.x + ux * seg_end, p1.y + uy * seg_end),
            color,
            thickness,
        )
        pos += dash + gap


def _draw_connector(
    draw_list: imgui.ImDrawList,
    p1: ImVec2,
    p2: ImVec2,
    color: int,
    thickness: float,
    dashed: bool,
    arrow: bool,
    label: str,
    palette: ThemePalette,
    ui_font: imgui.ImFont | None,
    label_size: float,
) -> None:
    if dashed:
        _draw_dashed_line(draw_list, p1, p2, color, thickness)
    else:
        draw_list.add_line(p1, p2, color, thickness)
    if arrow:
        _draw_arrowhead(draw_list, p2, p2.x - p1.x, p2.y - p1.y, 7.5, color)
    if label:
        mx = (p1.x + p2.x) * 0.5
        my = (p1.y + p2.y) * 0.5
        imgui.push_font(ui_font, label_size)
        txt_sz = imgui.calc_text_size(label)
        imgui.pop_font()
        pad_x, pad_y = 6.0, 2.0
        b_min = ImVec2(mx - txt_sz.x * 0.5 - pad_x, my - txt_sz.y * 0.5 - pad_y)
        b_max = ImVec2(mx + txt_sz.x * 0.5 + pad_x, my + txt_sz.y * 0.5 + pad_y)
        draw_list.add_rect_filled(b_min, b_max, col32(palette.paper_bg, 0.96), 4.0)
        draw_list.add_rect(b_min, b_max, col32(palette.border_subtle), 4.0, 1.0)
        draw_list.add_text(
            ui_font or imgui.get_font(),
            label_size,
            ImVec2(mx - txt_sz.x * 0.5, my - txt_sz.y * 0.5),
            col32(palette.text_secondary),
            label,
        )


# <~>
# Renders a styled editorial callout card (walkthrough, note, tip, warning, source) inside a
# dedicated auto-sized child window so imgui_md wraps cleanly inside the padded box without
# overflowing, squeezing inline spans, or colliding with draw-list channel splits.
# <~>
def render_callout_block(
    block: CalloutBlock,
    width: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    ui_size: float,
    block_key: str = "callout",
) -> None:
    # look up cstyle via palette.callout_style(block.kind)
    # use horizontal padding 18.0px and vertical padding 12.0px
    # push child_bg (cstyle.bg) and border (cstyle.border) style colors
    # push child_rounding (6.0), child_border_size (1.0), and window_padding (18.0, 12.0) style vars

    # begin child f"##callout_{block_key}" at size (width, 0.0)
    # set ChildFlags_ auto_resize_y | borders | always_use_window_padding
    # set WindowFlags_ no_scrollbar | no_scroll_with_mouse so wheel scroll bubbles to ##lesson_reader_scroll
    # if child is visible
        # if block.title is non-empty
            # push heading_font at max(11.5, ui_size * 0.82) and text color cstyle.title
            # render uppercase block.title via text_wrapped so long callout titles wrap inside the box
            # pop text color and heading_font
            # if block.markdown is non-empty
                # add 4.0px vertical spacer between title and body
        # if block.markdown is non-empty
            # push item_spacing (8.0, 5.0) and render block.markdown via imgui_md.render without push_text_wrap_pos
            # pop item_spacing style var

        # draw 4.5px-wide left accent strip in cstyle.accent (rounding 2.0) on child draw list
        # compute accent strip bottom y as max of (window pos y + window height) and (cursor screen y + 12.0) so frame 1 height matches
    # end child, then pop 3 style vars and 2 style colors


def render_code_block(
    block: CodeBlock,
    block_key: str,
    width: float,
    palette: ThemePalette,
    ui_font: imgui.ImFont | None,
    code_font: imgui.ImFont | None,
    ui_size: float,
    code_size: float,
) -> None:
    lines = block.code.splitlines() if block.code else [""]
    lang_label = (block.language or "text").upper()
    pad_x = 14.0
    pad_y = 10.0
    header_h = max(28.0, ui_size + 12.0)

    start_x = imgui.get_cursor_pos_x()
    start_screen = imgui.get_cursor_screen_pos()
    draw_list = imgui.get_window_draw_list()

    imgui.push_font(code_font, code_size)
    line_h = imgui.get_text_line_height() * 1.28
    max_line_w = max((imgui.calc_text_size(ln).x for ln in lines), default=0.0)
    imgui.pop_font()

    inner_w = max(120.0, width - pad_x * 2.0)
    needs_hscroll = max_line_w > inner_w + 2.0
    body_h = len(lines) * line_h + pad_y * 2.0 + (14.0 if needs_hscroll else 0.0)
    total_h = header_h + body_h

    # Outer card background & header band
    card_min = start_screen
    card_max = ImVec2(start_screen.x + width, start_screen.y + total_h)
    draw_list.add_rect_filled(card_min, card_max, col32(palette.code_bg), 6.0)
    draw_list.add_rect_filled(
        card_min,
        ImVec2(card_max.x, card_min.y + header_h),
        col32(palette.code_header_bg),
        6.0,
    )
    draw_list.add_line(
        ImVec2(card_min.x, card_min.y + header_h),
        ImVec2(card_max.x, card_min.y + header_h),
        col32(palette.border_subtle),
        1.0,
    )
    draw_list.add_rect(card_min, card_max, col32(palette.border), 6.0, 1.0)

    # Header controls (language pill + Copy button)
    imgui.push_font(ui_font, max(11.0, ui_size * 0.80))
    lbl_y = start_screen.y + (header_h - imgui.get_text_line_height()) * 0.5
    draw_list.add_text(
        ui_font or imgui.get_font(),
        max(11.0, ui_size * 0.80),
        ImVec2(start_screen.x + pad_x, lbl_y),
        col32(palette.text_muted),
        lang_label,
    )

    copied = imgui.get_time() < _code_copy_feedback.get(block_key, 0.0)
    btn_text = "Copied" if copied else "Copy"
    btn_w = imgui.calc_text_size(btn_text).x + 14.0
    btn_h = max(20.0, ui_size * 0.80 + 6.0)
    saved_cursor = imgui.get_cursor_pos()
    imgui.set_cursor_screen_pos(
        ImVec2(
            start_screen.x + width - btn_w - 8.0,
            start_screen.y + (header_h - btn_h) * 0.5,
        )
    )
    if copied:
        imgui.push_style_color(imgui.Col_.text, palette.green)
    if imgui.button(f"{btn_text}##copy_{block_key}", ImVec2(btn_w, btn_h)):
        imgui.set_clipboard_text(block.code)
        _code_copy_feedback[block_key] = imgui.get_time() + 1.5
    if copied:
        imgui.pop_style_color()
    imgui.pop_font()

    # Code body (syntax-highlighted monospace)
    imgui.set_cursor_pos(ImVec2(start_x, saved_cursor.y + header_h))
    child_flags = (
        imgui.WindowFlags_.horizontal_scrollbar
        if needs_hscroll
        else imgui.WindowFlags_.no_scrollbar
    )
    imgui.push_style_var(imgui.StyleVar_.window_padding, ImVec2(pad_x, pad_y))
    imgui.begin_child(
        f"##code_body_{block_key}",
        ImVec2(width, body_h),
        imgui.ChildFlags_.none,
        child_flags | imgui.WindowFlags_.no_scroll_with_mouse,
    )
    imgui.push_font(code_font, code_size)
    syn_map = {
        "plain": palette.syn_plain,
        "keyword": palette.syn_keyword,
        "string": palette.syn_string,
        "comment": palette.syn_comment,
        "number": palette.syn_number,
        "type": palette.syn_type,
        "operator": palette.syn_operator,
    }
    child_dl = imgui.get_window_draw_list()
    code_origin = imgui.get_cursor_screen_pos()
    active_code_font = code_font or imgui.get_font()
    for row_idx, line in enumerate(lines):
        spans = tokenize_code_line(line, block.language)
        pen_x = code_origin.x
        pen_y = code_origin.y + row_idx * line_h
        for span_text, tok_kind in spans:
            if not span_text:
                continue
            child_dl.add_text(
                active_code_font,
                code_size,
                ImVec2(pen_x, pen_y),
                col32(syn_map.get(tok_kind, palette.syn_plain)),
                span_text,
            )
            pen_x += imgui.calc_text_size(span_text).x
    imgui.dummy(ImVec2(max(inner_w, max_line_w), len(lines) * line_h))
    imgui.pop_font()
    imgui.end_child()
    imgui.pop_style_var()


def render_math_block(
    block: MathBlock,
    width: float,
    palette: ThemePalette,
    body_font: imgui.ImFont | None,
    lesson_size: float,
) -> None:
    formatted = format_latex_display(block.latex)
    math_size = lesson_size * 1.08
    pad_y = 14.0
    pad_x = 18.0
    start_screen = imgui.get_cursor_screen_pos()
    draw_list = imgui.get_window_draw_list()

    imgui.push_font(body_font, math_size)
    wrapped = _wrap_text(formatted, width - pad_x * 2.0)
    line_h = imgui.get_text_line_height() * 1.35
    total_h = max(line_h, len(wrapped) * line_h) + pad_y * 2.0
    widths = [imgui.calc_text_size(ln).x for ln in wrapped]
    imgui.pop_font()

    p_min = start_screen
    p_max = ImVec2(start_screen.x + width, start_screen.y + total_h)
    draw_list.add_rect_filled(p_min, p_max, col32(palette.surface_bg), 6.0)
    draw_list.add_rect(p_min, p_max, col32(palette.border_subtle), 6.0, 1.0)

    active_font = body_font or imgui.get_font()
    for idx, (ln, lw) in enumerate(zip(wrapped, widths)):
        tx = start_screen.x + max(pad_x, (width - lw) * 0.5)
        ty = start_screen.y + pad_y + idx * line_h
        draw_list.add_text(
            active_font,
            math_size,
            ImVec2(tx, ty),
            col32(palette.heading_text),
            ln,
        )

    imgui.dummy(ImVec2(width, total_h))


def _compute_diagram_layers(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> list[list[dict[str, Any]]]:
    by_id = {str(n.get("id", f"n{i}")): n for i, n in enumerate(nodes)}
    if any("row" in n for n in nodes):
        row_buckets: dict[int, list[dict[str, Any]]] = {}
        for idx, n in enumerate(nodes):
            r = int(n.get("row", idx))
            row_buckets.setdefault(r, []).append(n)
        result: list[list[dict[str, Any]]] = []
        for r in sorted(row_buckets):
            row_nodes = sorted(row_buckets[r], key=lambda item: int(item.get("col", 0)))
            result.append(row_nodes)
        return result

    indeg: dict[str, int] = {nid: 0 for nid in by_id}
    adj: dict[str, list[str]] = {nid: [] for nid in by_id}
    for e in edges:
        src = str(e.get("from", ""))
        dst = str(e.get("to", ""))
        if src in by_id and dst in by_id and src != dst:
            adj[src].append(dst)
            indeg[dst] += 1

    layer_of: dict[str, int] = {nid: 0 for nid in by_id}
    q: deque[str] = deque(nid for nid, deg in indeg.items() if deg == 0)
    visited: set[str] = set()
    while q:
        cur = q.popleft()
        visited.add(cur)
        for nxt in adj[cur]:
            layer_of[nxt] = max(layer_of[nxt], layer_of[cur] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    for nid in by_id:
        if nid not in visited:
            layer_of[nid] = max(layer_of.values(), default=0)

    buckets: dict[int, list[dict[str, Any]]] = {}
    for n in nodes:
        nid = str(n.get("id", ""))
        buckets.setdefault(layer_of.get(nid, 0), []).append(n)
    return [buckets[k] for k in sorted(buckets)]


def render_diagram_widget(
    spec: dict[str, Any],
    widget_key: str,
    width: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    body_font: imgui.ImFont | None,
    ui_size: float,
    lesson_size: float,
    highlight_nodes: set[str] | None = None,
    visited_nodes: set[str] | None = None,
    highlight_edges: set[tuple[str, str]] | None = None,
    embedded: bool = False,
) -> None:
    raw_nodes = spec.get("nodes")
    nodes = (
        [n for n in raw_nodes if isinstance(n, dict)]
        if isinstance(raw_nodes, list)
        else []
    )
    raw_edges = spec.get("edges")
    edges = (
        [e for e in raw_edges if isinstance(e, dict)]
        if isinstance(raw_edges, list)
        else []
    )
    if not nodes:
        return

    title = str(spec.get("title", "")).strip()
    caption = str(spec.get("caption", "")).strip()
    direction = str(spec.get("direction", "TD")).upper()

    pad_x = 18.0
    pad_top = 14.0 if not title else 36.0
    pad_bottom = 14.0
    inner_w = max(180.0, width - pad_x * 2.0)

    title_size = max(11.5, ui_size * 0.84)
    sub_size = max(11.5, lesson_size * 0.78)
    label_size = max(10.5, ui_size * 0.74)

    layers = _compute_diagram_layers(nodes, edges)
    has_explicit_grid = any("row" in n for n in nodes)

    # Compute node rectangles relative to (0, 0) inside diagram canvas
    node_rects: dict[str, tuple[float, float, float, float]] = {}
    node_wrapped: dict[str, tuple[list[str], list[str]]] = {}

    if direction == "LR" and not has_explicit_grid:
        num_cols = max(1, len(layers))
        col_gap = 28.0
        col_w = max(105.0, (inner_w - col_gap * (num_cols - 1)) / num_cols)
        row_gap = 16.0
        max_col_h = 0.0
        col_heights: list[float] = []
        col_node_heights: list[list[float]] = []

        for col_nodes in layers:
            heights: list[float] = []
            for n in col_nodes:
                nid = str(n.get("id", ""))
                t_txt = str(n.get("title", nid))
                s_txt = str(n.get("subtitle", ""))
                imgui.push_font(heading_font, title_size)
                t_lines = _wrap_text(t_txt, col_w - 18.0)
                t_h = len(t_lines) * imgui.get_text_line_height() * 1.18
                imgui.pop_font()
                imgui.push_font(body_font, sub_size)
                s_lines = _wrap_text(s_txt, col_w - 18.0) if s_txt else []
                s_h = len(s_lines) * imgui.get_text_line_height() * 1.22
                imgui.pop_font()
                node_wrapped[nid] = (t_lines, s_lines)
                h = max(44.0, 18.0 + t_h + (6.0 + s_h if s_lines else 0.0))
                heights.append(h)
            col_node_heights.append(heights)
            total_col_h = sum(heights) + row_gap * max(0, len(heights) - 1)
            col_heights.append(total_col_h)
            max_col_h = max(max_col_h, total_col_h)

        for col_idx, col_nodes in enumerate(layers):
            x0 = pad_x + col_idx * (col_w + col_gap)
            y_cursor = pad_top + (max_col_h - col_heights[col_idx]) * 0.5
            for n, h in zip(col_nodes, col_node_heights[col_idx]):
                nid = str(n.get("id", ""))
                node_rects[nid] = (x0, y_cursor, col_w, h)
                y_cursor += h + row_gap
        canvas_h = pad_top + max_col_h + pad_bottom
    else:
        row_gap = 30.0
        col_gap = 16.0
        y_cursor = pad_top
        total_grid_cols = (
            max(
                (int(n.get("col", 0)) + max(1, int(n.get("span", 1))) for n in nodes),
                default=1,
            )
            if has_explicit_grid
            else 1
        )
        for row_nodes in layers:
            row_count = len(row_nodes)
            boxes_x_w: list[tuple[float, float]] = []
            if has_explicit_grid and total_grid_cols > 1:
                unit_w = (inner_w - col_gap * (total_grid_cols - 1)) / total_grid_cols
                for n in row_nodes:
                    c = max(0, int(n.get("col", 0)))
                    sp = max(1, int(n.get("span", 1)))
                    bx = pad_x + c * (unit_w + col_gap)
                    bw = sp * unit_w + (sp - 1) * col_gap
                    boxes_x_w.append((bx, bw))
            else:
                box_w = min(
                    inner_w,
                    max(
                        120.0, (inner_w - col_gap * (row_count - 1)) / max(1, row_count)
                    ),
                )
                row_total_w = row_count * box_w + max(0, row_count - 1) * col_gap
                row_x0 = pad_x + max(0.0, (inner_w - row_total_w) * 0.5)
                for idx in range(row_count):
                    boxes_x_w.append((row_x0 + idx * (box_w + col_gap), box_w))

            row_h = 46.0
            for n, (_, bw) in zip(row_nodes, boxes_x_w):
                nid = str(n.get("id", ""))
                t_txt = str(n.get("title", nid))
                s_txt = str(n.get("subtitle", ""))
                imgui.push_font(heading_font, title_size)
                t_lines = _wrap_text(t_txt, bw - 20.0)
                t_h = len(t_lines) * imgui.get_text_line_height() * 1.18
                imgui.pop_font()
                imgui.push_font(body_font, sub_size)
                s_lines = _wrap_text(s_txt, bw - 20.0) if s_txt else []
                s_h = len(s_lines) * imgui.get_text_line_height() * 1.22
                imgui.pop_font()
                node_wrapped[nid] = (t_lines, s_lines)
                row_h = max(row_h, 18.0 + t_h + (5.0 + s_h if s_lines else 0.0))

            for n, (bx, bw) in zip(row_nodes, boxes_x_w):
                nid = str(n.get("id", ""))
                node_rects[nid] = (bx, y_cursor, bw, row_h)
            y_cursor += row_h + row_gap

        canvas_h = max(pad_top + 60.0, y_cursor - row_gap + pad_bottom)

    start_screen = imgui.get_cursor_screen_pos()
    draw_list = imgui.get_window_draw_list()

    if not embedded:
        draw_list.add_rect_filled(
            start_screen,
            ImVec2(start_screen.x + width, start_screen.y + canvas_h),
            col32(palette.surface_bg),
            8.0,
        )
        draw_list.add_rect(
            start_screen,
            ImVec2(start_screen.x + width, start_screen.y + canvas_h),
            col32(palette.border),
            8.0,
            1.0,
        )

    if title:
        draw_list.add_text(
            heading_font or imgui.get_font(),
            max(12.0, ui_size * 0.88),
            ImVec2(start_screen.x + pad_x, start_screen.y + 11.0),
            col32(palette.text_muted),
            title.upper(),
        )

    # Draw edges first so nodes sit cleanly on top
    for edge in edges:
        src = str(edge.get("from", ""))
        dst = str(edge.get("to", ""))
        if src not in node_rects or dst not in node_rects:
            continue
        sx, sy, sw, sh = node_rects[src]
        dx, dy, dw, dh = node_rects[dst]
        scx, scy = start_screen.x + sx + sw * 0.5, start_screen.y + sy + sh * 0.5
        dcx, dcy = start_screen.x + dx + dw * 0.5, start_screen.y + dy + dh * 0.5

        is_hl = bool(highlight_edges and (src, dst) in highlight_edges)
        dashed = str(edge.get("style", "solid")).lower() == "dashed"
        e_col = col32(
            palette.accent if is_hl else palette.text_muted, 0.95 if is_hl else 0.78
        )
        thick = 2.4 if is_hl else 1.5

        if abs(scy - dcy) < min(sh, dh) * 0.45:
            # Horizontal edge (same row)
            if dcx >= scx:
                p1 = ImVec2(start_screen.x + sx + sw, scy)
                p2 = ImVec2(start_screen.x + dx - 2.0, dcy)
            else:
                p1 = ImVec2(start_screen.x + sx, scy)
                p2 = ImVec2(start_screen.x + dx + dw + 2.0, dcy)
        elif dcy > scy:
            # Downward edge: align x cleanly if horizontal overlap exists
            overlap_l = max(sx, dx)
            overlap_r = min(sx + sw, dx + dw)
            if overlap_r - overlap_l > 24.0:
                ax = start_screen.x + (overlap_l + overlap_r) * 0.5
                p1 = ImVec2(ax, start_screen.y + sy + sh)
                p2 = ImVec2(ax, start_screen.y + dy - 2.0)
            else:
                p1 = ImVec2(scx, start_screen.y + sy + sh)
                p2 = ImVec2(dcx, start_screen.y + dy - 2.0)
        else:
            p1 = ImVec2(scx, start_screen.y + sy)
            p2 = ImVec2(dcx, start_screen.y + dy + dh + 2.0)

        _draw_connector(
            draw_list,
            p1,
            p2,
            e_col,
            thick,
            dashed,
            True,
            str(edge.get("label", "")).strip(),
            palette,
            heading_font,
            label_size,
        )

    # Draw nodes
    h_font = heading_font or imgui.get_font()
    b_font = body_font or imgui.get_font()
    for n in nodes:
        nid = str(n.get("id", ""))
        if nid not in node_rects:
            continue
        nx, ny, nw, nh = node_rects[nid]
        p_min = ImVec2(start_screen.x + nx, start_screen.y + ny)
        p_max = ImVec2(p_min.x + nw, p_min.y + nh)

        tone = str(n.get("tone", "default"))
        if highlight_nodes and nid in highlight_nodes:
            tone = "primary"
        elif visited_nodes and nid in visited_nodes:
            tone = "highlight"
        fill_col, border_col, title_col = _tone_colors(tone, palette)
        border_w = 2.2 if (highlight_nodes and nid in highlight_nodes) else 1.5

        draw_list.add_rect_filled(p_min, p_max, col32(fill_col), 6.0)
        draw_list.add_rect(p_min, p_max, col32(border_col), 6.0, border_w)

        t_lines, s_lines = node_wrapped.get(nid, ([nid], []))
        imgui.push_font(heading_font, title_size)
        t_lh = imgui.get_text_line_height() * 1.18
        t_widths = [imgui.calc_text_size(ln).x for ln in t_lines]
        imgui.pop_font()

        imgui.push_font(body_font, sub_size)
        s_lh = imgui.get_text_line_height() * 1.22
        s_widths = [imgui.calc_text_size(ln).x for ln in s_lines]
        imgui.pop_font()

        content_h = len(t_lines) * t_lh + (
            5.0 + len(s_lines) * s_lh if s_lines else 0.0
        )
        cur_y = p_min.y + max(7.0, (nh - content_h) * 0.5)

        for ln, lw in zip(t_lines, t_widths):
            draw_list.add_text(
                h_font,
                title_size,
                ImVec2(p_min.x + max(8.0, (nw - lw) * 0.5), cur_y),
                col32(title_col),
                ln,
            )
            cur_y += t_lh
        if s_lines:
            cur_y += 4.0
            for ln, lw in zip(s_lines, s_widths):
                draw_list.add_text(
                    b_font,
                    sub_size,
                    ImVec2(p_min.x + max(8.0, (nw - lw) * 0.5), cur_y),
                    col32(palette.text_secondary),
                    ln,
                )
                cur_y += s_lh

    imgui.dummy(ImVec2(width, canvas_h))

    if caption:
        imgui.dummy(ImVec2(0.0, 4.0))
        imgui.push_font(body_font, max(12.0, lesson_size * 0.84))
        cap_lines = _wrap_text(caption, width - 24.0)
        imgui.push_style_color(imgui.Col_.text, palette.text_muted)
        for ln in cap_lines:
            lw = imgui.calc_text_size(ln).x
            base_x = imgui.get_cursor_pos_x()
            imgui.set_cursor_pos_x(base_x + max(0.0, (width - lw) * 0.5))
            imgui.text_unformatted(ln)
            imgui.set_cursor_pos_x(base_x)
        imgui.pop_style_color()
        imgui.pop_font()


def render_quiz_widget(
    spec: dict[str, Any],
    widget_key: str,
    width: float,
    state: AppState,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    body_font: imgui.ImFont | None,
    ui_size: float,
    lesson_size: float,
) -> None:
    raw_questions = spec.get("questions")
    questions = (
        [q for q in raw_questions if isinstance(q, dict)]
        if isinstance(raw_questions, list)
        else []
    )
    if not questions:
        return

    title = str(spec.get("title", "Check Your Understanding")).strip()
    intro = str(spec.get("intro", "")).strip()

    pad_x = 18.0
    pad_y = 14.0
    start_x = imgui.get_cursor_pos_x()
    start_screen = imgui.get_cursor_screen_pos()
    inner_w = max(160.0, width - pad_x * 2.0)
    draw_list = imgui.get_window_draw_list()

    draw_list.channels_split(2)
    draw_list.channels_set_current(1)

    imgui.begin_group()
    imgui.dummy(ImVec2(width, pad_y))
    imgui.set_cursor_pos_x(start_x + pad_x)

    imgui.push_font(heading_font, max(15.0, lesson_size * 1.05))
    imgui.push_style_color(imgui.Col_.text, palette.heading_text)
    imgui.text_unformatted(title)
    imgui.pop_style_color()
    imgui.pop_font()

    if intro:
        imgui.dummy(ImVec2(0.0, 2.0))
        imgui.set_cursor_pos_x(start_x + pad_x)
        imgui.push_font(body_font, max(13.0, lesson_size * 0.90))
        imgui.push_style_color(imgui.Col_.text, palette.text_muted)
        imgui.push_text_wrap_pos(
            start_screen.x
            + pad_x
            + inner_w
            - imgui.get_window_pos().x
            + imgui.get_scroll_x()
        )
        imgui.text_wrapped(intro)
        imgui.pop_text_wrap_pos()
        imgui.pop_style_color()
        imgui.pop_font()

    answered_count = 0
    correct_count = 0
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

    for q_idx, q in enumerate(questions):
        prompt = str(q.get("prompt", "")).strip()
        raw_opts = q.get("options")
        options = raw_opts if isinstance(raw_opts, list) else []
        answer_idx = int(q.get("answer", 0))
        sel_key = f"{widget_key}:q{q_idx}"
        selected_idx = state.quiz_selections.get(sel_key)

        if selected_idx is not None:
            answered_count += 1
            if selected_idx == answer_idx:
                correct_count += 1

        imgui.dummy(ImVec2(0.0, 10.0))
        imgui.set_cursor_pos_x(start_x + pad_x)
        imgui.push_font(body_font, lesson_size * 0.96)
        imgui.push_style_color(imgui.Col_.text, palette.text_primary)
        imgui.push_text_wrap_pos(
            start_screen.x
            + pad_x
            + inner_w
            - imgui.get_window_pos().x
            + imgui.get_scroll_x()
        )
        imgui.text_wrapped(f"{q_idx + 1}. {prompt}")
        imgui.pop_text_wrap_pos()
        imgui.pop_style_color()
        imgui.pop_font()
        imgui.dummy(ImVec2(0.0, 4.0))

        selected_explain = ""
        for opt_idx, raw_opt in enumerate(options):
            if isinstance(raw_opt, dict):
                opt_label = str(raw_opt.get("label", "")).strip()
                opt_explain = str(raw_opt.get("explain", "")).strip()
            else:
                opt_label = str(raw_opt).strip()
                opt_explain = ""

            if selected_idx == opt_idx:
                selected_explain = opt_explain

            letter = letters[opt_idx] if opt_idx < len(letters) else str(opt_idx + 1)
            opt_font_size = max(13.0, lesson_size * 0.88)
            imgui.push_font(body_font, opt_font_size)
            wrapped_opt = _wrap_text(opt_label, inner_w - 52.0)
            opt_lh = imgui.get_text_line_height() * 1.25
            imgui.pop_font()
            opt_h = max(34.0, len(wrapped_opt) * opt_lh + 14.0)

            imgui.set_cursor_pos_x(start_x + pad_x)
            opt_screen = imgui.get_cursor_screen_pos()
            clicked = imgui.invisible_button(
                f"##quiz_opt_{widget_key}_{q_idx}_{opt_idx}",
                ImVec2(inner_w, opt_h),
            )
            hovered = imgui.is_item_hovered()
            if clicked:
                state.quiz_selections[sel_key] = opt_idx
                selected_idx = opt_idx
                selected_explain = opt_explain

            is_chosen = selected_idx == opt_idx
            is_right_ans = opt_idx == answer_idx

            if is_chosen and is_right_ans:
                bg_col = palette.green_soft
                bd_col = palette.green
                badge_col = palette.green
            elif is_chosen and not is_right_ans:
                bg_col = palette.accent_soft
                bd_col = palette.accent
                badge_col = palette.accent
            elif selected_idx is not None and is_right_ans:
                bg_col = palette.green_soft
                bd_col = ImVec4(palette.green.x, palette.green.y, palette.green.z, 0.55)
                badge_col = palette.green
            else:
                bg_col = palette.surface_alt_bg if hovered else palette.paper_bg
                bd_col = palette.accent if hovered else palette.border
                badge_col = palette.text_muted

            o_min = opt_screen
            o_max = ImVec2(opt_screen.x + inner_w, opt_screen.y + opt_h)
            draw_list.add_rect_filled(o_min, o_max, col32(bg_col), 6.0)
            draw_list.add_rect(
                o_min, o_max, col32(bd_col), 6.0, 1.8 if is_chosen else 1.0
            )

            # Letter badge pill
            badge_str = f"{letter}"
            if is_chosen and is_right_ans:
                badge_str = "OK"
            elif is_chosen and not is_right_ans:
                badge_str = "X"
            draw_list.add_text(
                heading_font or imgui.get_font(),
                max(11.0, ui_size * 0.78),
                ImVec2(o_min.x + 12.0, o_min.y + 8.0),
                col32(badge_col),
                badge_str,
            )

            ty = o_min.y + 7.0
            for ln in wrapped_opt:
                draw_list.add_text(
                    body_font or imgui.get_font(),
                    opt_font_size,
                    ImVec2(o_min.x + 38.0, ty),
                    col32(palette.text_primary),
                    ln,
                )
                ty += opt_lh
            imgui.dummy(ImVec2(0.0, 2.0))

        if selected_idx is not None:
            is_correct = selected_idx == answer_idx
            fb_bg = palette.green_soft if is_correct else palette.accent_soft
            fb_accent = palette.green if is_correct else palette.accent
            prefix = "Correct. " if is_correct else "Not quite. "
            fb_text = (
                f"{prefix}{selected_explain}" if selected_explain else prefix.strip()
            )

            fb_size = max(12.5, lesson_size * 0.86)
            imgui.push_font(body_font, fb_size)
            fb_lines = _wrap_text(fb_text, inner_w - 24.0)
            fb_lh = imgui.get_text_line_height() * 1.25
            imgui.pop_font()
            fb_h = len(fb_lines) * fb_lh + 14.0

            imgui.set_cursor_pos_x(start_x + pad_x)
            fb_pos = imgui.get_cursor_screen_pos()
            draw_list.add_rect_filled(
                fb_pos,
                ImVec2(fb_pos.x + inner_w, fb_pos.y + fb_h),
                col32(fb_bg),
                5.0,
            )
            draw_list.add_rect_filled(
                fb_pos,
                ImVec2(fb_pos.x + 3.5, fb_pos.y + fb_h),
                col32(fb_accent),
                2.0,
            )
            for idx, ln in enumerate(fb_lines):
                draw_list.add_text(
                    body_font or imgui.get_font(),
                    fb_size,
                    ImVec2(fb_pos.x + 12.0, fb_pos.y + 7.0 + idx * fb_lh),
                    col32(palette.text_primary),
                    ln,
                )
            imgui.dummy(ImVec2(inner_w, fb_h))

    # Footer summary + Reset button
    imgui.dummy(ImVec2(0.0, 8.0))
    imgui.set_cursor_pos_x(start_x + pad_x)
    imgui.push_font(heading_font, max(12.0, ui_size * 0.85))
    if answered_count > 0:
        summary_col = (
            palette.green
            if answered_count == len(questions) and correct_count == len(questions)
            else palette.text_secondary
        )
        imgui.text_colored(
            summary_col,
            f"Score: {correct_count} / {len(questions)} correct ({answered_count} answered)",
        )
        imgui.same_line(0.0, 14.0)
        if imgui.small_button(f"Reset Quiz##reset_{widget_key}"):
            for q_idx in range(len(questions)):
                state.quiz_selections.pop(f"{widget_key}:q{q_idx}", None)
    else:
        imgui.text_colored(
            palette.text_muted,
            f"{len(questions)} question{'s' if len(questions) != 1 else ''} — click an option to check.",
        )
    imgui.pop_font()

    imgui.set_cursor_pos_x(start_x)
    imgui.dummy(ImVec2(width, pad_y))
    imgui.end_group()

    rect_min = imgui.get_item_rect_min()
    rect_max = ImVec2(start_screen.x + width, imgui.get_item_rect_max().y)
    draw_list.channels_set_current(0)
    draw_list.add_rect_filled(rect_min, rect_max, col32(palette.surface_bg), 8.0)
    draw_list.add_rect(rect_min, rect_max, col32(palette.border), 8.0, 1.0)
    draw_list.channels_merge()


def _render_stepper_cells(
    spec: dict[str, Any],
    step_data: dict[str, Any],
    inner_w: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    code_font: imgui.ImFont | None,
    ui_size: float,
    code_size: float,
) -> None:
    raw_items = step_data.get("items") or spec.get("items") or []
    items = raw_items if isinstance(raw_items, list) else []
    if not items:
        return

    style_kind = str(spec.get("style", "boxes")).lower()
    raw_states = step_data.get("states")
    states: dict[int, str] = {}
    if isinstance(raw_states, dict):
        for k, v in raw_states.items():
            try:
                states[int(k)] = str(v)
            except ValueError:
                pass
    raw_pointers = step_data.get("pointers")
    pointers = (
        [p for p in raw_pointers if isinstance(p, dict)]
        if isinstance(raw_pointers, list)
        else []
    )
    raw_labels = step_data.get("index_labels") or spec.get("index_labels")
    index_labels = raw_labels if isinstance(raw_labels, list) else None

    top_ptrs = [
        p for p in pointers if str(p.get("position", "bottom")).lower() == "top"
    ]
    bot_ptrs = [
        p for p in pointers if str(p.get("position", "bottom")).lower() != "top"
    ]

    top_pad = 34.0 if top_ptrs else 8.0
    bot_pad = 44.0 if bot_ptrs else 24.0
    n = len(items)
    gap = 6.0 if n <= 12 else 3.0
    cell_w = max(28.0, min(110.0, (inner_w - gap * (n - 1)) / n))
    total_cells_w = n * cell_w + gap * (n - 1)
    offset_x = max(0.0, (inner_w - total_cells_w) * 0.5)

    start_screen = imgui.get_cursor_screen_pos()
    draw_list = imgui.get_window_draw_list()
    h_font = heading_font or imgui.get_font()
    c_font = code_font or imgui.get_font()
    val_size = max(12.0, min(code_size, cell_w * 0.34))
    idx_size = max(10.0, ui_size * 0.72)

    if style_kind == "bars":
        nums: list[float] = []
        for it in items:
            if isinstance(it, (int, float)):
                nums.append(float(it))
            elif isinstance(it, dict) and isinstance(it.get("value"), (int, float)):
                nums.append(float(it["value"]))
            else:
                try:
                    nums.append(float(str(it)))
                except ValueError:
                    nums.append(1.0)
        max_val = max((abs(v) for v in nums), default=1.0) or 1.0
        max_bar_h = 112.0
        base_y = start_screen.y + top_pad + max_bar_h
        body_h = top_pad + max_bar_h + bot_pad

        for idx, (item, num_val) in enumerate(zip(items, nums)):
            x0 = start_screen.x + offset_x + idx * (cell_w + gap)
            bar_h = max(16.0, (abs(num_val) / max_val) * max_bar_h)
            y0 = base_y - bar_h
            tone = states.get(idx, "default")
            fill_c, border_c, text_c = _tone_colors(tone, palette)
            draw_list.add_rect_filled(
                ImVec2(x0, y0), ImVec2(x0 + cell_w, base_y), col32(fill_c), 4.0
            )
            draw_list.add_rect(
                ImVec2(x0, y0), ImVec2(x0 + cell_w, base_y), col32(border_c), 4.0, 1.5
            )
            lbl = (
                str(item.get("label", item.get("value", "")))
                if isinstance(item, dict)
                else str(item)
            )
            imgui.push_font(code_font, val_size)
            lw = imgui.calc_text_size(lbl).x
            imgui.pop_font()
            draw_list.add_text(
                c_font,
                val_size,
                ImVec2(x0 + (cell_w - lw) * 0.5, y0 - val_size - 3.0),
                col32(text_c),
                lbl,
            )
            idx_lbl = (
                str(index_labels[idx])
                if index_labels and idx < len(index_labels)
                else str(idx)
            )
            imgui.push_font(heading_font, idx_size)
            iw = imgui.calc_text_size(idx_lbl).x
            imgui.pop_font()
            draw_list.add_text(
                h_font,
                idx_size,
                ImVec2(x0 + (cell_w - iw) * 0.5, base_y + 4.0),
                col32(palette.text_muted),
                idx_lbl,
            )
        box_top_y = start_screen.y + top_pad
        box_bot_y = base_y
    else:
        box_h = 50.0
        box_top_y = start_screen.y + top_pad
        box_bot_y = box_top_y + box_h
        body_h = top_pad + box_h + bot_pad

        for idx, item in enumerate(items):
            x0 = start_screen.x + offset_x + idx * (cell_w + gap)
            tone = states.get(idx, "default")
            if isinstance(item, dict) and item.get("tone"):
                tone = str(item["tone"])
            fill_c, border_c, text_c = _tone_colors(tone, palette)
            draw_list.add_rect_filled(
                ImVec2(x0, box_top_y),
                ImVec2(x0 + cell_w, box_bot_y),
                col32(fill_c),
                5.0,
            )
            draw_list.add_rect(
                ImVec2(x0, box_top_y),
                ImVec2(x0 + cell_w, box_bot_y),
                col32(border_c),
                5.0,
                1.8 if tone != "default" else 1.2,
            )
            if isinstance(item, dict):
                main_lbl = str(item.get("label", item.get("value", "")))
                sub_lbl = str(item.get("sub", ""))
            else:
                main_lbl = str(item)
                sub_lbl = ""

            imgui.push_font(code_font, val_size)
            mlw = imgui.calc_text_size(main_lbl).x
            mlh = imgui.get_text_line_height()
            imgui.pop_font()
            text_y = box_top_y + (9.0 if sub_lbl else (box_h - mlh) * 0.5)
            draw_list.add_text(
                c_font,
                val_size,
                ImVec2(x0 + max(4.0, (cell_w - mlw) * 0.5), text_y),
                col32(text_c),
                main_lbl,
            )
            if sub_lbl:
                s_sz = max(10.0, idx_size)
                imgui.push_font(heading_font, s_sz)
                slw = imgui.calc_text_size(sub_lbl).x
                imgui.pop_font()
                draw_list.add_text(
                    h_font,
                    s_sz,
                    ImVec2(x0 + max(4.0, (cell_w - slw) * 0.5), box_top_y + 28.0),
                    col32(palette.text_muted),
                    sub_lbl,
                )

            idx_lbl = (
                str(index_labels[idx])
                if index_labels and idx < len(index_labels)
                else str(idx)
            )
            imgui.push_font(heading_font, idx_size)
            iw = imgui.calc_text_size(idx_lbl).x
            imgui.pop_font()
            draw_list.add_text(
                h_font,
                idx_size,
                ImVec2(x0 + (cell_w - iw) * 0.5, box_bot_y + 4.0),
                col32(palette.text_muted),
                idx_lbl,
            )

    # Render named pointers above/below target cells
    ptr_size = max(11.0, ui_size * 0.78)
    for ptr in pointers:
        try:
            p_idx = int(ptr.get("index", 0))
        except (TypeError, ValueError):
            continue
        p_idx = max(0, min(n - 1, p_idx))
        p_lbl = str(ptr.get("label", "")).strip()
        p_tone = str(ptr.get("tone", "accent"))
        _, p_col, _ = _tone_colors(p_tone, palette)
        cx = start_screen.x + offset_x + p_idx * (cell_w + gap) + cell_w * 0.5
        imgui.push_font(heading_font, ptr_size)
        plw = imgui.calc_text_size(p_lbl).x
        plh = imgui.get_text_line_height()
        imgui.pop_font()
        if str(ptr.get("position", "bottom")).lower() == "top":
            tip = ImVec2(cx, box_top_y - 3.0)
            tail = ImVec2(cx, box_top_y - 16.0)
            draw_list.add_line(tail, tip, col32(p_col), 1.8)
            _draw_arrowhead(draw_list, tip, 0.0, 1.0, 6.0, col32(p_col))
            if p_lbl:
                draw_list.add_text(
                    h_font,
                    ptr_size,
                    ImVec2(cx - plw * 0.5, tail.y - plh - 2.0),
                    col32(p_col),
                    p_lbl,
                )
        else:
            tip = ImVec2(cx, box_bot_y + 18.0)
            tail = ImVec2(cx, box_bot_y + 30.0)
            draw_list.add_line(tail, tip, col32(p_col), 1.8)
            _draw_arrowhead(draw_list, tip, 0.0, -1.0, 6.0, col32(p_col))
            if p_lbl:
                draw_list.add_text(
                    h_font,
                    ptr_size,
                    ImVec2(cx - plw * 0.5, tail.y + 1.0),
                    col32(p_col),
                    p_lbl,
                )

    imgui.dummy(ImVec2(inner_w, body_h))


def _render_stepper_trace(
    step_data: dict[str, Any],
    prev_step_data: dict[str, Any] | None,
    inner_w: float,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    code_font: imgui.ImFont | None,
    ui_size: float,
    code_size: float,
) -> None:
    action = str(step_data.get("action", "")).strip()
    state_map = step_data.get("state")
    if not isinstance(state_map, dict):
        state_map = {}
    prev_map = (
        prev_step_data.get("state")
        if isinstance(prev_step_data, dict)
        and isinstance(prev_step_data.get("state"), dict)
        else {}
    )
    explicit_changed = (
        set(step_data.get("changed", []))
        if isinstance(step_data.get("changed"), list)
        else set()
    )

    draw_list = imgui.get_window_draw_list()
    if action:
        pos = imgui.get_cursor_screen_pos()
        act_h = max(30.0, code_size + 14.0)
        draw_list.add_rect_filled(
            pos, ImVec2(pos.x + inner_w, pos.y + act_h), col32(palette.code_bg), 5.0
        )
        draw_list.add_rect_filled(
            pos, ImVec2(pos.x + 3.5, pos.y + act_h), col32(palette.accent), 2.0
        )
        draw_list.add_text(
            code_font or imgui.get_font(),
            code_size,
            ImVec2(pos.x + 12.0, pos.y + (act_h - code_size) * 0.5),
            col32(palette.heading_text),
            action,
        )
        imgui.dummy(ImVec2(inner_w, act_h + 6.0))

    if not state_map:
        return

    row_h = max(28.0, code_size + 12.0)
    key_col_w = min(200.0, inner_w * 0.36)
    pos = imgui.get_cursor_screen_pos()
    total_h = len(state_map) * row_h

    draw_list.add_rect_filled(
        pos, ImVec2(pos.x + inner_w, pos.y + total_h), col32(palette.paper_bg), 5.0
    )
    for idx, (k, v) in enumerate(state_map.items()):
        ry0 = pos.y + idx * row_h
        ry1 = ry0 + row_h
        changed = (k in explicit_changed) or (
            prev_step_data is not None and prev_map.get(k) != v
        )
        if changed:
            draw_list.add_rect_filled(
                ImVec2(pos.x + 1.0, ry0 + 1.0),
                ImVec2(pos.x + inner_w - 1.0, ry1 - 1.0),
                col32(palette.amber_soft),
                3.0,
            )
        elif idx % 2 == 1:
            draw_list.add_rect_filled(
                ImVec2(pos.x + 1.0, ry0),
                ImVec2(pos.x + inner_w - 1.0, ry1),
                col32(palette.surface_bg, 0.7),
                0.0,
            )
        if idx > 0:
            draw_list.add_line(
                ImVec2(pos.x, ry0),
                ImVec2(pos.x + inner_w, ry0),
                col32(palette.border_subtle),
                1.0,
            )

        draw_list.add_text(
            heading_font or imgui.get_font(),
            max(12.0, ui_size * 0.86),
            ImVec2(pos.x + 12.0, ry0 + (row_h - ui_size * 0.86) * 0.5),
            col32(palette.text_muted),
            str(k),
        )
        draw_list.add_text(
            code_font or imgui.get_font(),
            code_size,
            ImVec2(pos.x + key_col_w + 8.0, ry0 + (row_h - code_size) * 0.5),
            col32(palette.amber if changed else palette.text_primary),
            str(v),
        )

    draw_list.add_rect(
        pos, ImVec2(pos.x + inner_w, pos.y + total_h), col32(palette.border), 5.0, 1.0
    )
    imgui.dummy(ImVec2(inner_w, total_h))


def render_stepper_widget(
    spec: dict[str, Any],
    widget_key: str,
    width: float,
    state: AppState,
    palette: ThemePalette,
    heading_font: imgui.ImFont | None,
    body_font: imgui.ImFont | None,
    code_font: imgui.ImFont | None,
    ui_size: float,
    lesson_size: float,
    code_size: float,
) -> None:
    raw_steps = spec.get("steps")
    steps = (
        [s for s in raw_steps if isinstance(s, dict)]
        if isinstance(raw_steps, list)
        else []
    )
    if not steps:
        return

    title = str(spec.get("title", "Interactive Walkthrough")).strip()
    mode = str(spec.get("mode", "cells")).strip().lower()
    interval = float(spec.get("interval", 1.35))

    st = state.stepper_states.setdefault(
        widget_key, {"step": 0, "playing": False, "last_tick": 0.0}
    )
    cur_idx = max(0, min(len(steps) - 1, int(st.get("step", 0))))
    st["step"] = cur_idx

    now = imgui.get_time()
    if st.get("playing", False):
        if now - float(st.get("last_tick", 0.0)) >= max(0.35, interval):
            if cur_idx < len(steps) - 1:
                cur_idx += 1
                st["step"] = cur_idx
                st["last_tick"] = now
            else:
                st["playing"] = False

    step_data = steps[cur_idx]
    prev_step = steps[cur_idx - 1] if cur_idx > 0 else None

    pad_x = 18.0
    pad_y = 14.0
    start_x = imgui.get_cursor_pos_x()
    start_screen = imgui.get_cursor_screen_pos()
    inner_w = max(160.0, width - pad_x * 2.0)
    draw_list = imgui.get_window_draw_list()

    draw_list.channels_split(2)
    draw_list.channels_set_current(1)

    imgui.begin_group()
    imgui.dummy(ImVec2(width, pad_y))
    imgui.set_cursor_pos_x(start_x + pad_x)

    # Header row: title + step counter
    imgui.push_font(heading_font, max(13.0, ui_size * 0.92))
    imgui.push_style_color(imgui.Col_.text, palette.heading_text)
    imgui.text_unformatted(title)
    imgui.pop_style_color()

    counter_txt = f"Step {cur_idx + 1} / {len(steps)}"
    counter_w = imgui.calc_text_size(counter_txt).x
    imgui.same_line(start_x + pad_x + max(120.0, inner_w - counter_w))
    imgui.text_colored(palette.accent, counter_txt)
    imgui.pop_font()

    # Playback toolbar
    imgui.dummy(ImVec2(0.0, 4.0))
    imgui.set_cursor_pos_x(start_x + pad_x)
    imgui.push_font(heading_font, max(12.0, ui_size * 0.84))
    if imgui.small_button(f"Reset##st_rst_{widget_key}"):
        st["step"] = 0
        st["playing"] = False
        cur_idx = 0
        step_data = steps[0]
        prev_step = None

    imgui.same_line(0.0, 5.0)
    imgui.begin_disabled(cur_idx <= 0)
    if imgui.small_button(f"< Prev##st_prev_{widget_key}"):
        st["step"] = max(0, cur_idx - 1)
        st["playing"] = False
    imgui.end_disabled()

    imgui.same_line(0.0, 5.0)
    # <~>
    # Snapshots the stepper playing flag before drawing the Play/Pause toggle button so
    # clicking it never mismatches the 2 pushed and popped ImGui style colors.
    # <~>
    # capture was_playing = bool(st.get("playing", False)) before rendering the toggle button
    # pick label "Pause" if was_playing else "Play"
    # if was_playing
        # push 2 style colors: button (palette.accent) and text (palette.on_accent_text)
    # render small_button f"{play_lbl}##st_play_{widget_key}"
        # if clicked and not was_playing and cur_idx >= len(steps) - 1, reset st["step"] to 0
        # toggle st["playing"] to not was_playing and update st["last_tick"] to now
    # if was_playing
        # pop 2 style colors matching the pre-click push count

    imgui.same_line(0.0, 5.0)
    imgui.begin_disabled(cur_idx >= len(steps) - 1)
    if imgui.small_button(f"Next >##st_next_{widget_key}"):
        st["step"] = min(len(steps) - 1, cur_idx + 1)
        st["playing"] = False
    imgui.end_disabled()

    # Clickable step pills
    if len(steps) <= 12:
        imgui.same_line(0.0, 12.0)
        for s_idx in range(len(steps)):
            if s_idx > 0:
                imgui.same_line(0.0, 3.0)
            is_cur = s_idx == st["step"]
            if is_cur:
                imgui.push_style_color(imgui.Col_.button, palette.accent)
                imgui.push_style_color(imgui.Col_.text, palette.on_accent_text)
            if imgui.small_button(f"{s_idx + 1}##st_dot_{widget_key}_{s_idx}"):
                st["step"] = s_idx
                st["playing"] = False
            if is_cur:
                imgui.pop_style_color(2)
    imgui.pop_font()

    cur_idx = st["step"]
    step_data = steps[cur_idx]
    prev_step = steps[cur_idx - 1] if cur_idx > 0 else None

    # Visual stage
    imgui.dummy(ImVec2(0.0, 10.0))
    imgui.set_cursor_pos_x(start_x + pad_x)
    if mode == "trace":
        _render_stepper_trace(
            step_data,
            prev_step,
            inner_w,
            palette,
            heading_font,
            code_font,
            ui_size,
            code_size,
        )
    elif mode == "graph":
        hl_nodes = (
            {str(x) for x in step_data.get("active_nodes", [])}
            if isinstance(step_data.get("active_nodes"), list)
            else set()
        )
        vis_nodes = (
            {str(x) for x in step_data.get("visited_nodes", [])}
            if isinstance(step_data.get("visited_nodes"), list)
            else set()
        )
        hl_edges: set[tuple[str, str]] = set()
        if isinstance(step_data.get("active_edges"), list):
            for e in step_data["active_edges"]:
                if isinstance(e, list) and len(e) == 2:
                    hl_edges.add((str(e[0]), str(e[1])))
                elif isinstance(e, dict):
                    hl_edges.add((str(e.get("from", "")), str(e.get("to", ""))))
        render_diagram_widget(
            spec,
            widget_key,
            inner_w,
            palette,
            heading_font,
            body_font,
            ui_size,
            lesson_size,
            highlight_nodes=hl_nodes,
            visited_nodes=vis_nodes,
            highlight_edges=hl_edges,
            embedded=True,
        )
    else:
        _render_stepper_cells(
            spec,
            step_data,
            inner_w,
            palette,
            heading_font,
            code_font,
            ui_size,
            code_size,
        )

    # Per-step explanation note
    step_label = str(step_data.get("label", "")).strip()
    note = str(step_data.get("note", "")).strip()
    if step_label or note:
        imgui.dummy(ImVec2(0.0, 8.0))
        imgui.set_cursor_pos_x(start_x + pad_x)
        note_text = (
            f"{step_label}: {note}" if (step_label and note) else (step_label or note)
        )
        note_size = max(13.0, lesson_size * 0.90)
        imgui.push_font(body_font, note_size)
        note_lines = _wrap_text(note_text, inner_w - 22.0)
        note_lh = imgui.get_text_line_height() * 1.28
        imgui.pop_font()
        note_h = len(note_lines) * note_lh + 14.0
        n_pos = imgui.get_cursor_screen_pos()
        draw_list.add_rect_filled(
            n_pos,
            ImVec2(n_pos.x + inner_w, n_pos.y + note_h),
            col32(palette.paper_bg),
            5.0,
        )
        draw_list.add_rect_filled(
            n_pos,
            ImVec2(n_pos.x + 3.5, n_pos.y + note_h),
            col32(palette.accent),
            2.0,
        )
        for idx, ln in enumerate(note_lines):
            draw_list.add_text(
                body_font or imgui.get_font(),
                note_size,
                ImVec2(n_pos.x + 12.0, n_pos.y + 7.0 + idx * note_lh),
                col32(palette.text_primary),
                ln,
            )
        imgui.dummy(ImVec2(inner_w, note_h))

    imgui.set_cursor_pos_x(start_x)
    imgui.dummy(ImVec2(width, pad_y))
    imgui.end_group()

    rect_min = imgui.get_item_rect_min()
    rect_max = ImVec2(start_screen.x + width, imgui.get_item_rect_max().y)
    draw_list.channels_set_current(0)
    draw_list.add_rect_filled(rect_min, rect_max, col32(palette.surface_bg), 8.0)
    draw_list.add_rect(rect_min, rect_max, col32(palette.border), 8.0, 1.0)
    draw_list.channels_merge()
