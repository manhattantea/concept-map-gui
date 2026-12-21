import { $, DEFAULT_PREFS, PANE_LABELS, savePrefs, state } from "./state.js";

export function syncMobileTabs() {
	document.querySelectorAll(".studio-pane").forEach((pane) => {
		pane.classList.toggle(
			"mobile-active",
			pane.dataset.pane === state.mobileActivePane,
		);
	});
	document.querySelectorAll(".mobile-tab-btn").forEach((btn) => {
		btn.classList.toggle(
			"active",
			btn.dataset.mobilePane === state.mobileActivePane,
		);
	});
}

export function getVisiblePanesInOrder() {
	if (state.focusMode) {
		return ["reader"];
	}
	return state.prefs.paneOrder.filter(
		(id) => state.prefs.paneVisible[id] !== false,
	);
}

export function syncFocusModeUI() {
	const active = Boolean(state.focusMode);
	document.body.classList.toggle("focus-mode", active);
	const focusBtn = $("focus-mode-btn");
	if (focusBtn) {
		focusBtn.classList.toggle("active", active);
		focusBtn.setAttribute("aria-pressed", String(active));
		focusBtn.textContent = active ? "Exit Focus" : "Focus";
	}
}

export function toggleFocusMode(onTreeResize) {
	if (!state.focusMode) {
		state.focusSavedPaneVisible = { ...state.prefs.paneVisible };
		state.focusMode = true;
		state.mobileActivePane = "reader";
		applyPaneLayout(onTreeResize);
	} else {
		state.focusMode = false;
		if (state.focusSavedPaneVisible) {
			state.prefs.paneVisible = { ...state.focusSavedPaneVisible };
			state.focusSavedPaneVisible = null;
		}
		applyPaneLayout(onTreeResize);
		onTreeResize?.(true);
	}
}

export function applyPaneLayout(onTreeResize) {
	const workspace = $("studio-workspace");
	if (!workspace) return;

	let visible = getVisiblePanesInOrder();
	if (visible.length === 0) {
		state.prefs.paneVisible.reader = true;
		visible = ["reader"];
	}

	const paneEls = {
		browser: $("pane-browser"),
		reader: $("pane-reader"),
		tree: $("pane-tree"),
	};
	const splitters = [$("splitter-1"), $("splitter-2")];

	let totalWidth = 0;
	for (const id of visible) {
		totalWidth += Number(state.prefs.paneWidths[id]) || 33.33;
	}
	if (totalWidth <= 0) totalWidth = 100;

	const fragment = document.createDocumentFragment();
	let splitterIdx = 0;

	for (const id of state.prefs.paneOrder) {
		const paneEl = paneEls[id];
		if (!paneEl) continue;
		const isVisible = state.focusMode
			? id === "reader"
			: state.prefs.paneVisible[id] !== false;
		paneEl.hidden = !isVisible;
		if (isVisible) {
			const pct =
				((Number(state.prefs.paneWidths[id]) || 33.33) / totalWidth) * 100;
			paneEl.style.flex = `0 0 ${pct.toFixed(3)}%`;
			fragment.appendChild(paneEl);

			const isLastVisible = id === visible[visible.length - 1];
			if (!isLastVisible && splitterIdx < splitters.length) {
				const sp = splitters[splitterIdx++];
				sp.hidden = false;
				fragment.appendChild(sp);
			}
		}
	}

	for (const id of state.prefs.paneOrder) {
		const paneEl = paneEls[id];
		if (paneEl && paneEl.hidden) {
			fragment.appendChild(paneEl);
		}
	}
	while (splitterIdx < splitters.length) {
		const sp = splitters[splitterIdx++];
		sp.hidden = true;
		fragment.appendChild(sp);
	}

	workspace.appendChild(fragment);
	syncFocusModeUI();
	syncMobileTabs();
	renderViewMenu(onTreeResize);
}

export function renderViewMenu(onLayoutChange) {
	const menu = $("view-menu-dropdown");
	if (!menu) return;
	menu.innerHTML = "";

	for (const id of ["browser", "reader", "tree"]) {
		const visible = state.focusMode
			? id === "reader"
			: state.prefs.paneVisible[id] !== false;
		const btn = document.createElement("button");
		btn.type = "button";
		btn.className = "view-menu-item";
		btn.textContent = `${visible ? "✓ " : "   "}${PANE_LABELS[id]}`;
		btn.addEventListener("click", () => {
			if (state.focusMode) {
				if (id === "reader") return;
				state.focusMode = false;
				state.focusSavedPaneVisible = null;
				state.prefs.paneVisible = {
					browser: id === "browser",
					reader: true,
					tree: id === "tree",
				};
				applyPaneLayout(onLayoutChange);
				savePrefs();
				onLayoutChange?.(true);
				return;
			}
			const currentlyVisible = getVisiblePanesInOrder();
			if (visible && currentlyVisible.length <= 1) return;
			state.prefs.paneVisible[id] = !visible;
			applyPaneLayout(onLayoutChange);
			savePrefs();
			onLayoutChange?.(false);
		});
		menu.appendChild(btn);
	}

	const sep = document.createElement("div");
	sep.className = "view-menu-sep";
	menu.appendChild(sep);

	const resetBtn = document.createElement("button");
	resetBtn.type = "button";
	resetBtn.className = "view-menu-item";
	resetBtn.textContent = "Reset Layout";
	resetBtn.addEventListener("click", () => {
		state.focusMode = false;
		state.focusSavedPaneVisible = null;
		state.prefs.paneOrder = [...DEFAULT_PREFS.paneOrder];
		state.prefs.paneVisible = { ...DEFAULT_PREFS.paneVisible };
		state.prefs.paneWidths = { ...DEFAULT_PREFS.paneWidths };
		applyPaneLayout(onLayoutChange);
		savePrefs();
		onLayoutChange?.(true);
		menu.hidden = true;
		$("view-menu-btn")?.setAttribute("aria-expanded", "false");
	});
	menu.appendChild(resetBtn);
}

export function closeTopBarMenus(exceptMenuId = null) {
	const pairs = [
		["view-menu-dropdown", "view-menu-btn"],
		["open-map-dropdown", "open-map-btn"],
		["font-popover", "font-settings-btn"],
	];
	for (const [menuId, btnId] of pairs) {
		if (menuId === exceptMenuId) continue;
		const menu = $(menuId);
		const btn = $(btnId);
		if (menu) menu.hidden = true;
		if (btn) btn.setAttribute("aria-expanded", "false");
	}
}

export function wirePaneDragAndResize(onTreeResize) {
	let draggedPaneId = null;

	document.querySelectorAll(".pane-header").forEach((header) => {
		const paneId = header.dataset.pane;
		header.addEventListener("dragstart", (ev) => {
			draggedPaneId = paneId;
			ev.dataTransfer.effectAllowed = "move";
			ev.dataTransfer.setData("text/plain", paneId);
		});

		header.addEventListener("dragover", (ev) => {
			if (!draggedPaneId || draggedPaneId === paneId) return;
			ev.preventDefault();
			ev.dataTransfer.dropEffect = "move";
			header.classList.add("drag-over");
		});

		header.addEventListener("dragleave", () => {
			header.classList.remove("drag-over");
		});

		header.addEventListener("drop", (ev) => {
			ev.preventDefault();
			header.classList.remove("drag-over");
			const fromId = draggedPaneId || ev.dataTransfer.getData("text/plain");
			if (!fromId || fromId === paneId) return;
			const order = [...state.prefs.paneOrder];
			const fromIdx = order.indexOf(fromId);
			const toIdx = order.indexOf(paneId);
			if (fromIdx === -1 || toIdx === -1) return;
			[order[fromIdx], order[toIdx]] = [order[toIdx], order[fromIdx]];
			state.prefs.paneOrder = order;
			draggedPaneId = null;
			applyPaneLayout(onTreeResize);
			savePrefs();
		});

		header.addEventListener("dragend", () => {
			draggedPaneId = null;
			document
				.querySelectorAll(".pane-header.drag-over")
				.forEach((el) => el.classList.remove("drag-over"));
		});
	});

	document.querySelectorAll(".pane-splitter").forEach((splitter) => {
		splitter.addEventListener("pointerdown", (ev) => {
			const workspace = $("studio-workspace");
			const prevPane = splitter.previousElementSibling;
			const nextPane = splitter.nextElementSibling;
			if (
				!workspace ||
				!prevPane ||
				!nextPane ||
				!prevPane.classList.contains("studio-pane") ||
				!nextPane.classList.contains("studio-pane")
			) {
				return;
			}

			ev.preventDefault();
			splitter.setPointerCapture(ev.pointerId);
			splitter.classList.add("dragging");

			const leftId = prevPane.dataset.pane;
			const rightId = nextPane.dataset.pane;
			const wsRect = workspace.getBoundingClientRect();
			const startX = ev.clientX;
			const leftRect = prevPane.getBoundingClientRect();
			const rightRect = nextPane.getBoundingClientRect();
			const combinedPct =
				((leftRect.width + rightRect.width) / wsRect.width) * 100;
			const startLeftPct = (leftRect.width / wsRect.width) * 100;

			const onMove = (moveEv) => {
				const deltaPct = ((moveEv.clientX - startX) / wsRect.width) * 100;
				const minPct = 15;
				const newLeft = Math.max(
					minPct,
					Math.min(combinedPct - minPct, startLeftPct + deltaPct),
				);
				const newRight = combinedPct - newLeft;
				state.prefs.paneWidths[leftId] = Number(newLeft.toFixed(2));
				state.prefs.paneWidths[rightId] = Number(newRight.toFixed(2));
				prevPane.style.flex = `0 0 ${newLeft.toFixed(3)}%`;
				nextPane.style.flex = `0 0 ${newRight.toFixed(3)}%`;
			};

			const onUp = () => {
				splitter.classList.remove("dragging");
				splitter.removeEventListener("pointermove", onMove);
				splitter.removeEventListener("pointerup", onUp);
				splitter.removeEventListener("pointercancel", onUp);
				savePrefs();
				onTreeResize?.(false);
			};

			splitter.addEventListener("pointermove", onMove);
			splitter.addEventListener("pointerup", onUp);
			splitter.addEventListener("pointercancel", onUp);
		});
	});

	document.querySelectorAll(".pane-close-btn").forEach((btn) => {
		btn.addEventListener("click", (ev) => {
			ev.stopPropagation();
			const paneId = btn.dataset.closePane;
			if (getVisiblePanesInOrder().length <= 1) return;
			state.prefs.paneVisible[paneId] = false;
			applyPaneLayout(onTreeResize);
			savePrefs();
		});
	});

	const viewBtn = $("view-menu-btn");
	const viewMenu = $("view-menu-dropdown");
	if (viewBtn && viewMenu) {
		viewBtn.addEventListener("click", (ev) => {
			ev.stopPropagation();
			closeTopBarMenus("view-menu-dropdown");
			const nextHidden = !viewMenu.hidden;
			viewMenu.hidden = nextHidden;
			viewBtn.setAttribute("aria-expanded", String(!nextHidden));
		});
		document.addEventListener("click", (ev) => {
			if (
				!viewMenu.hidden &&
				!viewMenu.contains(ev.target) &&
				ev.target !== viewBtn
			) {
				viewMenu.hidden = true;
				viewBtn.setAttribute("aria-expanded", "false");
			}
		});
		document.addEventListener("keydown", (ev) => {
			if (ev.key === "Escape" && !viewMenu.hidden) {
				viewMenu.hidden = true;
				viewBtn.setAttribute("aria-expanded", "false");
			}
		});
	}

	document.querySelectorAll(".mobile-tab-btn").forEach((btn) => {
		btn.addEventListener("click", () => {
			state.mobileActivePane = btn.dataset.mobilePane;
			syncMobileTabs();
			if (state.mobileActivePane === "tree") {
				onTreeResize?.(true);
			}
		});
	});
}
