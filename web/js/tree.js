// <~>
// Renders the Prerequisite Tree pane in Layered Tree, Radial Rings, or Outline
// mode with Hasse vs All Edges toggle, hover path highlighting, click-to-navigate,
// and mouse/wheel pan and zoom. Extracted from web/app.js.
// <~>

import { $, SVG_NS, state, statusCode, truncateText } from "./state.js";

export function buildRawTreeGraphInJs(rootId) {
	// move exact implementation from web/app.js :: buildRawTreeGraphInJs
}

export function getActiveTreeGraph() {
	// move exact implementation from web/app.js :: getActiveTreeGraph
}

export function computeHighlightPath(graph, focusId) {
	// move exact implementation from web/app.js :: computeHighlightPath
}

export function renderOutlineTree(graph, onNavigate) {
	// move exact implementation from web/app.js :: renderOutlineTree
	// route outline node clicks to onNavigate(id)
}

export function renderPrerequisiteTree(
	shouldCenter = false,
	onNavigate = null,
) {
	// move exact implementation from web/app.js :: renderPrerequisiteTree
	// route SVG node clicks to onNavigate(id) when provided
}

export function wireTreeCanvasPanZoom() {
	// move exact implementation from web/app.js :: wireTreeCanvasPanZoom
}
