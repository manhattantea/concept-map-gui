import { renderFileBrowser } from "./browser.js";
import {
	applyPaneLayout,
	syncMobileTabs,
	wirePaneDragAndResize,
} from "./layout.js";
import { fetchInitialBundle, wireMapLoaderControls } from "./loader.js";
import { renderLessonReader } from "./reader.js";
import {
	$,
	DEFAULT_PREFS,
	applyThemeAndTypography,
	cloneDefaultPrefs,
	loadPrefs,
	savePrefs,
	state,
} from "./state.js";
import { renderPrerequisiteTree, wireTreeCanvasPanZoom } from "./tree.js";

function handleTreeResize(shouldCenter = false) {
	renderPrerequisiteTree(shouldCenter, navigateToCard);
}

function applyBundle(bundle, preferredMapName = null) {
	const previousName = state.maps[state.activeMapIndex]?.name || null;
	state.maps = Array.isArray(bundle?.maps) ? bundle.maps : [];

	const mapSelect = $("map-select");
	if (mapSelect) {
		mapSelect.innerHTML = "";
		state.maps.forEach((m, idx) => {
			const opt = document.createElement("option");
			opt.value = String(idx);
			opt.textContent = `${m.name} (${Object.keys(m.cards || {}).length})`;
			mapSelect.appendChild(opt);
		});
	}

	if (!state.maps.length) {
		state.cards = {};
		state.trees = {};
		state.activeCardId = null;
		state.lockedRootId = null;
		state.navHistory = [];
		state.navIndex = -1;

		renderFileBrowser(navigateToCard);
		renderPrerequisiteTree(false, navigateToCard);

		const content = $("reader-content");
		if (content) {
			content.innerHTML = "";
			const wrap = document.createElement("div");
			wrap.className = "reader-empty";

			const heading = document.createElement("h2");
			heading.textContent = "No concept map loaded yet";

			const hint = document.createElement("p");
			hint.textContent =
				"Drop concept-map-sample.zip anywhere on this window, or place it next to the .exe.";

			const actions = document.createElement("div");
			actions.className = "reader-empty-actions";

			const zipBtn = document.createElement("button");
			zipBtn.type = "button";
			zipBtn.className = "chrome-btn primary-btn";
			zipBtn.textContent = "Open .zip";
			zipBtn.addEventListener("click", () => $("zip-file-input")?.click());

			const folderBtn = document.createElement("button");
			folderBtn.type = "button";
			folderBtn.className = "chrome-btn";
			folderBtn.textContent = "Open Folder";
			folderBtn.addEventListener("click", () =>
				$("folder-file-input")?.click(),
			);

			actions.append(zipBtn, folderBtn);
			wrap.append(heading, hint, actions);
			content.appendChild(wrap);
		}
		renderStatusBar("Ready — drop a .zip or click Open Map");
		return;
	}

	let targetIndex = 0;
	if (preferredMapName) {
		const idx = state.maps.findIndex((m) => m.name === preferredMapName);
		if (idx >= 0) targetIndex = idx;
	} else if (previousName) {
		const idx = state.maps.findIndex((m) => m.name === previousName);
		if (idx >= 0) targetIndex = idx;
	}
	selectMap(targetIndex);
}

function selectMap(mapIndex) {
	if (!state.maps.length) return;
	const clamped = Math.max(0, Math.min(state.maps.length - 1, mapIndex));
	state.activeMapIndex = clamped;

	const map = state.maps[clamped];
	state.cards = map.cards || {};
	state.trees = map.trees || {};
	state.hoveredTreeNodeId = null;
	state.collapsedTiers.clear();

	const cardIds = Object.keys(state.cards).sort();
	const initialRoot =
		map.default_root_id && state.cards[map.default_root_id]
			? map.default_root_id
			: cardIds[0] || null;

	state.lockedRootId = initialRoot;
	state.activeCardId = initialRoot;
	state.navHistory = initialRoot ? [initialRoot] : [];
	state.navIndex = initialRoot ? 0 : -1;

	const mapSelect = $("map-select");
	if (mapSelect) mapSelect.value = String(clamped);

	renderFileBrowser(navigateToCard);
	renderLessonReader(navigateToCard);
	renderPrerequisiteTree(true, navigateToCard);
	renderStatusBar();
}

function navigateToCard(targetCardId, options = {}) {
	if (!targetCardId || !state.cards[targetCardId]) return;

	if (
		options.recordHistory !== false &&
		targetCardId !== state.navHistory[state.navIndex]
	) {
		state.navHistory = state.navHistory.slice(0, state.navIndex + 1);
		state.navHistory.push(targetCardId);
		state.navIndex = state.navHistory.length - 1;
	}

	state.activeCardId = targetCardId;
	const rootChanged = Boolean(options.lockRoot) || state.lockedRootId === null;
	if (rootChanged) {
		state.lockedRootId = targetCardId;
	}

	if (window.innerWidth <= 900 && options.switchToReader !== false) {
		state.mobileActivePane = "reader";
		syncMobileTabs();
	}

	const readerScroll = $("reader-scroll");
	if (readerScroll) readerScroll.scrollTop = 0;

	renderFileBrowser(navigateToCard);
	renderLessonReader(navigateToCard);
	renderPrerequisiteTree(rootChanged, navigateToCard);
	renderStatusBar();
}

function renderStatusBar(customMessage = null) {
	const statusEl = $("status-text");
	if (!statusEl) return;
	if (customMessage !== null) {
		statusEl.textContent = customMessage;
		return;
	}
	const map = state.maps[state.activeMapIndex];
	const mapName = map ? map.name : "none";
	const cardCount = Object.keys(state.cards).length;
	const rootId = state.lockedRootId || "—";
	const activeId = state.activeCardId || "—";
	statusEl.textContent = `Map: ${mapName} | Cards: ${cardCount} | Locked Root: ${rootId} | Active: ${activeId}`;
}

function wireGlobalControls() {
	$("theme-toggle-btn")?.addEventListener("click", () => {
		state.prefs.theme = state.prefs.theme === "dark" ? "paper" : "dark";
		applyThemeAndTypography();
		savePrefs();
	});

	const fontBtn = $("font-settings-btn");
	const fontPopover = $("font-popover");
	const closePopover = () => {
		if (!fontPopover) return;
		fontPopover.hidden = true;
		fontBtn?.setAttribute("aria-expanded", "false");
	};

	fontBtn?.addEventListener("click", (ev) => {
		ev.stopPropagation();
		if (!fontPopover) return;
		const nextHidden = !fontPopover.hidden;
		fontPopover.hidden = nextHidden;
		fontBtn.setAttribute("aria-expanded", String(!nextHidden));
	});
	$("font-popover-close")?.addEventListener("click", closePopover);
	document.addEventListener("click", (ev) => {
		if (
			fontPopover &&
			!fontPopover.hidden &&
			!fontPopover.contains(ev.target) &&
			ev.target !== fontBtn
		) {
			closePopover();
		}
	});

	const bindPrefInput = (id, key, isNumber) => {
		$(id)?.addEventListener("input", (ev) => {
			state.prefs[key] = isNumber ? Number(ev.target.value) : ev.target.value;
			applyThemeAndTypography();
			savePrefs();
		});
	};
	bindPrefInput("pref-ui-font", "uiFont", false);
	bindPrefInput("pref-lesson-font", "lessonFont", false);
	bindPrefInput("pref-ui-size", "uiSize", true);
	bindPrefInput("pref-lesson-size", "lessonSize", true);
	bindPrefInput("pref-tree-size", "treeSize", true);
	bindPrefInput("pref-lesson-width", "lessonMaxWidth", true);

	$("pref-reset-btn")?.addEventListener("click", () => {
		state.prefs.uiFont = DEFAULT_PREFS.uiFont;
		state.prefs.lessonFont = DEFAULT_PREFS.lessonFont;
		state.prefs.uiSize = DEFAULT_PREFS.uiSize;
		state.prefs.lessonSize = DEFAULT_PREFS.lessonSize;
		state.prefs.treeSize = DEFAULT_PREFS.treeSize;
		state.prefs.lessonMaxWidth = DEFAULT_PREFS.lessonMaxWidth;
		applyThemeAndTypography();
		savePrefs();
	});

	$("map-select")?.addEventListener("change", (ev) => {
		selectMap(Number(ev.target.value));
	});

	$("browser-search")?.addEventListener("input", (ev) => {
		state.filterText = ev.target.value;
		renderFileBrowser(navigateToCard);
	});

	document.querySelectorAll(".status-chips .filter-chip").forEach((chip) => {
		chip.addEventListener("click", () => {
			state.prefs.statusFilter = chip.dataset.status;
			document
				.querySelectorAll(".status-chips .filter-chip")
				.forEach((c) => c.classList.toggle("active", c === chip));
			savePrefs();
			renderFileBrowser(navigateToCard);
		});
	});

	const sortSelect = $("sort-select");
	if (sortSelect) {
		sortSelect.value = state.prefs.sortMode;
		sortSelect.addEventListener("change", (ev) => {
			state.prefs.sortMode = ev.target.value;
			savePrefs();
			renderFileBrowser(navigateToCard);
		});
	}

	const flatCheck = $("flat-mode-checkbox");
	if (flatCheck) {
		flatCheck.checked = Boolean(state.prefs.flatMode);
		flatCheck.addEventListener("change", (ev) => {
			state.prefs.flatMode = Boolean(ev.target.checked);
			savePrefs();
			renderFileBrowser(navigateToCard);
		});
	}

	$("nav-back-btn")?.addEventListener("click", () => {
		if (state.navIndex > 0) {
			state.navIndex -= 1;
			navigateToCard(state.navHistory[state.navIndex], {
				recordHistory: false,
			});
		}
	});

	$("nav-forward-btn")?.addEventListener("click", () => {
		if (state.navIndex < state.navHistory.length - 1) {
			state.navIndex += 1;
			navigateToCard(state.navHistory[state.navIndex], {
				recordHistory: false,
			});
		}
	});

	$("nav-up-btn")?.addEventListener("click", () => {
		const card = state.activeCardId ? state.cards[state.activeCardId] : null;
		const parentId = card?.used_by?.find((id) => Boolean(state.cards[id]));
		if (parentId) {
			navigateToCard(parentId);
		} else if (
			state.lockedRootId &&
			state.lockedRootId !== state.activeCardId
		) {
			navigateToCard(state.lockedRootId);
		}
	});

	$("lock-root-btn")?.addEventListener("click", () => {
		if (state.activeCardId) {
			navigateToCard(state.activeCardId, {
				recordHistory: false,
				lockRoot: true,
			});
		}
	});

	$("reader-content")?.addEventListener("click", (ev) => {
		const target = ev.target.closest("[data-concept-id]");
		if (!target) return;
		ev.preventDefault();
		const conceptId = target.dataset.conceptId;
		if (conceptId) navigateToCard(conceptId);
	});

	document.addEventListener("keydown", (ev) => {
		if (ev.key === "Escape") {
			closePopover();
			const viewMenu = $("view-menu-dropdown");
			if (viewMenu) viewMenu.hidden = true;
			return;
		}
		if (ev.altKey && ev.key === "ArrowLeft") {
			ev.preventDefault();
			$("nav-back-btn")?.click();
			return;
		}
		if (ev.altKey && ev.key === "ArrowRight") {
			ev.preventDefault();
			$("nav-forward-btn")?.click();
			return;
		}
		if (
			ev.key === "/" &&
			document.activeElement?.tagName !== "INPUT" &&
			document.activeElement?.tagName !== "TEXTAREA" &&
			document.activeElement?.tagName !== "SELECT"
		) {
			ev.preventDefault();
			$("browser-search")?.focus();
		}
	});
}

async function init() {
	state.prefs = cloneDefaultPrefs();
	loadPrefs();
	applyThemeAndTypography();

	document.querySelectorAll(".status-chips .filter-chip").forEach((chip) => {
		chip.classList.toggle(
			"active",
			chip.dataset.status === state.prefs.statusFilter,
		);
	});

	wireGlobalControls();
	wirePaneDragAndResize(handleTreeResize);
	wireTreeCanvasPanZoom(navigateToCard);
	wireMapLoaderControls({
		onBundleLoaded: (bundle, selectedMapName) =>
			applyBundle(bundle, selectedMapName),
		onStatusMessage: (msg) => renderStatusBar(msg),
	});
	applyPaneLayout(handleTreeResize);

	const bundle = await fetchInitialBundle();
	applyBundle(bundle);
}

document.addEventListener("DOMContentLoaded", init);
