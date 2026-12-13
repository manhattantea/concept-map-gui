from __future__ import annotations

import json
import os
from pathlib import Path

from app.models import CardStatus, ConceptCard

IGNORED_WORKSPACE_DIRS = frozenset(
    {"build", "dist", "node_modules", "src", "target", "venv", "__pycache__"}
)


def _humanize_slug(slug: str) -> str:
    parts = [part.capitalize() for part in slug.replace("_", "-").split("-") if part]
    return " ".join(parts) if parts else slug


def _has_hidden_segment(path: Path, root_dir: Path) -> bool:
    try:
        rel_parts = path.relative_to(root_dir).parts
    except ValueError:
        rel_parts = path.parts
    return any(part.startswith(".") for part in rel_parts)


def _as_str(value: object, default: str = "") -> str:
    return value.strip() if isinstance(value, str) else default


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned:
                result.append(cleaned)
    return result


def discover_concept_maps(workspace_root: Path) -> list[Path]:
    if not workspace_root.exists() or not workspace_root.is_dir():
        return []

    discovered: list[Path] = []
    for entry in sorted(workspace_root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".") or entry.name in IGNORED_WORKSPACE_DIRS:
            continue

        concepts_dir = entry / "concepts"
        if concepts_dir.is_dir() and any(concepts_dir.glob("*.json")):
            discovered.append(entry)
        elif any(entry.glob("*.json")):
            discovered.append(entry)

    return discovered


def parse_concept_json(file_path: Path, root_dir: Path) -> ConceptCard | None:
    try:
        raw_text = file_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(data, dict):
        return None

    card_id = _as_str(data.get("id")) or file_path.stem.strip()
    if not card_id:
        return None

    raw_status = _as_str(data.get("status"), CardStatus.SKELETON.value).lower()
    if raw_status == CardStatus.GENERATED.value:
        status = CardStatus.GENERATED
    elif raw_status == CardStatus.EDITED.value:
        status = CardStatus.EDITED
    else:
        status = CardStatus.SKELETON

    title = _as_str(data.get("title")) or _humanize_slug(card_id)
    domain = _as_str(data.get("domain"))
    description = _as_str(data.get("description"))
    role = _as_str(data.get("role"))
    depth_tier = _as_str(data.get("depth_tier"))
    in_scope = bool(data.get("in_scope", True))
    foundational = bool(data.get("foundational", False))
    lesson = data.get("lesson") if isinstance(data.get("lesson"), str) else ""

    try:
        rel_parent = file_path.parent.relative_to(root_dir)
        relative_folder = "." if str(rel_parent) in ("", ".") else rel_parent.as_posix()
    except ValueError:
        relative_folder = "."

    return ConceptCard(
        id=card_id,
        title=title,
        domain=domain,
        description=description,
        role=role,
        depth_tier=depth_tier,
        in_scope=in_scope,
        foundational=foundational,
        status=status,
        tags=_as_str_list(data.get("tags")),
        lesson_tags=_as_str_list(data.get("lesson_tags")),
        prerequisites=_as_str_list(data.get("prerequisites")),
        composed_of=_as_str_list(data.get("composed_of")),
        related=_as_str_list(data.get("related")),
        lesson=lesson,
        file_path=file_path,
        relative_folder=relative_folder,
        is_external=False,
    )


def synthesize_external_stubs(cards: dict[str, ConceptCard]) -> None:
    for card in list(cards.values()):
        for referenced_id in (*card.prerequisites, *card.composed_of):
            if not referenced_id or referenced_id in cards:
                continue
            cards[referenced_id] = ConceptCard(
                id=referenced_id,
                title=_humanize_slug(referenced_id),
                domain="external",
                description="External prerequisite concept not yet materialized as a JSON card.",
                role="primitive",
                depth_tier="primer",
                in_scope=False,
                foundational=True,
                status=CardStatus.EXTERNAL_STUB,
                is_external=True,
            )


def rebuild_used_by_links(cards: dict[str, ConceptCard]) -> None:
    for card in cards.values():
        card.used_by = []

    for card in cards.values():
        seen_prereqs: set[str] = set()
        for prereq_id in (*card.prerequisites, *card.composed_of):
            if prereq_id in seen_prereqs or prereq_id == card.id:
                continue
            seen_prereqs.add(prereq_id)
            target = cards.get(prereq_id)
            if target is not None:
                target.used_by.append(card.id)

    for card in cards.values():
        card.used_by.sort()


# <~>
# Replaces Path.rglob + per-frame mtime polling with a fast manual-only os.walk loader
# that prunes hidden directories in place. Called only on folder open or explicit Reload.
# <~>
def load_concept_folder(root_dir: Path) -> tuple[dict[str, ConceptCard], str]:
    # verify root_dir exists and is a directory; otherwise return empty dict with readable error message
    # walk root_dir via os.walk, pruning hidden subdirectories (starting with ".") in place
    # collect and sort discovered .json file paths deterministically
    cards: dict[str, ConceptCard] = {}

    for json_path in []:
        # call parse_concept_json(json_path, root_dir)
        # if parsed card is not None
        # store card in cards[card.id]
        pass

    # call synthesize_external_stubs(cards)
    # call rebuild_used_by_links(cards)
    # set error_message to "No concept JSON files found in folder." when cards is empty, else ""
    # return (cards, error_message)
    pass
