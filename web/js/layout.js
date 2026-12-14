// <~>
// Manages the 3-pane studio layout: responsive mobile tabs, pane visibility and
// ordering, View menu dropdown, drag-to-swap pane headers, and splitter resizing.
// Extracted from web/app.js to isolate layout mechanics from content rendering.
// <~>

import { $, PANE_LABELS, savePrefs, state } from "./state.js";

export function syncMobileTabs() {
	// move exact implementation from web/app.js :: syncMobileTabs
}

export function getVisiblePanesInOrder() {
	// move exact implementation from web/app.js :: getVisiblePanesInOrder
}

export function applyPaneLayout(onTreeResize) {
	// move exact implementation from web/app.js :: applyPaneLayout
	// invoke onTreeResize() instead of direct renderPrerequisiteTree() so layout stays decoupled from tree.js
}

export function renderViewMenu(onLayoutChange) {
	// move exact implementation from web/app.js :: renderViewMenu
	// call onLayoutChange() when toggling pane visibility or resetting layout
}

export function wirePaneDragAndResize(onTreeResize) {
	// move exact implementation from web/app.js :: wirePaneDragAndResize
	// forward onTreeResize callback to applyPaneLayout and resize end handlers
}
