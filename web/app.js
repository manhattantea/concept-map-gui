// <~>
// Thin zero-dependency browser viewer for precompiled concept maps (window.CONCEPT_MAP_DATA).
// Renders the 3-pane Concept Map Studio (File Browser, Lesson Reader, Prerequisite Tree)
// with drag-and-drop pane reordering, resizable splitters, customizable typography/themes,
// interactive lesson widgets (diagram, stepper, quiz), and pan/zoom SVG tree navigation.
// <~>
(() => {
	"use strict";

	const STORAGE_KEY = "concept_map_studio_prefs_v1";

	const DEFAULT_PREFS = {
		theme: "dark",
		uiFont: "system",
		lessonFont: "serif",
		uiSize: 14,
		lessonSize: 17.5,
		treeSize: 13,
		lessonMaxWidth: 720,
		paneOrder: ["browser", "reader", "tree"],
		paneVisible: { browser: true, reader: true, tree: true },
		paneWidths: { browser: 23, reader: 47, tree: 30 },
		sortMode: "tier_asc",
		statusFilter: "all",
		flatMode: false,
		treeStyle: "layered_tree",
		treeDirection: "root_top_basics_bottom",
		useHasse: true,
	};

	const state = {
		maps: [],
		activeMapIndex: 0,
		cards: {},
		trees: {},
		lockedRootId: null,
		activeCardId: null,
		navHistory: [],
		navIndex: -1,
		filterText: "",
		collapsedTiers: new Set(),
		hoveredTreeNodeId: null,
		mobileActivePane: "reader",
		quizSelections: {},
		stepperIndex: {},
		panX: 0,
		panY: 0,
		zoom: 1.0,
		prefs: { ...DEFAULT_PREFS },
	};

	// <~>
	// Loads persisted user preferences (theme, fonts, pane order/visibility/widths,
	// sort & tree modes) from localStorage, merging safely over DEFAULT_PREFS.
	// <~>
	function loadPrefs() {
		// read JSON string from localStorage[STORAGE_KEY] inside try/catch
		// merge parsed fields into state.prefs preserving nested defaults for paneVisible and paneWidths
		// validate paneOrder contains exactly ["browser", "reader", "tree"] (any order), else reset to DEFAULT_PREFS.paneOrder
	}

	// <~>
	// Persists current state.prefs to localStorage so layout, theme, and font choices
	// survive browser reloads and reopen instantaneously next session.
	// <~>
	function savePrefs() {
		// serialize state.prefs to localStorage[STORAGE_KEY] inside try/catch (ignore storage quota errors)
	}

	// <~>
	// Applies current theme (dark or paper) and typography CSS variables onto the
	// document root so font family, font sizes, and column width update live with zero redraw loop.
	// <~>
	function applyThemeAndTypography() {
		// set document.documentElement dataset.theme to state.prefs.theme ("dark" or "paper")
		// map uiFont and lessonFont keys to concrete font-family stacks (editorial serif Georgia/Charter/Liberation Serif, clean system sans)
		// set CSS custom properties --ui-font, --lesson-font, --ui-size, --lesson-size, --tree-size, --lesson-max-width on documentElement
		// update top-bar theme toggle button label ("Paper" when dark, "Dark" when paper)
		// sync Font Settings popover inputs and px readouts to match state.prefs
	}

	// <~>
	// Selects a map bundle by index, hydrates state.cards and state.trees, locks the
	// map's default root concept, initializes navigation history, and renders all panes.
	// <~>
	function selectMap(mapIndex) {
		// clamp mapIndex to valid state.maps range and store in state.activeMapIndex
		// set state.cards and state.trees from chosen map bundle
		// pick initial root from map.default_root_id (or first sorted card id if missing)
		// reset navHistory to [initialRoot], navIndex to 0, lockedRootId and activeCardId to initialRoot
		// clear hoveredTreeNodeId and re-render File Browser, Lesson Reader, Prerequisite Tree (centered), and Status Bar
	}

	// <~>
	// Navigates to targetCardId in the Lesson Reader, updating Back/Forward history
	// and optionally locking it as the Prerequisite Tree root when lockRoot is true.
	// <~>
	function navigateToCard(targetCardId, options = {}) {
		// if targetCardId is not in state.cards
		// return early
		// if options.recordHistory !== false and targetCardId differs from current history entry
		// truncate forward history past state.navIndex, push targetCardId, and advance state.navIndex
		// set state.activeCardId to targetCardId
		// if options.lockRoot is true or state.lockedRootId is null
		// set state.lockedRootId to targetCardId
		// on narrow screens (<= 900px) when options.switchToReader !== false
		// switch state.mobileActivePane to "reader" and update mobile tab highlight
		// scroll Lesson Reader container to top
		// re-render File Browser active highlight, Lesson Reader, Prerequisite Tree, and Status Bar
	}

	// <~>
	// Synchronizes pane DOM order, visibility, flex-basis widths, and View menu restore
	// buttons, plus wires HTML5 drag-and-drop tab-header reordering and vertical resize splitters.
	// <~>
	function applyPaneLayout() {
		// reorder the three .studio-pane elements inside #studio-workspace according to state.prefs.paneOrder
		// hide any pane where state.prefs.paneVisible[paneId] is false; keep at least one pane visible
		// insert visible .pane-splitter handles strictly between adjacent visible panes
		// normalize visible paneWidths to sum to 100% and set flex: 0 0 <pct>% on each visible pane
		// update mobile-active class on the pane matching state.mobileActivePane
		// refresh "View" dropdown menu items so any closed pane can be re-opened in one click
	}

	function wirePaneDragAndResize() {
		// attach dragstart, dragover, dragleave, drop handlers on each .pane-header to swap paneOrder entries on drop, then call applyPaneLayout and savePrefs
		// attach pointerdown/pointermove/pointerup handlers on #splitter-1 and #splitter-2 to resize adjacent visible panes smoothly (clamping each pane to >= 15% width), saving prefs on pointerup
		// attach click handlers on pane close buttons, View menu restore items, "Reset Layout", and mobile bottom tabs
	}

	// <~>
	// Renders the File Browser sidebar: filters cards by search text and status chip,
	// sorts by Tier (Low -> High), Tier (High -> Low), or Name (A-Z), and renders either
	// collapsible Tier groups or a flat list with [G]/[S]/[E] and T{tier} badges.
	// <~>
	function renderFileBrowser() {
		// collect all cards from state.cards and filter by state.filterText (matching title, id, tags, domain) and state.prefs.statusFilter ("all", "lessons", "skeleton", "external")
		// sort matching cards using state.prefs.sortMode ("tier_asc", "tier_desc", "name_asc") with alphabetical title tie-breaker
		// update card count indicator ("<matching>/<total> cards")
		// clear #browser-list container
		// if state.prefs.flatMode is true
		// render one .concept-row button per card in sorted order
		// else
		// group matching cards by card.tier (ordered ascending for tier_asc, descending for tier_desc/name_asc)
		for (const [tier, tierCards] of []) {
			// render collapsible .tier-group-header ("Tier <tier> (<count>)") toggling state.collapsedTiers
			// if tier is not collapsed
			// render each card row with status badge ([G], [E], [S], [X]), "T<tier>" badge, title, active highlight, and single-click -> navigateToCard(id) + double-click -> navigateToCard(id, { lockRoot: true })
		}
	}

	// <~>
	// Converts inline Markdown (code spans, bold, italic, [[concept-id|label]] wikilinks,
	// paragraphs, bullet lists, and GFM pipe tables) into safe escaped HTML for the
	// Lesson Reader without pulling in an external Markdown library.
	// <~>
	function renderInlineMarkdown(text) {
		// escape HTML special characters (&, <, >, ", ')
		// replace inline code spans (`...`) with <code>...</code> before applying emphasis or wikilinks
		// replace [[concept-id]] and [[concept-id|label]] with clickable <a class="wikilink" data-concept-id="..."> using card title fallback when label is omitted
		// replace **bold** and *italic* spans with <strong> and <em>
		// return safe HTML string
	}

	function renderMarkdownBlockHtml(markdown) {
		// split markdown into paragraphs, bullet/numbered lists, and GFM pipe tables (header + separator + body rows)
		// render each segment into semantic HTML (<p>, <ul>/<ol>, <table>) calling renderInlineMarkdown on cell/line text
		// return combined HTML string
	}

	// <~>
	// Renders interactive lesson widgets declared in card.widgets ("diagram", "stepper",
	// "quiz") into self-contained DOM cards with live click handlers and local state.
	// <~>
	function createDiagramWidget(spec) {
		// create .widget-card container with title and optional caption
		// group spec.nodes by row/col/span into a clean CSS/SVG grid layout and compute node box centers
		// draw an SVG overlay with solid or dashed directional arrows and edge labels connecting from -> to nodes
		// apply tone styling (primary, blue, highlight, muted) to each node box
		// return DOM element
	}

	function createStepperWidget(widgetKey, spec) {
		// read current step index from state.stepperIndex[widgetKey] (clamped to 0..steps.length-1)
		// create .widget-card with title, "Prev" / "Step X of Y" / "Next" controls, step label, indexed .stepper-cells boxes (highlighting compare/found/muted states and top/bottom pointer badges), and step note footer
		// wire Prev/Next buttons to update state.stepperIndex[widgetKey] and re-render only this widget card in place
		// return DOM element
	}

	function createQuizWidget(widgetKey, spec) {
		// read selected option index from state.quizSelections[widgetKey] (undefined if unanswered)
		// create .widget-card with question prompt and clickable option buttons
		// on option click: store chosen index in state.quizSelections[widgetKey], highlight chosen/correct options, and reveal spec.explanation
		// return DOM element
	}

	// <~>
	// Renders the active concept card in the Lesson Reader pane: toolbar navigation,
	// metadata header, pre-parsed lesson blocks (headings, markdown, callouts, code
	// blocks with Copy button, display math, solution drawers, widgets), and footer chips.
	// <~>
	function renderLessonReader() {
		// update "< Back", "Forward >", and "^ Up" disabled states from navHistory/navIndex and lockedRootId
		// render clickable breadcrumb trail and "Locked Root" indicator (clicking locks activeCardId if different)
		// look up active card in state.cards; if missing, show centered empty state "Select a concept to begin reading." and return
		// render card header: domain · depth_tier · role eyebrow, status badge, h1 title, description lead, and #tag pills
		// if card.blocks is empty
		// render muted placeholder explaining this card is a skeleton/external stub with its prerequisite chips
		// else
		for (const block of []) {
			// dispatch block.type ("heading", "markdown", "callout", "code", "math", "diagram", "widget_ref", "solution_drawer") into corresponding DOM nodes
			// for "code": include header with language label and "Copy" button that copies code to clipboard and flashes "Copied" for 1.2s
			// for "widget_ref": look up card.widgets[block.widget_id] and mount createDiagramWidget, createStepperWidget, or createQuizWidget
			// for "solution_drawer": render native <details class="lesson-solution-drawer"> with <summary> and recursively rendered child blocks
		}
		// render footer sections for Prerequisites, Used By, and Related as clickable .chip-row buttons
		// attach delegated click listener on #reader-content so any .wikilink or concept chip calls navigateToCard(id)
	}

	// <~>
	// Resolves the Prerequisite Tree graph to display for state.lockedRootId: uses the
	// Python-precomputed Hasse graph directly when Hasse is enabled, or computes a raw
	// BFS/layered graph in JS when Hasse is unchecked, and adapts coordinates for
	// Basics Top -> Root Bottom or Radial Rings modes.
	// <~>
	function getActiveTreeGraph() {
		// if state.lockedRootId is null or missing from state.cards
		// return null
		// if state.prefs.useHasse is true and state.trees[state.lockedRootId] exists
		// clone precomputed graph nodes/layers/edges from state.trees[state.lockedRootId]
		// else
		// walk reachable prerequisites/composed_of from state.lockedRootId in JS without transitive reduction and assign layers
		// if state.prefs.treeStyle is "radial_rings"
		// position layer 0 at (0, 0) and distribute each outer layer evenly along concentric circles (radius = layer * 148)
		// else if state.prefs.treeDirection is "basics_top_root_bottom"
		// mirror node y coordinates vertically around max_layer so Outermost Basics sit at the top and Locked Root at the bottom
		// return layout graph object
	}

	// <~>
	// Computes the set of ancestor and descendant nodes/edges connected to the hovered
	// (or active) concept so hovering any node illuminates its full prerequisite chain.
	// <~>
	function computeHighlightPath(graph, focusId) {
		// if focusId is not in graph.nodes
		// return empty nodes and edges sets
		// walk upward through parent_ids and downward through child_ids via two small BFS passes
		// return { nodes: Set, edges: Set }
	}

	// <~>
	// Renders the Prerequisite Tree pane in Layered Tree, Radial Rings, or Outline Tree
	// mode with horizontal layer bands ("Locked Root", "Layer N", "Outermost Basics"),
	// curved SVG edges, hover path highlighting, single-click select, and double-click lock root.
	// <~>
	function renderPrerequisiteTree(shouldCenter = false) {
		// call getActiveTreeGraph(); update header ("Locked: <title>", "<N> nodes · <L> layers") and control button active states
		// if state.prefs.treeStyle is "outline_tree"
		// hide #tree-canvas-wrap, show #tree-outline-wrap, and render an indented collapsible list of prerequisites from root down to leaves
		// return early
		// show #tree-canvas-wrap and hide #tree-outline-wrap
		// compute bounding box of all graph nodes; if shouldCenter is true, fit/center panX, panY, and zoom inside canvas viewport (clamped to 0.35..2.0)
		// compute highlight path for hoveredTreeNodeId || activeCardId
		// build SVG viewport group transformed by translate(panX, panY) scale(zoom)
		// draw horizontal layer bands ("Locked Root", "Layer 1..N", "Outermost Basics") when in layered_tree mode
		// draw cubic Bezier SVG paths for all edges (highlighting edges in highlightPath and marking cycle_edges dashed)
		for (const node of []) {
			// draw rounded SVG rect + centered truncated title text styled by role (root amber, active accent, leaf green, path blue, default)
			// attach mouseenter/mouseleave (update hoveredTreeNodeId), click (navigateToCard), and dblclick (navigateToCard with lockRoot: true)
		}
	}

	function wireTreeCanvasPanZoom() {
		// attach pointerdown/pointermove/pointerup on #tree-canvas-wrap to pan panX/panY smoothly (ignoring drag distances < 4px so clicks stay crisp)
		// attach wheel handler on #tree-canvas-wrap to zoom toward cursor position within 0.35..2.0
		// wire "Center" button, style buttons ("Layered Tree", "Radial Rings", "Outline Tree"), direction toggle, and "Direct Edges (Hasse)" checkbox
	}

	// <~>
	// Updates the bottom status bar with active map folder name, card count, locked
	// root id, and active card id.
	// <~>
	function renderStatusBar() {
		// format "Map: <name> | Cards: <count> | Locked Root: <root> | Active: <active>" into #status-text
	}

	// <~>
	// Bootstraps the studio on DOMContentLoaded: loads persisted prefs, validates
	// window.CONCEPT_MAP_DATA, wires all global controls and keyboard shortcuts, and
	// renders the initial concept map immediately.
	// <~>
	function init() {
		// call loadPrefs() and applyThemeAndTypography()
		// read window.CONCEPT_MAP_DATA; if missing or empty maps, show clear instructions ("Run ./run-web.sh to build web/data.js") in reader pane and return
		// populate state.maps and map selector dropdown
		// wire top-bar theme toggle, Font Settings popover inputs/sliders/reset, File Browser search/filter/sort/flat controls, reader Back/Forward/Up buttons, pane drag/resize, and tree pan/zoom
		// wire keyboard shortcuts: Alt+Left / Alt+Right for Back/Forward, "/" to focus search input, Escape to close Font Settings popover
		// call applyPaneLayout() and selectMap(0)
	}

	document.addEventListener("DOMContentLoaded", init);
})();
