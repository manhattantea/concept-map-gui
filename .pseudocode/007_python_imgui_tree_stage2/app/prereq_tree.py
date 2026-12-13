from __future__ import annotations

from collections import deque
import math

from app.models import (
    ConceptCard,
    PrereqTreeGraph,
    TreeDirection,
    TreeNodeLayout,
    TreeStyle,
)

ROLE_ABSTRACTION_RANK: dict[str, int] = {
    "composite": 0,
    "operation": 1,
    "representation": 2,
    "property": 3,
    "constraint": 4,
    "primitive": 5,
}

NODE_WIDTH = 168.0
NODE_HEIGHT = 48.0
LAYER_GAP_X = 28.0
LAYER_GAP_Y = 92.0
RADIAL_RING_STEP = 148.0


def collect_reachable_dag(
    root_id: str,
    cards: dict[str, ConceptCard],
) -> tuple[set[str], dict[str, list[str]], list[tuple[str, str]]]:
    visited: set[str] = set()
    active_stack: set[str] = set()
    dag_adj: dict[str, list[str]] = {}
    cycle_edges: list[tuple[str, str]] = []

    def dfs(node_id: str) -> None:
        visited.add(node_id)
        active_stack.add(node_id)
        dag_adj.setdefault(node_id, [])

        card = cards.get(node_id)
        if card is not None:
            seen_targets: set[str] = set()
            for target_id in (*card.prerequisites, *card.composed_of):
                if (
                    target_id == node_id
                    or target_id in seen_targets
                    or target_id not in cards
                ):
                    continue
                seen_targets.add(target_id)
                if target_id in active_stack:
                    cycle_edges.append((node_id, target_id))
                else:
                    dag_adj[node_id].append(target_id)
                    if target_id not in visited:
                        dfs(target_id)

        active_stack.remove(node_id)

    if root_id in cards:
        dfs(root_id)

    return visited, dag_adj, cycle_edges


def apply_transitive_reduction(
    dag_adj: dict[str, list[str]],
) -> dict[str, list[str]]:
    # Hasse transitive reduction over an acyclic prerequisite DAG
    reach_cache: dict[str, set[str]] = {}

    def reachable_from(node_id: str) -> set[str]:
        cached = reach_cache.get(node_id)
        if cached is not None:
            return cached
        result: set[str] = set()
        for child_id in dag_adj.get(node_id, ()):
            result.add(child_id)
            result.update(reachable_from(child_id))
        reach_cache[node_id] = result
        return result

    for node_id in dag_adj:
        reachable_from(node_id)

    reduced: dict[str, list[str]] = {}
    for parent_id, children in dag_adj.items():
        kept: list[str] = []
        for child_id in children:
            covered_by_sibling = any(
                sibling_id != child_id
                and child_id in reach_cache.get(sibling_id, set())
                for sibling_id in children
            )
            if not covered_by_sibling:
                kept.append(child_id)
        reduced[parent_id] = kept

    return reduced


def assign_layers(
    root_id: str,
    nodes: set[str],
    adj: dict[str, list[str]],
    cards: dict[str, ConceptCard],
    pin_basics_to_outer: bool,
) -> tuple[dict[str, int], dict[str, int], dict[str, int], int]:
    in_degree: dict[str, int] = {node_id: 0 for node_id in nodes}
    for parent_id in nodes:
        for child_id in adj.get(parent_id, ()):
            if child_id in in_degree:
                in_degree[child_id] += 1

    queue: deque[str] = deque()
    if root_id in in_degree and in_degree[root_id] == 0:
        queue.append(root_id)
    for node_id in sorted(nodes):
        if node_id != root_id and in_degree[node_id] == 0:
            queue.append(node_id)

    topo_order: list[str] = []
    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for child_id in adj.get(current, ()):
            if child_id not in in_degree:
                continue
            in_degree[child_id] -= 1
            if in_degree[child_id] == 0:
                queue.append(child_id)

    if len(topo_order) < len(nodes):
        seen_topo = set(topo_order)
        topo_order.extend(sorted(nodes - seen_topo))

    depth_from_root: dict[str, int] = {node_id: 0 for node_id in nodes}
    for parent_id in topo_order:
        parent_depth = depth_from_root[parent_id]
        for child_id in adj.get(parent_id, ()):
            if (
                child_id in depth_from_root
                and parent_depth + 1 > depth_from_root[child_id]
            ):
                depth_from_root[child_id] = parent_depth + 1

    height_to_leaf: dict[str, int] = {node_id: 0 for node_id in nodes}
    for node_id in reversed(topo_order):
        children = [c for c in adj.get(node_id, ()) if c in nodes]
        if not children:
            height_to_leaf[node_id] = 0
        else:
            height_to_leaf[node_id] = 1 + max(height_to_leaf[c] for c in children)

    max_layer = max(depth_from_root.values(), default=0)
    layer_map: dict[str, int] = {}
    for node_id in nodes:
        if node_id == root_id:
            layer_map[node_id] = 0
        elif pin_basics_to_outer:
            # Sink-aligned layering keeps leaf basics on max_layer without colliding with root row 0
            layer_map[node_id] = max(1, max_layer - height_to_leaf[node_id])
        else:
            layer_map[node_id] = depth_from_root[node_id]

    return layer_map, depth_from_root, height_to_leaf, max_layer


def order_nodes_within_layers(
    layers: list[list[str]],
    parents_map: dict[str, list[str]],
    children_map: dict[str, list[str]],
    cards: dict[str, ConceptCard],
) -> list[list[str]]:
    def tie_key(node_id: str) -> tuple[int, str]:
        card = cards.get(node_id)
        role = card.role if card is not None else ""
        return (ROLE_ABSTRACTION_RANK.get(role, 3), node_id)

    ordered: list[list[str]] = [sorted(layer, key=tie_key) for layer in layers]
    positions: dict[str, int] = {}

    def refresh_positions() -> None:
        positions.clear()
        for layer in ordered:
            for idx, node_id in enumerate(layer):
                positions[node_id] = idx

    refresh_positions()

    # Two-pass top-down and bottom-up barycenter sweeps for edge-crossing reduction
    for _ in range(2):
        for layer_idx in range(1, len(ordered)):

            def top_down_key(node_id: str) -> tuple[float, int, str]:
                parent_indices = [
                    positions[p] for p in parents_map.get(node_id, ()) if p in positions
                ]
                bary = (
                    sum(parent_indices) / len(parent_indices)
                    if parent_indices
                    else float(positions.get(node_id, 0))
                )
                rank, ident = tie_key(node_id)
                return (bary, rank, ident)

            ordered[layer_idx].sort(key=top_down_key)
            for idx, node_id in enumerate(ordered[layer_idx]):
                positions[node_id] = idx

    for _ in range(2):
        for layer_idx in range(len(ordered) - 2, 0, -1):

            def bottom_up_key(node_id: str) -> tuple[float, int, str]:
                child_indices = [
                    positions[c]
                    for c in children_map.get(node_id, ())
                    if c in positions
                ]
                bary = (
                    sum(child_indices) / len(child_indices)
                    if child_indices
                    else float(positions.get(node_id, 0))
                )
                rank, ident = tie_key(node_id)
                return (bary, rank, ident)

            ordered[layer_idx].sort(key=bottom_up_key)
            for idx, node_id in enumerate(ordered[layer_idx]):
                positions[node_id] = idx

    return ordered


def compute_tree_coordinates(
    graph: PrereqTreeGraph,
    style: TreeStyle,
    direction: TreeDirection,
) -> None:
    if style == TreeStyle.RADIAL_RINGS:
        root_node = graph.nodes.get(graph.root_id)
        if root_node is not None:
            root_node.x = 0.0
            root_node.y = 0.0
            root_node.width = NODE_WIDTH
            root_node.height = NODE_HEIGHT

        for layer_idx in range(1, len(graph.layers)):
            layer_nodes = graph.layers[layer_idx]
            count = len(layer_nodes)
            if count == 0:
                continue
            radius = layer_idx * RADIAL_RING_STEP
            for idx, node_id in enumerate(layer_nodes):
                angle = -math.pi / 2.0 + (2.0 * math.pi * idx) / count
                node = graph.nodes[node_id]
                node.x = math.cos(angle) * radius
                node.y = math.sin(angle) * radius
                node.width = NODE_WIDTH
                node.height = NODE_HEIGHT
        return

    row_step = NODE_HEIGHT + LAYER_GAP_Y
    for layer_idx, layer_nodes in enumerate(graph.layers):
        count = len(layer_nodes)
        if count == 0:
            continue
        if direction == TreeDirection.ROOT_TOP_BASICS_BOTTOM:
            row = layer_idx
        else:
            row = graph.max_layer - layer_idx

        total_width = count * NODE_WIDTH + max(0, count - 1) * LAYER_GAP_X
        start_x = -total_width / 2.0 + NODE_WIDTH / 2.0
        y = row * row_step

        for idx, node_id in enumerate(layer_nodes):
            node = graph.nodes[node_id]
            node.x = start_x + idx * (NODE_WIDTH + LAYER_GAP_X)
            node.y = y
            node.width = NODE_WIDTH
            node.height = NODE_HEIGHT


def build_prereq_tree(
    root_id: str,
    cards: dict[str, ConceptCard],
    style: TreeStyle,
    direction: TreeDirection,
    use_transitive_reduction: bool,
    pin_basics_to_outer: bool,
) -> PrereqTreeGraph | None:
    if root_id not in cards:
        return None

    visited_nodes, dag_adj, cycle_edges = collect_reachable_dag(root_id, cards)
    active_adj = (
        apply_transitive_reduction(dag_adj) if use_transitive_reduction else dag_adj
    )

    parents_map: dict[str, list[str]] = {node_id: [] for node_id in visited_nodes}
    for parent_id, children in active_adj.items():
        for child_id in children:
            if child_id in parents_map:
                parents_map[child_id].append(parent_id)

    layer_map, depth_from_root, height_to_leaf, max_layer = assign_layers(
        root_id,
        visited_nodes,
        active_adj,
        cards,
        pin_basics_to_outer,
    )

    raw_layers: list[list[str]] = [[] for _ in range(max_layer + 1)]
    for node_id in visited_nodes:
        raw_layers[layer_map[node_id]].append(node_id)

    ordered_layers = order_nodes_within_layers(
        raw_layers, parents_map, active_adj, cards
    )

    nodes_layout: dict[str, TreeNodeLayout] = {}
    flat_edges: list[tuple[str, str]] = []
    for layer_idx, layer_nodes in enumerate(ordered_layers):
        for node_id in layer_nodes:
            card = cards[node_id]
            children = list(active_adj.get(node_id, ()))
            is_leaf_basic = (not children) or card.foundational or card.is_external
            nodes_layout[node_id] = TreeNodeLayout(
                concept_id=node_id,
                layer=layer_idx,
                height_to_leaf=height_to_leaf[node_id],
                depth_from_root=depth_from_root[node_id],
                is_leaf_basic=is_leaf_basic,
                width=NODE_WIDTH,
                height=NODE_HEIGHT,
                parent_ids=list(parents_map.get(node_id, ())),
                child_ids=children,
            )
            for child_id in children:
                flat_edges.append((node_id, child_id))

    graph = PrereqTreeGraph(
        root_id=root_id,
        nodes=nodes_layout,
        edges=flat_edges,
        cycle_edges=cycle_edges,
        layers=ordered_layers,
        max_layer=max_layer,
    )
    compute_tree_coordinates(graph, style, direction)
    return graph
