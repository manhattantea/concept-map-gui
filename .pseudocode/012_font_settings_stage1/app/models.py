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


class SidebarSortMode(str, Enum):
    TIER_DESC = "tier_desc"
    TIER_ASC = "tier_asc"
    NAME_ASC = "name_asc"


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
    # global longest-path hop count from this card to a leaf prerequisite (0 for leaves/stubs)
    tier: int = 0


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
    load_error: str = ""
    cards_version: int = 0
    tree_version: int = 0
    cached_sidebar_key: tuple[int, str, str, bool, SidebarSortMode] | None = None
    cached_sidebar_matching: list[ConceptCard] = field(default_factory=list)
    cached_sidebar_folders: list[tuple[str, list[ConceptCard]]] = field(
        default_factory=list
    )
    cached_sidebar_tiers: list[tuple[int, list[ConceptCard]]] = field(
        default_factory=list
    )
    cached_sidebar_external: list[ConceptCard] = field(default_factory=list)
    cached_md_key: tuple[int, str] | None = None
    cached_md_text: str = ""
    cached_highlight_key: tuple[int, str | None] | None = None
    cached_highlight_nodes: set[str] = field(default_factory=set)
    cached_highlight_edges: set[tuple[str, str]] = field(default_factory=set)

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
    sidebar_sort_mode: SidebarSortMode = SidebarSortMode.TIER_DESC
    sidebar_flat_mode: bool = False

    canvas_pan_x: float = 0.0
    canvas_pan_y: float = 0.0
    canvas_zoom: float = 1.0
    canvas_needs_center: bool = True
    reader_scroll_to_top: bool = False
    request_layout_reset: bool = False

    # <~>
    # Stores user-configurable font families, per-area font sizes, and the open
    # state of the floating Font Settings window toggled from the menu bar gear.
    # <~>
    ui_font_family: str = "roboto"
    lesson_font_family: str = "roboto"
    ui_font_size: float = 15.0
    sidebar_font_size: float = 15.0
    lesson_font_size: float = 16.0
    tree_font_size: float = 14.0
    code_font_scale: float = 0.95
    show_font_settings: bool = False
