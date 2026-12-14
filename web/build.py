from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.lesson_blocks import (
    CalloutBlock,
    CodeBlock,
    DiagramBlock,
    HeadingBlock,
    LessonBlock,
    MarkdownBlock,
    MathBlock,
    SolutionDrawerBlock,
    WidgetRefBlock,
    parse_lesson_blocks,
)
from app.loader import discover_concept_maps, load_concept_folder
from app.models import CardStatus, PrereqTreeGraph, TreeDirection, TreeStyle
from app.prereq_tree import build_prereq_tree


def serialize_lesson_block(block: LessonBlock) -> dict[str, Any]:
    if isinstance(block, HeadingBlock):
        return {
            "type": "heading",
            "level": block.level,
            "text": block.text,
        }
    if isinstance(block, MarkdownBlock):
        return {
            "type": "markdown",
            "markdown": block.markdown,
        }
    if isinstance(block, CalloutBlock):
        return {
            "type": "callout",
            "kind": block.kind,
            "title": block.title,
            "markdown": block.markdown,
        }
    if isinstance(block, CodeBlock):
        return {
            "type": "code",
            "language": block.language,
            "code": block.code,
        }
    if isinstance(block, MathBlock):
        return {
            "type": "math",
            "latex": block.latex,
        }
    if isinstance(block, WidgetRefBlock):
        return {
            "type": "widget_ref",
            "widget_id": block.widget_id,
        }
    if isinstance(block, DiagramBlock):
        return {
            "type": "diagram",
            "source_id": block.source_id,
            "spec": block.spec,
        }
    if isinstance(block, SolutionDrawerBlock):
        return {
            "type": "solution_drawer",
            "title": block.title,
            "blocks": [serialize_lesson_block(child) for child in block.blocks],
        }
    return {"type": "markdown", "markdown": ""}


def serialize_tree_graph(graph: PrereqTreeGraph) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    for concept_id, node in graph.nodes.items():
        nodes[concept_id] = {
            "layer": node.layer,
            "x": round(node.x, 2),
            "y": round(node.y, 2),
            "width": round(node.width, 2),
            "height": round(node.height, 2),
            "is_leaf_basic": node.is_leaf_basic,
            "parent_ids": list(node.parent_ids),
            "child_ids": list(node.child_ids),
        }

    return {
        "root_id": graph.root_id,
        "max_layer": graph.max_layer,
        "layers": [list(layer) for layer in graph.layers],
        "nodes": nodes,
        "edges": [[src, dst] for src, dst in graph.edges],
        "cycle_edges": [[src, dst] for src, dst in graph.cycle_edges],
    }


def compile_concept_map(map_dir: Path) -> dict[str, Any]:
    cards, load_error = load_concept_folder(map_dir)
    if load_error and not cards:
        return {
            "name": map_dir.name,
            "path": str(map_dir),
            "error": load_error,
            "default_root_id": None,
            "cards": {},
            "trees": {},
        }

    default_root_id: str | None = None
    if "index" in cards:
        default_root_id = "index"
    elif cards:
        generated = [
            c
            for c in cards.values()
            if c.status in (CardStatus.GENERATED, CardStatus.EDITED)
        ]
        if generated:
            generated.sort(key=lambda c: (-c.tier, c.id))
            default_root_id = generated[0].id
        else:
            default_root_id = sorted(cards.keys())[0]

    serialized_cards: dict[str, dict[str, Any]] = {}
    precomputed_trees: dict[str, dict[str, Any]] = {}

    for card_id, card in sorted(cards.items()):
        parsed_blocks = parse_lesson_blocks(card.lesson, cards)
        serialized_blocks = [serialize_lesson_block(block) for block in parsed_blocks]
        serialized_cards[card_id] = {
            "id": card.id,
            "title": card.title,
            "domain": card.domain,
            "description": card.description,
            "role": card.role,
            "depth_tier": card.depth_tier,
            "status": card.status.value,
            "foundational": card.foundational,
            "is_external": card.is_external,
            "tier": card.tier,
            "tags": list(card.tags),
            "prerequisites": list(card.prerequisites),
            "composed_of": list(card.composed_of),
            "related": list(card.related),
            "used_by": list(card.used_by),
            "widgets": card.widgets,
            "blocks": serialized_blocks,
            "file_path": str(card.file_path) if card.file_path is not None else None,
        }

        graph = build_prereq_tree(
            card_id,
            cards,
            TreeStyle.LAYERED_TREE,
            TreeDirection.ROOT_TOP_BASICS_BOTTOM,
            True,
            True,
        )
        if graph is not None:
            precomputed_trees[card_id] = serialize_tree_graph(graph)

    bundle: dict[str, Any] = {
        "name": map_dir.name,
        "path": str(map_dir),
        "default_root_id": default_root_id,
        "cards": serialized_cards,
        "trees": precomputed_trees,
    }
    if load_error:
        bundle["error"] = load_error
    return bundle


def build_bundle(
    workspace_root: Path, output_path: Path, map_folder: Path | None = None
) -> None:
    if map_folder is not None:
        target_maps = [map_folder.resolve()]
    else:
        target_maps = discover_concept_maps(workspace_root)

    maps_payload: list[dict[str, Any]] = []
    for map_dir in target_maps:
        maps_payload.append(compile_concept_map(map_dir))

    payload = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "maps": maps_payload,
    }
    json_str = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    js_content = f"window.CONCEPT_MAP_DATA = {json_str};\n"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".js.tmp")
    tmp_path.write_text(js_content, encoding="utf-8")
    tmp_path.replace(output_path)

    total_cards = sum(len(m.get("cards", {})) for m in maps_payload)
    size_kib = output_path.stat().st_size / 1024.0
    print(
        f"Built {output_path.name}: {len(maps_payload)} map(s), "
        f"{total_cards} card(s), {size_kib:.1f} KiB"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile workspace concept maps into web/data.js."
    )
    parser.add_argument(
        "--map",
        type=Path,
        default=None,
        help="Optional single concept-map folder to compile.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "web" / "data.js",
        help="Output JavaScript bundle path (default: web/data.js).",
    )
    args = parser.parse_args()
    build_bundle(REPO_ROOT, args.output, args.map)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
