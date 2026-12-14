// <~>
// Holds shared application constants, mutable studio state, DOM helpers, and
// preference persistence/theme application. Extracted from the top section of
// web/app.js so all sibling ES modules share one source of truth.
// <~>

export const STORAGE_KEY = "concept_map_studio_prefs_v1";
export const SVG_NS = "http://www.w3.org/2000/svg";

export const PANE_LABELS = {
	browser: "File Browser",
	reader: "Lesson Reader",
	tree: "Prerequisite Tree",
};

export const UI_FONTS = {
	system: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
	inter: '"Inter", "Roboto", system-ui, -apple-system, sans-serif',
	mono: '"JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, Menlo, monospace',
};

export const LESSON_FONTS = {
	serif: '"Charter", "Georgia", "Liberation Serif", "DejaVu Serif", serif',
	sans: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
	georgia: '"Georgia", "Charter", "Times New Roman", serif',
};

export const DEFAULT_PREFS = {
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

export const state = {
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
	prefs: null,
};

export const $ = (id) => document.getElementById(id);

export function cloneDefaultPrefs() {
	// move exact implementation from web/app.js :: cloneDefaultPrefs
}

export function escapeHtml(text) {
	// move exact implementation from web/app.js :: escapeHtml
}

export function statusCode(card) {
	// move exact implementation from web/app.js :: statusCode
}

export function truncateText(text, maxChars) {
	// move exact implementation from web/app.js :: truncateText
}

export function loadPrefs() {
	// move exact implementation from web/app.js :: loadPrefs
}

export function savePrefs() {
	// move exact implementation from web/app.js :: savePrefs
}

export function applyThemeAndTypography() {
	// move exact implementation from web/app.js :: applyThemeAndTypography
}
