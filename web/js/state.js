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
	sans: '"Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
	serif: '"Charter", "Georgia", "Liberation Serif", "DejaVu Serif", serif',
	georgia: '"Georgia", "Charter", "Times New Roman", serif',
};

export const DEFAULT_PREFS = {
	theme: "dark",
	uiFont: "system",
	lessonFont: "auto",
	uiSize: 14,
	lessonSize: 17.5,
	lessonLineHeight: 1.58,
	treeSize: 13,
	lessonMaxWidth: 62,
	paneOrder: ["browser", "reader", "tree"],
	paneVisible: { browser: true, reader: true, tree: true },
	paneWidths: { browser: 23, reader: 47, tree: 30 },
	sortMode: "tier_asc",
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
	hexSelectedIndex: {},
	focusMode: false,
	focusSavedPaneVisible: null,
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

		// Migrate legacy px reading widths (e.g. 560..920) to ch bounds [50, 78].
		const rawWidth = Number(merged.lessonMaxWidth);
		if (!Number.isFinite(rawWidth) || rawWidth > 100) {
			merged.lessonMaxWidth = DEFAULT_PREFS.lessonMaxWidth;
		} else {
			merged.lessonMaxWidth = Math.max(50, Math.min(78, Math.round(rawWidth)));
		}

		const rawLineHeight = Number(merged.lessonLineHeight);
		if (!Number.isFinite(rawLineHeight)) {
			merged.lessonLineHeight = DEFAULT_PREFS.lessonLineHeight;
		} else {
			merged.lessonLineHeight = Number(
				Math.max(1.4, Math.min(1.85, rawLineHeight)).toFixed(2),
			);
		}

		if (
			merged.lessonFont !== "auto" &&
			!Object.hasOwn(LESSON_FONTS, merged.lessonFont)
		) {
			merged.lessonFont = DEFAULT_PREFS.lessonFont;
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
	if (prefs.lessonFont && prefs.lessonFont !== "auto" && LESSON_FONTS[prefs.lessonFont]) {
		root.style.setProperty("--lesson-font", LESSON_FONTS[prefs.lessonFont]);
	} else {
		root.style.removeProperty("--lesson-font");
	}
	root.style.setProperty("--ui-size", `${prefs.uiSize}px`);
	root.style.setProperty("--lesson-size", `${prefs.lessonSize}px`);
	root.style.setProperty(
		"--lesson-line-height",
		String(prefs.lessonLineHeight ?? DEFAULT_PREFS.lessonLineHeight),
	);
	root.style.setProperty("--tree-size", `${prefs.treeSize}px`);
	root.style.setProperty("--lesson-max-width", `${prefs.lessonMaxWidth}ch`);

	const themeBtn = $("theme-toggle-btn");
	if (themeBtn) {
		themeBtn.textContent = prefs.theme === "paper" ? "Dark" : "Paper";
	}

	const uiFontEl = $("pref-ui-font");
	const lessonFontEl = $("pref-lesson-font");
	const uiSizeEl = $("pref-ui-size");
	const lessonSizeEl = $("pref-lesson-size");
	const lineHeightEl = $("pref-lesson-line-height");
	const treeSizeEl = $("pref-tree-size");
	const widthEl = $("pref-lesson-width");

	if (uiFontEl) uiFontEl.value = prefs.uiFont;
	if (lessonFontEl) lessonFontEl.value = prefs.lessonFont || "auto";
	if (uiSizeEl) uiSizeEl.value = String(prefs.uiSize);
	if (lessonSizeEl) lessonSizeEl.value = String(prefs.lessonSize);
	if (lineHeightEl) {
		lineHeightEl.value = String(
			prefs.lessonLineHeight ?? DEFAULT_PREFS.lessonLineHeight,
		);
	}
	if (treeSizeEl) treeSizeEl.value = String(prefs.treeSize);
	if (widthEl) widthEl.value = String(prefs.lessonMaxWidth);

	const valUi = $("val-ui-size");
	const valLesson = $("val-lesson-size");
	const valLineHeight = $("val-lesson-line-height");
	const valTree = $("val-tree-size");
	const valWidth = $("val-lesson-width");
	if (valUi) valUi.textContent = `${prefs.uiSize}px`;
	if (valLesson) valLesson.textContent = `${prefs.lessonSize}px`;
	if (valLineHeight) {
		valLineHeight.textContent = Number(
			prefs.lessonLineHeight ?? DEFAULT_PREFS.lessonLineHeight,
		).toFixed(2);
	}
	if (valTree) valTree.textContent = `${prefs.treeSize}px`;
	if (valWidth) valWidth.textContent = `${prefs.lessonMaxWidth}ch`;
}
