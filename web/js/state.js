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
	// <~> Removed statusFilter default now that status filter chips are retired; loadPrefs stays tolerant of older saved prefs. <~>
	flatMode: false,
	treeStyle: "layered_tree",
	treeDirection: "root_top_basics_bottom",
	useHasse: true,
};

export function cloneDefaultPrefs() {
	return {
		...DEFAULT_PREFS,
		paneOrder: [...DEFAULT_PREFS.paneOrder],
		paneVisible: { ...DEFAULT_PREFS.paneVisible },
		paneWidths: { ...DEFAULT_PREFS.paneWidths },
	};
}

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
	prefs: cloneDefaultPrefs(),
};

export const $ = (id) => document.getElementById(id);

export function escapeHtml(text) {
	return String(text ?? "")
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;")
		.replace(/'/g, "&#39;");
}

export function statusCode(card) {
	if (card.is_external || card.status === "external_stub") return "X";
	if (card.status === "edited") return "E";
	if (card.status === "generated") return "G";
	return "S";
}

export function truncateText(text, maxChars) {
	if (!text || text.length <= maxChars) return text || "";
	return `${text.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function loadPrefs() {
	try {
		const raw = window.localStorage.getItem(STORAGE_KEY);
		if (!raw) return;
		const parsed = JSON.parse(raw);
		if (!parsed || typeof parsed !== "object") return;

		const merged = {
			...cloneDefaultPrefs(),
			...parsed,
			paneVisible: {
				...DEFAULT_PREFS.paneVisible,
				...(parsed.paneVisible || {}),
			},
			paneWidths: {
				...DEFAULT_PREFS.paneWidths,
				...(parsed.paneWidths || {}),
			},
		};

		const validOrder =
			Array.isArray(merged.paneOrder) &&
			merged.paneOrder.length === 3 &&
			["browser", "reader", "tree"].every((id) =>
				merged.paneOrder.includes(id),
			);
		if (!validOrder) {
			merged.paneOrder = [...DEFAULT_PREFS.paneOrder];
		}

		state.prefs = merged;
	} catch {
		state.prefs = cloneDefaultPrefs();
	}
}

export function savePrefs() {
	try {
		window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state.prefs));
	} catch {
		// Ignore storage quota or private-mode restrictions.
	}
}

export function applyThemeAndTypography() {
	const root = document.documentElement;
	const prefs = state.prefs;
	root.dataset.theme = prefs.theme === "paper" ? "paper" : "dark";

	root.style.setProperty(
		"--ui-font",
		UI_FONTS[prefs.uiFont] || UI_FONTS.system,
	);
	root.style.setProperty(
		"--lesson-font",
		LESSON_FONTS[prefs.lessonFont] || LESSON_FONTS.serif,
	);
	root.style.setProperty("--ui-size", `${prefs.uiSize}px`);
	root.style.setProperty("--lesson-size", `${prefs.lessonSize}px`);
	root.style.setProperty("--tree-size", `${prefs.treeSize}px`);
	root.style.setProperty("--lesson-max-width", `${prefs.lessonMaxWidth}px`);

	const themeBtn = $("theme-toggle-btn");
	if (themeBtn) {
		themeBtn.textContent = prefs.theme === "paper" ? "Dark" : "Paper";
	}

	const uiFontEl = $("pref-ui-font");
	const lessonFontEl = $("pref-lesson-font");
	const uiSizeEl = $("pref-ui-size");
	const lessonSizeEl = $("pref-lesson-size");
	const treeSizeEl = $("pref-tree-size");
	const widthEl = $("pref-lesson-width");

	if (uiFontEl) uiFontEl.value = prefs.uiFont;
	if (lessonFontEl) lessonFontEl.value = prefs.lessonFont;
	if (uiSizeEl) uiSizeEl.value = String(prefs.uiSize);
	if (lessonSizeEl) lessonSizeEl.value = String(prefs.lessonSize);
	if (treeSizeEl) treeSizeEl.value = String(prefs.treeSize);
	if (widthEl) widthEl.value = String(prefs.lessonMaxWidth);

	const valUi = $("val-ui-size");
	const valLesson = $("val-lesson-size");
	const valTree = $("val-tree-size");
	const valWidth = $("val-lesson-width");
	if (valUi) valUi.textContent = `${prefs.uiSize}px`;
	if (valLesson) valLesson.textContent = `${prefs.lessonSize}px`;
	if (valTree) valTree.textContent = `${prefs.treeSize}px`;
	if (valWidth) valWidth.textContent = `${prefs.lessonMaxWidth}px`;
}
