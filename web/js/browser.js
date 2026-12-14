// <~>
// Renders the File Browser pane: tier-grouped collapsible sections or flat list,
// search/status filtering, sorting, and click-to-navigate concept rows.
// Extracted from web/app.js.
// <~>

import { $, state, statusCode } from "./state.js";

export function createConceptRow(card, onNavigate) {
	// move exact implementation from web/app.js :: createConceptRow
	// call onNavigate(card.id) on click instead of referencing a global navigateToCard
}

export function renderFileBrowser(onNavigate) {
	// move exact implementation from web/app.js :: renderFileBrowser
	// pass onNavigate through to createConceptRow
}
