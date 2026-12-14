// <~>
// Main ES module entry point for Concept Map Studio. Connects state, layout,
// file browser, lesson reader, prerequisite tree, and map loader into one clean
// startup and navigation loop. Replaces the monolithic IIFE in web/app.js.
// <~>

import { renderFileBrowser } from "./browser.js";
import {
	applyPaneLayout,
	renderViewMenu,
	syncMobileTabs,
	wirePaneDragAndResize,
} from "./layout.js";
import { fetchInitialBundle, wireMapLoaderControls } from "./loader.js";
import { renderLessonReader } from "./reader.js";
import {
	$,
	applyThemeAndTypography,
	cloneDefaultPrefs,
	loadPrefs,
	savePrefs,
	state,
} from "./state.js";
import { renderPrerequisiteTree, wireTreeCanvasPanZoom } from "./tree.js";

// <~>
// Populates #map-select from a newly loaded BundlePayload, renders the friendly
// empty-state CTA when zero maps exist, or activates the requested/first map.
// <~>
function applyBundle(bundle, preferredMapName = null) {
	// store state.maps = Array.isArray(bundle?.maps) ? bundle.maps : []
	// rebuild #map-select <option> list showing "<name> (<cardCount>)"
	// if state.maps is empty
	// clear state.cards, state.trees, state.activeCardId, state.lockedRootId
	// render empty-state card inside #reader-content with heading "No concept map loaded yet",
	// short hint ("Drop concept-map-sample.zip anywhere on this window, or place it next to the .exe."),
	// and two primary buttons ("Open .zip", "Open Folder") wired to #zip-file-input and #folder-file-input
	// render empty browser list and clear status bar to "Ready — drop a .zip or click Open Map"
	// return early
	// find index of preferredMapName in state.maps (fallback to previous active map or 0)
	// call selectMap(targetIndex)
}

function selectMap(mapIndex) {
	// move exact implementation from web/app.js :: selectMap
	// pass navigateToCard callback to renderFileBrowser, renderLessonReader, and renderPrerequisiteTree
}

function navigateToCard(targetCardId, options = {}) {
	// move exact implementation from web/app.js :: navigateToCard
	// pass navigateToCard callback to renderFileBrowser, renderLessonReader, and renderPrerequisiteTree
}

function renderStatusBar(customMessage = null) {
	// if customMessage is provided, set #status-text to customMessage and return
	// otherwise move exact implementation from web/app.js :: renderStatusBar
}

function wireGlobalControls() {
	// move exact implementation from web/app.js :: wireGlobalControls
	// pass navigateToCard and layout callbacks to child modules
}

async function init() {
	// initialize state.prefs via cloneDefaultPrefs() then loadPrefs() and applyThemeAndTypography()
	// sync status filter chip active states from state.prefs.statusFilter
	// wire global controls, pane drag/resize, tree pan/zoom, and map loader controls
	// apply initial pane layout
	// await fetchInitialBundle() and pass result to applyBundle(bundle)
}

document.addEventListener("DOMContentLoaded", init);
