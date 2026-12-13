# <~>
# Defines the core data structures and runtime UI state shared across the File Browser,
# Lesson Reader, Prerequisite Tree, and JSON loader. Keeps every /concept-map 15-key card
# field alongside layout, navigation history, and live-reload state in one source of truth.
# <~>

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class CardStatus(str, Enum):
    SKELETON = "skeleton"
    GENERATED = "generated"
    EDITED = "edited"
    EXTERNAL_STUB = "external_stub"


class TreeStyle(str, Enum):
    LAYERED_TREE = "layered_tree"
    RADIAL_RINGS = "radial_rings"
    OUTLINE_TREE = "outline_tree"


class TreeDirection(str, Enum):
    ROOT_TOP_BASICS_BOTTOM = "root_top_basics_bottom"
    BASICS_TOP_ROOT_BOTTOM = "basics_top_root_bottom"


@dataclass
class ConceptCard:
    id: str
    title: str
    domain: str
    description: str
    role: str
    depth_tier: str
    in_scope: bool
    foundational: bool
    status: CardStatus
    tags: list[str] = field(default_factory=list)
    lesson_tags: list[str] = field(default_factory=list)
    prerequisites: list[str] = field(default_factory=list)
    composed_of: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    lesson: str = ""
    file_path: Path | None = None
    relative_folder: str = ""
    is_external: bool = False
    used_by: list[str] = field(default_factory=list)


@dataclass
class TreeNodeLayout:
    concept_id: str
    layer: int
    height_to_leaf: int
    depth_from_root: int
    is_leaf_basic: bool
    x: float = 0.0
    y: float = 0.0
    width: float = 168.0
    height: float = 48.0
    parent_ids: list[str] = field(default_factory=list)
    child_ids: list[str] = field(default_factory=list)


@dataclass
class PrereqTreeGraph:
    root_id: str
    nodes: dict[str, TreeNodeLayout] = field(default_factory=dict)
    edges: list[tuple[str, str]] = field(default_factory=list)
    cycle_edges: list[tuple[str, str]] = field(default_factory=list)
    layers: list[list[str]] = field(default_factory=list)
    max_layer: int = 0


@dataclass
class AppState:
    workspace_root: Path
    current_folder: Path | None = None
    folder_input_text: str = ""
    discovered_maps: list[Path] = field(default_factory=list)
    cards: dict[str, ConceptCard] = field(default_factory=dict)
    file_mtimes: dict[Path, float] = field(default_factory=dict)
    last_poll_time: float = 0.0
    load_error: str = ""

    locked_root_id: str | None = None
    active_card_id: str | None = None
    nav_history: list[str] = field(default_factory=list)
    nav_index: int = -1
    prereq_trail: list[str] = field(default_factory=list)

    tree_style: TreeStyle = TreeStyle.LAYERED_TREE
    tree_direction: TreeDirection = TreeDirection.ROOT_TOP_BASICS_BOTTOM
    use_transitive_reduction: bool = True
    pin_basics_to_outer: bool = True
    cached_tree: PrereqTreeGraph | None = None
    tree_dirty: bool = True

    sidebar_filter: str = ""
    sidebar_status_filter: str = "all"
    sidebar_flat_mode: bool = False

    canvas_pan_x: float = 0.0
    canvas_pan_y: float = 0.0
    canvas_zoom: float = 1.0
    canvas_needs_center: bool = True
    reader_scroll_to_top: bool = False
    request_layout_reset: bool = False
