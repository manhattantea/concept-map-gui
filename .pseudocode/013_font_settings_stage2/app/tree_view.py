from __future__ import annotations

from collections import deque
from collections.abc import Callable
import math

from imgui_bundle import ImVec2, ImVec4, imgui

from app.models import (
    AppState,
    PrereqTreeGraph,
    TreeDirection,
    TreeStyle,
)
from app.prereq_tree import NODE_HEIGHT, NODE_WIDTH, RADIAL_RING_STEP

MIN_ZOOM = 0.35
MAX_ZOOM = 2.25

STYLE_OPTIONS: tuple[tuple[str, TreeStyle], ...] = (
    ("Layered Tree", TreeStyle.LAYERED_TREE),
    ("Radial Rings", TreeStyle.RADIAL_RINGS),
    ("Outline Tree", TreeStyle.OUTLINE_TREE),
)

_context_menu_node_id: str | None = None
_copy_feedback_text: str = ""
_copy_feedback_until: float = 0.0


def collect_tree_nodes_root_to_leaf(graph: PrereqTreeGraph) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for layer in graph.layers:
        for node_id in layer:
            if node_id not in seen and node_id in graph.nodes:
                seen.add(node_id)
                ordered.append(node_id)
    for node_id in sorted(graph.nodes):
        if node_id not in seen:
            seen.add(node_id)
            ordered.append(node_id)
    return ordered


def _node_filename(state: AppState, node_id: str) -> str:
    card = state.cards.get(node_id)
    if card is not None and card.file_path is not None:
        return card.file_path.name
    return f"{node_id}.json"


def _node_full_path(state: AppState, node_id: str) -> str:
    card = state.cards.get(node_id)
    if card is not None and card.file_path is not None:
        return str(card.file_path)
    return f"{node_id}.json"


def format_tree_lesson_prompt(state: AppState, graph: PrereqTreeGraph) -> str:
    ordered_ids = collect_tree_nodes_root_to_leaf(graph)
    if not ordered_ids:
        return ""
    root_file = _node_filename(state, ordered_ids[0])
    descendant_files = [_node_filename(state, nid) for nid in ordered_ids[1:]]
    lines = [
        f"/design-index /personal-prose /concept-map /teach write lesson files for the root {root_file} and for the following leaves, ignore any already completed files.",
        "Each file should cover the topic sufficiently so that it fully teaches the concept where you can simply explain it and work/replicate it by hand",
    ]
    if descendant_files:
        lines.append("")
        lines.extend(f"- {name}" for name in descendant_files)
    return "\n".join(lines)


def format_tree_file_list(
    state: AppState,
    graph: PrereqTreeGraph,
    full_paths: bool = False,
) -> str:
    ordered_ids = collect_tree_nodes_root_to_leaf(graph)
    formatter = _node_full_path if full_paths else _node_filename
    return "\n".join(formatter(state, nid) for nid in ordered_ids)


def _col32(r: float, g: float, b: float, a: float = 1.0) -> int:
    return imgui.color_convert_float4_to_u32(ImVec4(r, g, b, a))


def world_to_screen(
    world_x: float,
    world_y: float,
    canvas_origin: ImVec2,
    canvas_size: ImVec2,
    state: AppState,
) -> ImVec2:
    anchor_x = canvas_origin.x + canvas_size.x * 0.5 + state.canvas_pan_x
    anchor_y = canvas_origin.y + canvas_size.y * 0.5 + state.canvas_pan_y
    return ImVec2(
        anchor_x + world_x * state.canvas_zoom,
        anchor_y + world_y * state.canvas_zoom,
    )


def compute_active_highlight_paths(
    graph: PrereqTreeGraph,
    active_card_id: str | None,
) -> tuple[set[str], set[tuple[str, str]]]:
    if active_card_id is None or active_card_id not in graph.nodes:
        return set(), set()

    highlighted_nodes: set[str] = {active_card_id}
    highlighted_edges: set[tuple[str, str]] = set()
    queue: deque[str] = deque([active_card_id])

    while queue:
        current = queue.popleft()
        if current == graph.root_id:
            continue
        layout = graph.nodes.get(current)
        if layout is None:
            continue
        for parent_id in layout.parent_ids:
            if parent_id not in graph.nodes:
                continue
            highlighted_edges.add((parent_id, current))
            if parent_id not in highlighted_nodes:
                highlighted_nodes.add(parent_id)
                queue.append(parent_id)

    return highlighted_nodes, highlighted_edges


def _auto_center_canvas(
    state: AppState,
    graph: PrereqTreeGraph,
    canvas_size: ImVec2,
) -> None:
    if not graph.nodes:
        state.canvas_zoom = 1.0
        state.canvas_pan_x = 0.0
        state.canvas_pan_y = 0.0
        state.canvas_needs_center = False
        return

    min_x = min(n.x - n.width * 0.5 for n in graph.nodes.values())
    max_x = max(n.x + n.width * 0.5 for n in graph.nodes.values())
    min_y = min(n.y - n.height * 0.5 for n in graph.nodes.values())
    max_y = max(n.y + n.height * 0.5 for n in graph.nodes.values())

    span_x = max(NODE_WIDTH, max_x - min_x + 96.0)
    span_y = max(NODE_HEIGHT, max_y - min_y + 96.0)
    fit_zoom = min(canvas_size.x / span_x, canvas_size.y / span_y, 1.05)
    zoom = max(MIN_ZOOM, min(MAX_ZOOM, fit_zoom))

    mid_x = (min_x + max_x) * 0.5
    mid_y = (min_y + max_y) * 0.5
    state.canvas_zoom = zoom
    state.canvas_pan_x = -mid_x * zoom
    state.canvas_pan_y = -mid_y * zoom
    state.canvas_needs_center = False


def _draw_arrowhead(
    draw_list: imgui.ImDrawList,
    tip: ImVec2,
    dir_x: float,
    dir_y: float,
    size: float,
    color: int,
) -> None:
    length = math.hypot(dir_x, dir_y)
    if length < 1e-4:
        return
    ux = dir_x / length
    uy = dir_y / length
    px = -uy
    py = ux
    base_x = tip.x - ux * size
    base_y = tip.y - uy * size
    wing = size * 0.55
    p2 = ImVec2(base_x + px * wing, base_y + py * wing)
    p3 = ImVec2(base_x - px * wing, base_y - py * wing)
    draw_list.add_triangle_filled(tip, p2, p3, color)


def _get_cached_highlight_paths(
    state: AppState,
    graph: PrereqTreeGraph,
) -> tuple[set[str], set[tuple[str, str]]]:
    highlight_key = (state.tree_version, state.active_card_id)
    if state.cached_highlight_key != highlight_key:
        nodes, edges = compute_active_highlight_paths(graph, state.active_card_id)
        state.cached_highlight_nodes = nodes
        state.cached_highlight_edges = edges
        state.cached_highlight_key = highlight_key
    return state.cached_highlight_nodes, state.cached_highlight_edges


def _ray_rect_edge_point(
    src_x: float,
    src_y: float,
    dst_x: float,
    dst_y: float,
    half_w: float,
    half_h: float,
) -> ImVec2:
    dx = src_x - dst_x
    dy = src_y - dst_y
    if abs(dx) < 1e-4 and abs(dy) < 1e-4:
        return ImVec2(dst_x, dst_y)
    scale_x = half_w / abs(dx) if abs(dx) > 1e-4 else float("inf")
    scale_y = half_h / abs(dy) if abs(dy) > 1e-4 else float("inf")
    t = min(scale_x, scale_y, 1.0)
    return ImVec2(dst_x + dx * t, dst_y + dy * t)


def render_visual_tree_canvas(
    state: AppState,
    graph: PrereqTreeGraph,
    on_read_card: Callable[[str], None],
    on_lock_root: Callable[[str], None],
    ui_font: imgui.ImFont | None = None,
) -> None:
    global _context_menu_node_id

    canvas_origin = imgui.get_cursor_screen_pos()
    avail = imgui.get_content_region_avail()
    canvas_size = ImVec2(max(avail.x, 120.0), max(avail.y, 120.0))
    canvas_max = ImVec2(
        canvas_origin.x + canvas_size.x, canvas_origin.y + canvas_size.y
    )

    if state.canvas_needs_center:
        _auto_center_canvas(state, graph, canvas_size)

    draw_list = imgui.get_window_draw_list()
    draw_list.add_rect_filled(
        canvas_origin, canvas_max, _col32(0.08, 0.09, 0.12, 1.0), 4.0
    )
    draw_list.add_rect(
        canvas_origin, canvas_max, _col32(0.22, 0.25, 0.32, 1.0), 4.0, 1.0
    )

    imgui.invisible_button("##tree_visual_canvas", canvas_size)
    is_hovered = imgui.is_item_hovered()
    is_active = imgui.is_item_active()
    io = imgui.get_io()
    mouse_pos = io.mouse_pos

    if is_hovered and (
        imgui.is_mouse_dragging(imgui.MouseButton_.middle, 0.0)
        or (is_active and imgui.is_mouse_dragging(imgui.MouseButton_.left, 4.0))
    ):
        state.canvas_pan_x += io.mouse_delta.x
        state.canvas_pan_y += io.mouse_delta.y

    if is_hovered and io.mouse_wheel != 0.0:
        old_zoom = state.canvas_zoom
        new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, old_zoom * (1.12**io.mouse_wheel)))
        if abs(new_zoom - old_zoom) > 1e-5:
            center_x = canvas_origin.x + canvas_size.x * 0.5
            center_y = canvas_origin.y + canvas_size.y * 0.5
            world_mouse_x = (mouse_pos.x - center_x - state.canvas_pan_x) / old_zoom
            world_mouse_y = (mouse_pos.y - center_y - state.canvas_pan_y) / old_zoom
            state.canvas_zoom = new_zoom
            state.canvas_pan_x = mouse_pos.x - center_x - world_mouse_x * new_zoom
            state.canvas_pan_y = mouse_pos.y - center_y - world_mouse_y * new_zoom

    draw_list.push_clip_rect(canvas_origin, canvas_max, True)

    if state.tree_style == TreeStyle.RADIAL_RINGS:
        origin_screen = world_to_screen(0.0, 0.0, canvas_origin, canvas_size, state)
        for ring_idx in range(1, graph.max_layer + 1):
            radius_px = ring_idx * RADIAL_RING_STEP * state.canvas_zoom
            is_outer = ring_idx == graph.max_layer
            ring_col = (
                _col32(0.20, 0.52, 0.42, 0.35)
                if is_outer
                else _col32(0.32, 0.38, 0.48, 0.22)
            )
            draw_list.add_circle(
                origin_screen, radius_px, ring_col, 72, 1.5 if is_outer else 1.0
            )
            if is_outer:
                draw_list.add_text(
                    ImVec2(origin_screen.x - 52.0, origin_screen.y - radius_px - 18.0),
                    _col32(0.38, 0.80, 0.62, 0.78),
                    "Outermost Basics",
                )
    else:
        band_half_h = (NODE_HEIGHT * 0.5 + 14.0) * state.canvas_zoom
        for layer_idx, layer_nodes in enumerate(graph.layers):
            if not layer_nodes:
                continue
            sample_node = graph.nodes[layer_nodes[0]]
            row_center = world_to_screen(
                0.0, sample_node.y, canvas_origin, canvas_size, state
            )
            band_min = ImVec2(canvas_origin.x + 2.0, row_center.y - band_half_h)
            band_max = ImVec2(canvas_max.x - 2.0, row_center.y + band_half_h)
            if layer_idx == 0:
                band_col = _col32(0.65, 0.50, 0.16, 0.09)
                label_col = _col32(0.92, 0.76, 0.32, 0.75)
                band_label = "Locked Root"
            elif layer_idx == graph.max_layer:
                band_col = _col32(0.16, 0.56, 0.40, 0.10)
                label_col = _col32(0.38, 0.84, 0.62, 0.80)
                band_label = "Outermost Basics"
            else:
                band_col = _col32(
                    0.28, 0.32, 0.42, 0.06 if layer_idx % 2 == 1 else 0.03
                )
                label_col = _col32(0.56, 0.62, 0.72, 0.60)
                band_label = f"Layer {layer_idx}"
            draw_list.add_rect_filled(band_min, band_max, band_col, 0.0)
            draw_list.add_text(
                ImVec2(canvas_origin.x + 10.0, band_min.y + 4.0), label_col, band_label
            )

    highlighted_nodes, highlighted_edges = _get_cached_highlight_paths(state, graph)
    # Hoist u32 palette values outside the edge and node loops to cut per-item FFI calls
    edge_hl_col = _col32(0.36, 0.78, 1.0, 0.95)
    edge_norm_col = _col32(0.45, 0.52, 0.64, 0.55)
    root_fill_col = _col32(0.24, 0.20, 0.11, 0.96)
    root_border_col = _col32(0.98, 0.78, 0.24, 1.0)
    active_fill_col = _col32(0.13, 0.24, 0.36, 0.96)
    active_border_col = _col32(0.32, 0.80, 1.0, 1.0)
    ext_fill_col = _col32(0.18, 0.15, 0.11, 0.92)
    ext_border_col = _col32(0.84, 0.62, 0.26, 0.85)
    leaf_fill_col = _col32(0.11, 0.22, 0.18, 0.95)
    leaf_border_col = _col32(0.30, 0.82, 0.56, 0.95)
    default_fill_col = _col32(0.16, 0.18, 0.24, 0.95)
    path_border_col = _col32(0.40, 0.66, 0.90, 0.85)
    default_border_col = _col32(0.34, 0.39, 0.49, 0.85)
    hover_border_col = _col32(0.95, 0.97, 1.0, 1.0)
    title_col = _col32(0.96, 0.97, 0.99, 1.0)
    sub_leaf_col = _col32(0.38, 0.85, 0.62, 0.9)
    sub_default_col = _col32(0.64, 0.70, 0.80, 0.85)
    zoom = state.canvas_zoom
    arrow_size = max(5.0, min(10.0, 8.0 * zoom))

    for parent_id, child_id in graph.edges:
        p_layout = graph.nodes.get(parent_id)
        c_layout = graph.nodes.get(child_id)
        if p_layout is None or c_layout is None:
            continue

        is_highlighted = (parent_id, child_id) in highlighted_edges
        edge_col = edge_hl_col if is_highlighted else edge_norm_col
        thickness = 2.6 if is_highlighted else 1.4

        if state.tree_style == TreeStyle.RADIAL_RINGS:
            p_center = world_to_screen(
                p_layout.x, p_layout.y, canvas_origin, canvas_size, state
            )
            c_center = world_to_screen(
                c_layout.x, c_layout.y, canvas_origin, canvas_size, state
            )
            p_edge = _ray_rect_edge_point(
                c_center.x,
                c_center.y,
                p_center.x,
                p_center.y,
                p_layout.width * 0.5 * zoom,
                p_layout.height * 0.5 * zoom,
            )
            c_edge = _ray_rect_edge_point(
                p_center.x,
                p_center.y,
                c_center.x,
                c_center.y,
                c_layout.width * 0.5 * zoom,
                c_layout.height * 0.5 * zoom,
            )
            mx = (p_edge.x + c_edge.x) * 0.5
            my = (p_edge.y + c_edge.y) * 0.5
            ctrl1 = ImVec2((p_edge.x + mx) * 0.5, (p_edge.y + my) * 0.5)
            ctrl2 = ImVec2((c_edge.x + mx) * 0.5, (c_edge.y + my) * 0.5)
            draw_list.add_bezier_cubic(
                p_edge, ctrl1, ctrl2, c_edge, edge_col, thickness
            )
            _draw_arrowhead(
                draw_list,
                c_edge,
                c_edge.x - ctrl2.x,
                c_edge.y - ctrl2.y,
                arrow_size,
                edge_col,
            )
        else:
            going_down = state.tree_direction == TreeDirection.ROOT_TOP_BASICS_BOTTOM
            p_anchor_y = p_layout.y + (
                p_layout.height * 0.5 if going_down else -p_layout.height * 0.5
            )
            c_anchor_y = c_layout.y + (
                -c_layout.height * 0.5 if going_down else c_layout.height * 0.5
            )
            p1 = world_to_screen(
                p_layout.x, p_anchor_y, canvas_origin, canvas_size, state
            )
            p4 = world_to_screen(
                c_layout.x, c_anchor_y, canvas_origin, canvas_size, state
            )
            dy = (p4.y - p1.y) * 0.48
            p2 = ImVec2(p1.x, p1.y + dy)
            p3 = ImVec2(p4.x, p4.y - dy)
            draw_list.add_bezier_cubic(p1, p2, p3, p4, edge_col, thickness)
            _draw_arrowhead(
                draw_list, p4, p4.x - p3.x, p4.y - p3.y, arrow_size, edge_col
            )

    cycle_col = _col32(0.92, 0.62, 0.22, 0.45)
    for src_id, dst_id in graph.cycle_edges:
        s_layout = graph.nodes.get(src_id)
        d_layout = graph.nodes.get(dst_id)
        if s_layout is None or d_layout is None:
            continue
        p1 = world_to_screen(s_layout.x, s_layout.y, canvas_origin, canvas_size, state)
        p4 = world_to_screen(d_layout.x, d_layout.y, canvas_origin, canvas_size, state)
        bend_x = max(p1.x, p4.x) + 48.0 * zoom
        draw_list.add_bezier_cubic(
            p1, ImVec2(bend_x, p1.y), ImVec2(bend_x, p4.y), p4, cycle_col, 1.2
        )

    hovered_node_id: str | None = None
    drag_delta = imgui.get_mouse_drag_delta(imgui.MouseButton_.left, 0.0)
    was_small_click = abs(drag_delta.x) < 5.0 and abs(drag_delta.y) < 5.0
    clicked_single_id: str | None = None
    clicked_double_id: str | None = None
    right_clicked_id: str | None = None

    canvas_font = ui_font or imgui.get_font()
    title_font_size = max(9.0, state.tree_font_size * zoom)
    sub_font_size = max(8.0, state.tree_font_size * 0.85 * zoom)

    for node_id, layout in graph.nodes.items():
        card = state.cards.get(node_id)
        if card is None:
            continue

        center = world_to_screen(layout.x, layout.y, canvas_origin, canvas_size, state)
        half_w = layout.width * 0.5 * zoom
        half_h = layout.height * 0.5 * zoom
        p_min = ImVec2(center.x - half_w, center.y - half_h)
        p_max = ImVec2(center.x + half_w, center.y + half_h)

        node_hovered = (
            is_hovered
            and p_min.x <= mouse_pos.x <= p_max.x
            and p_min.y <= mouse_pos.y <= p_max.y
        )
        if node_hovered:
            hovered_node_id = node_id
            if imgui.is_mouse_double_clicked(imgui.MouseButton_.left):
                clicked_double_id = node_id
            elif imgui.is_mouse_released(imgui.MouseButton_.left) and was_small_click:
                clicked_single_id = node_id
            if imgui.is_mouse_clicked(imgui.MouseButton_.right):
                right_clicked_id = node_id

        is_root = node_id == graph.root_id
        is_active_node = node_id == state.active_card_id
        is_on_path = node_id in highlighted_nodes

        if is_root:
            fill_col = root_fill_col
            border_col = root_border_col
            border_thick = 3.0
        elif is_active_node:
            fill_col = active_fill_col
            border_col = active_border_col
            border_thick = 2.6
        elif card.is_external:
            fill_col = ext_fill_col
            border_col = ext_border_col
            border_thick = 1.6
        elif layout.is_leaf_basic:
            fill_col = leaf_fill_col
            border_col = leaf_border_col
            border_thick = 2.0
        else:
            fill_col = default_fill_col
            border_col = path_border_col if is_on_path else default_border_col
            border_thick = 1.8 if is_on_path else 1.2

        if node_hovered:
            border_col = hover_border_col
            border_thick = max(border_thick, 2.4)

        rounding = max(4.0, 8.0 * zoom)
        draw_list.add_rect_filled(p_min, p_max, fill_col, rounding)
        draw_list.add_rect(p_min, p_max, border_col, rounding, border_thick)

        draw_list.push_clip_rect(
            ImVec2(p_min.x + 6.0, p_min.y + 3.0),
            ImVec2(p_max.x - 6.0, p_max.y - 3.0),
            True,
        )
        title_y = p_min.y + (6.0 * zoom if zoom >= 0.6 else max(4.0, half_h - 7.0))
        draw_list.add_text(
            canvas_font,
            title_font_size,
            ImVec2(p_min.x + 8.0, title_y),
            title_col,
            card.title,
        )

        if zoom >= 0.6:
            sub_col = sub_leaf_col if layout.is_leaf_basic else sub_default_col
            subtitle = f"{card.role or 'concept'} · L{layout.layer}"
            if card.is_external:
                subtitle += " · ext"
            elif layout.is_leaf_basic:
                subtitle += " · basic"
            draw_list.add_text(
                canvas_font,
                sub_font_size,
                ImVec2(p_min.x + 8.0, p_min.y + 24.0 * zoom),
                sub_col,
                subtitle,
            )

        draw_list.pop_clip_rect()

    draw_list.pop_clip_rect()

    if hovered_node_id is not None and hovered_node_id in state.cards:
        h_card = state.cards[hovered_node_id]
        h_layout = graph.nodes[hovered_node_id]
        imgui.begin_tooltip()
        imgui.push_text_wrap_pos(320.0)
        imgui.text_unformatted(h_card.title)
        imgui.text_disabled(
            f"role: {h_card.role or '-'}  |  layer: {h_layout.layer}  |  status: {h_card.status.value}"
        )
        if h_card.description:
            imgui.spacing()
            imgui.text_wrapped(h_card.description)
        imgui.pop_text_wrap_pos()
        imgui.end_tooltip()

    if clicked_double_id is not None:
        on_lock_root(clicked_double_id)
    elif clicked_single_id is not None:
        on_read_card(clicked_single_id)

    if right_clicked_id is not None:
        _context_menu_node_id = right_clicked_id
        imgui.open_popup("##tree_canvas_node_ctx")

    if imgui.begin_popup("##tree_canvas_node_ctx"):
        if _context_menu_node_id is not None:
            if imgui.menu_item_simple("Open Lesson"):
                on_read_card(_context_menu_node_id)
            if imgui.menu_item_simple("Lock as Tree Root"):
                on_lock_root(_context_menu_node_id)
        imgui.end_popup()


def render_outline_tree(
    state: AppState,
    graph: PrereqTreeGraph,
    on_read_card: Callable[[str], None],
    on_lock_root: Callable[[str], None],
    ui_font: imgui.ImFont | None = None,
) -> None:
    imgui.push_font(ui_font, state.tree_font_size)
    try:
        imgui.begin_child("##outline_tree_scroll", ImVec2(0.0, 0.0))
        rendered_once: set[str] = set()

        def draw_outline_node(
            node_id: str,
            depth: int,
            branch_ancestors: set[str],
            path_key: str,
        ) -> None:
            layout = graph.nodes.get(node_id)
            card = state.cards.get(node_id)
            if layout is None or card is None:
                return

            already_seen = node_id in rendered_once
            rendered_once.add(node_id)

            flags = (
                imgui.TreeNodeFlags_.open_on_arrow
                | imgui.TreeNodeFlags_.span_avail_width
            )
            is_leaf = not layout.child_ids
            if is_leaf:
                flags |= (
                    imgui.TreeNodeFlags_.leaf
                    | imgui.TreeNodeFlags_.no_tree_push_on_open
                )
            elif depth <= 1 and not already_seen:
                flags |= imgui.TreeNodeFlags_.default_open

            if node_id == state.active_card_id:
                flags |= imgui.TreeNodeFlags_.selected

            tags_suffix = f" [L{layout.layer}]"
            if layout.is_leaf_basic:
                tags_suffix += " [basic]"
            if already_seen:
                tags_suffix += " [shared]"

            opened = imgui.tree_node_ex(f"{card.title}{tags_suffix}##{path_key}", flags)

            if (
                imgui.is_item_clicked(imgui.MouseButton_.left)
                and not imgui.is_item_toggled_open()
            ):
                on_read_card(node_id)

            if imgui.begin_popup_context_item(f"##outline_ctx_{path_key}"):
                if imgui.menu_item_simple("Open Lesson"):
                    on_read_card(node_id)
                if imgui.menu_item_simple("Lock as Tree Root"):
                    on_lock_root(node_id)
                imgui.end_popup()

            if opened and not is_leaf:
                next_ancestors = branch_ancestors | {node_id}
                for idx, child_id in enumerate(layout.child_ids):
                    if child_id not in next_ancestors and child_id in graph.nodes:
                        draw_outline_node(
                            child_id,
                            depth + 1,
                            next_ancestors,
                            f"{path_key}_{idx}_{child_id}",
                        )
                imgui.tree_pop()

        if graph.root_id in graph.nodes:
            draw_outline_node(graph.root_id, 0, set(), f"root_{graph.root_id}")

        imgui.end_child()
    finally:
        imgui.pop_font()


def render_prereq_tree_window(
    state: AppState,
    on_read_card: Callable[[str], None],
    on_lock_root: Callable[[str], None],
    ui_font: imgui.ImFont | None = None,
) -> None:
    imgui.push_font(ui_font, state.ui_font_size)
    try:
        if state.locked_root_id is None or state.cached_tree is None:
            avail = imgui.get_content_region_avail()
            msg = "Click any concept in File Browser to lock it and spawn its prerequisite tree."
            msg_w = imgui.calc_text_size(msg).x
            imgui.set_cursor_pos_x(max(12.0, (avail.x - msg_w) * 0.5))
            imgui.set_cursor_pos_y(max(12.0, avail.y * 0.42))
            imgui.text_disabled(msg)
            return

        graph = state.cached_tree
        root_card = state.cards.get(state.locked_root_id)
        root_title = root_card.title if root_card is not None else state.locked_root_id

        imgui.text_colored(ImVec4(0.98, 0.78, 0.26, 1.0), f"Locked: {root_title}")
        imgui.same_line(0.0, 10.0)
        imgui.text_disabled(f"{len(graph.nodes)} nodes · {graph.max_layer + 1} layers")
        imgui.same_line(0.0, 10.0)
        if imgui.small_button("Center"):
            state.canvas_needs_center = True

        global _copy_feedback_text, _copy_feedback_until
        imgui.same_line(0.0, 6.0)
        if imgui.small_button("Copy Prompt"):
            imgui.set_clipboard_text(format_tree_lesson_prompt(state, graph))
            _copy_feedback_text = "Copied prompt"
            _copy_feedback_until = imgui.get_time() + 1.5
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Copy lesson-writing prompt with root and all prerequisite files (root to leaf, deduplicated)"
            )

        imgui.same_line(0.0, 4.0)
        if imgui.small_button("Copy Files"):
            imgui.set_clipboard_text(
                format_tree_file_list(state, graph, full_paths=False)
            )
            _copy_feedback_text = "Copied filenames"
            _copy_feedback_until = imgui.get_time() + 1.5
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Copy all concept filenames from root to leaf (once each)"
            )

        imgui.same_line(0.0, 4.0)
        if imgui.small_button("Copy Paths"):
            imgui.set_clipboard_text(
                format_tree_file_list(state, graph, full_paths=True)
            )
            _copy_feedback_text = "Copied paths"
            _copy_feedback_until = imgui.get_time() + 1.5
        if imgui.is_item_hovered():
            imgui.set_tooltip(
                "Copy all concept full file paths from root to leaf (once each)"
            )

        if _copy_feedback_text and imgui.get_time() < _copy_feedback_until:
            imgui.same_line(0.0, 8.0)
            imgui.text_colored(ImVec4(0.30, 0.84, 0.48, 1.0), _copy_feedback_text)

        for idx, (label, style_val) in enumerate(STYLE_OPTIONS):
            if idx > 0:
                imgui.same_line(0.0, 4.0)
            is_current = state.tree_style == style_val
            if is_current:
                imgui.push_style_color(imgui.Col_.button, ImVec4(0.22, 0.48, 0.78, 1.0))
                imgui.push_style_color(
                    imgui.Col_.button_hovered, ImVec4(0.28, 0.56, 0.88, 1.0)
                )
            if (
                imgui.small_button(f"{label}##style_{style_val.value}")
                and not is_current
            ):
                state.tree_style = style_val
                state.tree_dirty = True
                state.canvas_needs_center = True
            if is_current:
                imgui.pop_style_color(2)

        if state.tree_style == TreeStyle.LAYERED_TREE:
            dir_label = (
                "Root Top -> Basics Bottom"
                if state.tree_direction == TreeDirection.ROOT_TOP_BASICS_BOTTOM
                else "Basics Top -> Root Bottom"
            )
            if imgui.small_button(dir_label):
                state.tree_direction = (
                    TreeDirection.BASICS_TOP_ROOT_BOTTOM
                    if state.tree_direction == TreeDirection.ROOT_TOP_BASICS_BOTTOM
                    else TreeDirection.ROOT_TOP_BASICS_BOTTOM
                )
                state.tree_dirty = True
                state.canvas_needs_center = True
            imgui.same_line(0.0, 10.0)

        changed_tr, new_tr = imgui.checkbox(
            "Direct Edges (Hasse)", state.use_transitive_reduction
        )
        if changed_tr:
            state.use_transitive_reduction = new_tr
            state.tree_dirty = True

        imgui.same_line(0.0, 10.0)
        changed_pin, new_pin = imgui.checkbox(
            "Pin Basics Outermost", state.pin_basics_to_outer
        )
        if changed_pin:
            state.pin_basics_to_outer = new_pin
            state.tree_dirty = True

        imgui.separator()

        if state.tree_style == TreeStyle.OUTLINE_TREE:
            render_outline_tree(
                state, graph, on_read_card, on_lock_root, ui_font=ui_font
            )
        else:
            render_visual_tree_canvas(
                state, graph, on_read_card, on_lock_root, ui_font=ui_font
            )
    finally:
        imgui.pop_font()
