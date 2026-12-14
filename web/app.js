(() => {
	"use strict";

	const STORAGE_KEY = "concept_map_studio_prefs_v1";
	const SVG_NS = "http://www.w3.org/2000/svg";
	const PANE_LABELS = {
		browser: "File Browser",
		reader: "Lesson Reader",
		tree: "Prerequisite Tree",
	};

	const UI_FONTS = {
		system: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
		inter: '"Inter", "Roboto", system-ui, -apple-system, sans-serif',
		mono: '"JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, Menlo, monospace',
	};

	const LESSON_FONTS = {
		serif: '"Charter", "Georgia", "Liberation Serif", "DejaVu Serif", serif',
		sans: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
		georgia: '"Georgia", "Charter", "Times New Roman", serif',
	};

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
		prefs: {
			...DEFAULT_PREFS,
			paneOrder: [...DEFAULT_PREFS.paneOrder],
			paneVisible: { ...DEFAULT_PREFS.paneVisible },
			paneWidths: { ...DEFAULT_PREFS.paneWidths },
		},
	};

	const $ = (id) => document.getElementById(id);

	function cloneDefaultPrefs() {
		return {
			...DEFAULT_PREFS,
			paneOrder: [...DEFAULT_PREFS.paneOrder],
			paneVisible: { ...DEFAULT_PREFS.paneVisible },
			paneWidths: { ...DEFAULT_PREFS.paneWidths },
		};
	}

	function escapeHtml(text) {
		return String(text ?? "")
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function statusCode(card) {
		if (card.is_external || card.status === "external_stub") return "X";
		if (card.status === "edited") return "E";
		if (card.status === "generated") return "G";
		return "S";
	}

	function truncateText(text, maxChars) {
		if (!text || text.length <= maxChars) return text || "";
		return `${text.slice(0, Math.max(1, maxChars - 1))}…`;
	}

	function loadPrefs() {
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

	function savePrefs() {
		try {
			window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state.prefs));
		} catch {
			// Ignore storage quota or private-mode restrictions.
		}
	}

	function applyThemeAndTypography() {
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

		renderFileBrowser();
		renderLessonReader();
		renderPrerequisiteTree(true);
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
		const rootChanged =
			Boolean(options.lockRoot) || state.lockedRootId === null;
		if (rootChanged) {
			state.lockedRootId = targetCardId;
		}

		if (window.innerWidth <= 900 && options.switchToReader !== false) {
			state.mobileActivePane = "reader";
			syncMobileTabs();
		}

		const readerScroll = $("reader-scroll");
		if (readerScroll) readerScroll.scrollTop = 0;

		renderFileBrowser();
		renderLessonReader();
		renderPrerequisiteTree(rootChanged);
		renderStatusBar();
	}

	function syncMobileTabs() {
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

	function getVisiblePanesInOrder() {
		return state.prefs.paneOrder.filter(
			(id) => state.prefs.paneVisible[id] !== false,
		);
	}

	function applyPaneLayout() {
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
			const isVisible = state.prefs.paneVisible[id] !== false;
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
		syncMobileTabs();
		renderViewMenu();
	}

	function renderViewMenu() {
		const menu = $("view-menu-dropdown");
		if (!menu) return;
		menu.innerHTML = "";

		for (const id of ["browser", "reader", "tree"]) {
			const visible = state.prefs.paneVisible[id] !== false;
			const btn = document.createElement("button");
			btn.type = "button";
			btn.className = "view-menu-item";
			btn.textContent = `${visible ? "✓ " : "   "}${PANE_LABELS[id]}`;
			btn.addEventListener("click", () => {
				const currentlyVisible = getVisiblePanesInOrder();
				if (visible && currentlyVisible.length <= 1) return;
				state.prefs.paneVisible[id] = !visible;
				applyPaneLayout();
				savePrefs();
				renderPrerequisiteTree(false);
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
			state.prefs.paneOrder = [...DEFAULT_PREFS.paneOrder];
			state.prefs.paneVisible = { ...DEFAULT_PREFS.paneVisible };
			state.prefs.paneWidths = { ...DEFAULT_PREFS.paneWidths };
			applyPaneLayout();
			savePrefs();
			renderPrerequisiteTree(true);
			menu.hidden = true;
			$("view-menu-btn")?.setAttribute("aria-expanded", "false");
		});
		menu.appendChild(resetBtn);
	}

	function wirePaneDragAndResize() {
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
				applyPaneLayout();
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
				applyPaneLayout();
				savePrefs();
			});
		});

		const viewBtn = $("view-menu-btn");
		const viewMenu = $("view-menu-dropdown");
		if (viewBtn && viewMenu) {
			viewBtn.addEventListener("click", (ev) => {
				ev.stopPropagation();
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
		}

		document.querySelectorAll(".mobile-tab-btn").forEach((btn) => {
			btn.addEventListener("click", () => {
				state.mobileActivePane = btn.dataset.mobilePane;
				syncMobileTabs();
				if (state.mobileActivePane === "tree") {
					renderPrerequisiteTree(true);
				}
			});
		});
	}

	function createConceptRow(card) {
		const row = document.createElement("button");
		row.type = "button";
		row.className = "concept-row";
		if (card.id === state.activeCardId) row.classList.add("active");
		if (card.id === state.lockedRootId) row.classList.add("locked-root");
		row.title = `${card.title} (${card.id}) — Double-click to lock as tree root`;

		const dot = document.createElement("span");
		dot.className = "root-dot";

		const status = document.createElement("span");
		status.className = `status-badge ${card.status}`;
		status.textContent = `[${statusCode(card)}]`;

		const tier = document.createElement("span");
		tier.className = "tier-badge";
		tier.textContent = `T${card.tier}`;

		const title = document.createElement("span");
		title.className = "concept-row-title";
		title.textContent = card.title;

		row.append(dot, status, tier, title);
		row.addEventListener("click", () => navigateToCard(card.id));
		row.addEventListener("dblclick", () =>
			navigateToCard(card.id, { lockRoot: true }),
		);
		return row;
	}

	function renderFileBrowser() {
		const listEl = $("browser-list");
		const countEl = $("browser-count");
		if (!listEl) return;

		const allCards = Object.values(state.cards);
		const query = state.filterText.trim().toLowerCase();
		const statusFilter = state.prefs.statusFilter;

		const matching = allCards.filter((card) => {
			if (statusFilter === "lessons") {
				if (card.status !== "generated" && card.status !== "edited") {
					return false;
				}
			} else if (statusFilter === "skeleton") {
				if (card.status !== "skeleton") return false;
			} else if (statusFilter === "external") {
				if (!card.is_external && card.status !== "external_stub") return false;
			}

			if (!query) return true;
			const haystack = [card.title, card.id, card.domain, ...(card.tags || [])]
				.join(" ")
				.toLowerCase();
			return haystack.includes(query);
		});

		const sortMode = state.prefs.sortMode;
		matching.sort((a, b) => {
			if (sortMode === "tier_asc") {
				if (a.tier !== b.tier) return a.tier - b.tier;
			} else if (sortMode === "tier_desc") {
				if (a.tier !== b.tier) return b.tier - a.tier;
			}
			return a.title.localeCompare(b.title);
		});

		if (countEl) {
			countEl.textContent = `${matching.length}/${allCards.length} cards`;
		}

		listEl.innerHTML = "";
		if (!matching.length) {
			const empty = document.createElement("div");
			empty.className = "reader-empty";
			empty.style.marginTop = "24px";
			empty.textContent = "No matching concepts.";
			listEl.appendChild(empty);
			return;
		}

		if (state.prefs.flatMode) {
			for (const card of matching) {
				listEl.appendChild(createConceptRow(card));
			}
			return;
		}

		const tierMap = new Map();
		for (const card of matching) {
			if (!tierMap.has(card.tier)) tierMap.set(card.tier, []);
			tierMap.get(card.tier).push(card);
		}

		const tiers = Array.from(tierMap.entries()).sort((a, b) =>
			sortMode === "tier_asc" ? a[0] - b[0] : b[0] - a[0],
		);

		for (const [tier, tierCards] of tiers) {
			const collapsed = state.collapsedTiers.has(tier);
			const header = document.createElement("button");
			header.type = "button";
			header.className = "tier-group-header";
			header.innerHTML = `<span class="tier-chevron">${
				collapsed ? "▸" : "▾"
			}</span><span>Tier ${tier} (${tierCards.length})</span>`;
			header.addEventListener("click", () => {
				if (state.collapsedTiers.has(tier)) {
					state.collapsedTiers.delete(tier);
				} else {
					state.collapsedTiers.add(tier);
				}
				renderFileBrowser();
			});
			listEl.appendChild(header);

			if (!collapsed) {
				for (const card of tierCards) {
					listEl.appendChild(createConceptRow(card));
				}
			}
		}
	}

	function renderInlineMarkdown(text) {
		const codeTokens = [];
		const withPlaceholders = String(text ?? "").replace(
			/`([^`]+)`/g,
			(_, code) => {
				const idx = codeTokens.length;
				codeTokens.push(`<code>${escapeHtml(code)}</code>`);
				return `\u0000CODE${idx}\u0000`;
			},
		);

		let html = escapeHtml(withPlaceholders);

		// Convert concept:// links produced by app/lesson_blocks.py
		html = html.replace(
			/\[([^\]]+)\]\(concept:\/\/([a-z0-9-]+)\)/g,
			(_, label, conceptId) =>
				`<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}">${label}</a>`,
		);

		// Convert raw [[concept-id]] or [[concept-id|label]] wikilinks
		html = html.replace(
			/\[\[([a-z0-9-]+)(?:\|([^\]]+))?\]\]/g,
			(_, conceptId, explicitLabel) => {
				const fallback = state.cards[conceptId]?.title || conceptId;
				const label = explicitLabel
					? explicitLabel.trim()
					: escapeHtml(fallback);
				return `<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}">${label}</a>`;
			},
		);

		// Convert safe http(s) links
		html = html.replace(
			/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
			(_, label, url) =>
				`<a class="wikilink" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`,
		);

		html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
		html = html.replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>");

		html = html.replace(
			/\u0000CODE(\d+)\u0000/g,
			(_, idx) => codeTokens[Number(idx)],
		);
		return html;
	}

	function renderMarkdownBlockHtml(markdown) {
		const lines = String(markdown ?? "").split(/\r?\n/);
		const out = [];
		let i = 0;

		const isTableSeparator = (line) =>
			/^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/.test(line);

		const splitTableRow = (line) => {
			let trimmed = line.trim();
			if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
			if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
			return trimmed.split("|").map((cell) => cell.trim());
		};

		while (i < lines.length) {
			const line = lines[i];
			if (!line.trim()) {
				i += 1;
				continue;
			}

			// GFM pipe table
			if (
				line.includes("|") &&
				i + 1 < lines.length &&
				isTableSeparator(lines[i + 1])
			) {
				const headers = splitTableRow(line);
				i += 2;
				const rows = [];
				while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
					rows.push(splitTableRow(lines[i]));
					i += 1;
				}
				const thead = `<thead><tr>${headers
					.map((h) => `<th>${renderInlineMarkdown(h)}</th>`)
					.join("")}</tr></thead>`;
				const tbody = `<tbody>${rows
					.map(
						(r) =>
							`<tr>${r
								.map((c) => `<td>${renderInlineMarkdown(c)}</td>`)
								.join("")}</tr>`,
					)
					.join("")}</tbody>`;
				out.push(`<table>${thead}${tbody}</table>`);
				continue;
			}

			// Unordered list
			if (/^\s*[-*]\s+/.test(line)) {
				const items = [];
				while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
					items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
					i += 1;
				}
				out.push(
					`<ul>${items
						.map((it) => `<li>${renderInlineMarkdown(it)}</li>`)
						.join("")}</ul>`,
				);
				continue;
			}

			// Ordered list
			if (/^\s*\d+\.\s+/.test(line)) {
				const items = [];
				while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
					items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
					i += 1;
				}
				out.push(
					`<ol>${items
						.map((it) => `<li>${renderInlineMarkdown(it)}</li>`)
						.join("")}</ol>`,
				);
				continue;
			}

			// Paragraph
			const paraLines = [];
			while (
				i < lines.length &&
				lines[i].trim() &&
				!/^\s*[-*]\s+/.test(lines[i]) &&
				!/^\s*\d+\.\s+/.test(lines[i]) &&
				!(
					lines[i].includes("|") &&
					i + 1 < lines.length &&
					isTableSeparator(lines[i + 1])
				)
			) {
				paraLines.push(lines[i].trim());
				i += 1;
			}
			out.push(`<p>${renderInlineMarkdown(paraLines.join(" "))}</p>`);
		}

		return out.join("");
	}

	function createDiagramWidget(spec) {
		const card = document.createElement("div");
		card.className = "widget-card";

		if (spec.title) {
			const title = document.createElement("div");
			title.className = "widget-title";
			title.textContent = spec.title;
			card.appendChild(title);
		}

		const nodes = Array.isArray(spec.nodes) ? spec.nodes : [];
		const edges = Array.isArray(spec.edges) ? spec.edges : [];

		const colW = 160;
		const rowH = 74;
		const gapX = 28;
		const gapY = 34;
		const pad = 20;

		let maxCol = 0;
		let maxRow = 0;
		const posById = new Map();

		nodes.forEach((node, idx) => {
			const col = Number.isFinite(node.col) ? node.col : idx;
			const row = Number.isFinite(node.row) ? node.row : 0;
			const span = Math.max(1, Number(node.span) || 1);
			const x = pad + col * (colW + gapX);
			const y = pad + row * (rowH + gapY);
			const w = span * colW + (span - 1) * gapX;
			const h = 54;
			maxCol = Math.max(maxCol, col + span);
			maxRow = Math.max(maxRow, row + 1);
			posById.set(node.id, { node, x, y, w, h, cx: x + w / 2, cy: y + h / 2 });
		});

		const svgW = Math.max(
			280,
			pad * 2 + maxCol * colW + Math.max(0, maxCol - 1) * gapX,
		);
		const svgH = Math.max(
			100,
			pad * 2 + maxRow * rowH + Math.max(0, maxRow - 1) * gapY,
		);

		const wrap = document.createElement("div");
		wrap.className = "diagram-wrap";
		const svg = document.createElementNS(SVG_NS, "svg");
		svg.setAttribute("class", "diagram-svg");
		svg.setAttribute("viewBox", `0 0 ${svgW} ${svgH}`);
		svg.setAttribute("width", String(svgW));
		svg.setAttribute("height", String(svgH));

		const defs = document.createElementNS(SVG_NS, "defs");
		const markerId = `arrow-${Math.random().toString(36).slice(2, 8)}`;
		const marker = document.createElementNS(SVG_NS, "marker");
		marker.setAttribute("id", markerId);
		marker.setAttribute("markerWidth", "8");
		marker.setAttribute("markerHeight", "8");
		marker.setAttribute("refX", "7");
		marker.setAttribute("refY", "4");
		marker.setAttribute("orient", "auto");
		const arrowPath = document.createElementNS(SVG_NS, "path");
		arrowPath.setAttribute("d", "M0,1 L7,4 L0,7 Z");
		arrowPath.setAttribute("fill", "var(--text-muted)");
		marker.appendChild(arrowPath);
		defs.appendChild(marker);
		svg.appendChild(defs);

		const toneColors = {
			primary: { fill: "var(--accent-soft)", stroke: "var(--accent)" },
			highlight: { fill: "var(--amber-soft)", stroke: "var(--amber)" },
			blue: { fill: "var(--blue-soft)", stroke: "var(--blue)" },
			green: { fill: "var(--green-soft)", stroke: "var(--green)" },
			muted: { fill: "var(--surface-alt)", stroke: "var(--border)" },
		};

		for (const edge of edges) {
			const src = posById.get(edge.from);
			const dst = posById.get(edge.to);
			if (!src || !dst) continue;

			let x1 = src.cx;
			let y1 = src.cy;
			let x2 = dst.cx;
			let y2 = dst.cy;
			if (Math.abs(dst.cy - src.cy) >= Math.abs(dst.cx - src.cx)) {
				y1 = dst.cy > src.cy ? src.y + src.h : src.y;
				y2 = dst.cy > src.cy ? dst.y : dst.y + dst.h;
			} else {
				x1 = dst.cx > src.cx ? src.x + src.w : src.x;
				x2 = dst.cx > src.cx ? dst.x : dst.x + dst.w;
			}

			const line = document.createElementNS(SVG_NS, "line");
			line.setAttribute("x1", String(x1));
			line.setAttribute("y1", String(y1));
			line.setAttribute("x2", String(x2));
			line.setAttribute("y2", String(y2));
			line.setAttribute("stroke", "var(--text-muted)");
			line.setAttribute("stroke-width", "1.6");
			if (edge.style === "dashed") {
				line.setAttribute("stroke-dasharray", "5 4");
			}
			line.setAttribute("marker-end", `url(#${markerId})`);
			svg.appendChild(line);

			if (edge.label) {
				const labelEl = document.createElementNS(SVG_NS, "text");
				labelEl.setAttribute("x", String((x1 + x2) / 2));
				labelEl.setAttribute("y", String((y1 + y2) / 2 - 5));
				labelEl.setAttribute("text-anchor", "middle");
				labelEl.setAttribute("fill", "var(--text-muted)");
				labelEl.setAttribute("font-size", "11");
				labelEl.textContent = edge.label;
				svg.appendChild(labelEl);
			}
		}

		for (const item of posById.values()) {
			const colors = toneColors[item.node.tone] || {
				fill: "var(--paper-bg)",
				stroke: "var(--border)",
			};
			const rect = document.createElementNS(SVG_NS, "rect");
			rect.setAttribute("x", String(item.x));
			rect.setAttribute("y", String(item.y));
			rect.setAttribute("width", String(item.w));
			rect.setAttribute("height", String(item.h));
			rect.setAttribute("rx", "7");
			rect.setAttribute("fill", colors.fill);
			rect.setAttribute("stroke", colors.stroke);
			rect.setAttribute("stroke-width", "1.5");
			svg.appendChild(rect);

			const text = document.createElementNS(SVG_NS, "text");
			text.setAttribute("x", String(item.cx));
			text.setAttribute(
				"y",
				String(item.node.sublabel ? item.cy - 4 : item.cy + 4),
			);
			text.setAttribute("text-anchor", "middle");
			text.setAttribute("fill", "var(--text-heading)");
			text.setAttribute("font-size", "12.5");
			text.setAttribute("font-weight", "600");
			text.textContent = truncateText(item.node.label || item.node.id, 24);
			svg.appendChild(text);

			if (item.node.sublabel) {
				const sub = document.createElementNS(SVG_NS, "text");
				sub.setAttribute("x", String(item.cx));
				sub.setAttribute("y", String(item.cy + 14));
				sub.setAttribute("text-anchor", "middle");
				sub.setAttribute("fill", "var(--text-muted)");
				sub.setAttribute("font-size", "10.5");
				sub.textContent = truncateText(item.node.sublabel, 28);
				svg.appendChild(sub);
			}
		}

		wrap.appendChild(svg);
		card.appendChild(wrap);

		if (spec.caption) {
			const cap = document.createElement("div");
			cap.className = "widget-caption";
			cap.textContent = spec.caption;
			card.appendChild(cap);
		}
		return card;
	}

	function createStepperWidget(widgetKey, spec) {
		const card = document.createElement("div");
		card.className = "widget-card";

		const steps = Array.isArray(spec.steps) ? spec.steps : [];
		if (!steps.length) {
			card.textContent = spec.title || "Empty stepper widget";
			return card;
		}

		const renderIntoCard = () => {
			card.innerHTML = "";
			const idx = Math.max(
				0,
				Math.min(steps.length - 1, Number(state.stepperIndex[widgetKey]) || 0),
			);
			state.stepperIndex[widgetKey] = idx;
			const step = steps[idx];

			const toolbar = document.createElement("div");
			toolbar.className = "stepper-toolbar";

			const title = document.createElement("div");
			title.className = "widget-title";
			title.style.marginBottom = "0";
			title.textContent = spec.title || "Interactive Stepper";

			const controls = document.createElement("div");
			controls.className = "reader-nav-group";

			const prevBtn = document.createElement("button");
			prevBtn.type = "button";
			prevBtn.className = "tool-btn";
			prevBtn.textContent = "Prev";
			prevBtn.disabled = idx <= 0;
			prevBtn.addEventListener("click", () => {
				state.stepperIndex[widgetKey] = Math.max(0, idx - 1);
				renderIntoCard();
			});

			const counter = document.createElement("span");
			counter.className = "tree-stats";
			counter.style.alignSelf = "center";
			counter.textContent = `Step ${idx + 1} of ${steps.length}`;

			const nextBtn = document.createElement("button");
			nextBtn.type = "button";
			nextBtn.className = "tool-btn";
			nextBtn.textContent = "Next";
			nextBtn.disabled = idx >= steps.length - 1;
			nextBtn.addEventListener("click", () => {
				state.stepperIndex[widgetKey] = Math.min(steps.length - 1, idx + 1);
				renderIntoCard();
			});

			controls.append(prevBtn, counter, nextBtn);
			toolbar.append(title, controls);
			card.appendChild(toolbar);

			if (step.label) {
				const lbl = document.createElement("div");
				lbl.className = "stepper-step-label";
				lbl.textContent = step.label;
				card.appendChild(lbl);
			}

			const cells = Array.isArray(step.cells)
				? step.cells
				: Array.isArray(step.items)
					? step.items
					: [];
			const pointers = step.pointers || {};

			const cellsRow = document.createElement("div");
			cellsRow.className = "stepper-cells";

			cells.forEach((rawCell, cellIdx) => {
				const cellObj =
					rawCell && typeof rawCell === "object"
						? rawCell
						: { value: rawCell, state: "" };
				const wrap = document.createElement("div");
				wrap.className = "stepper-cell-wrap";

				const topPtrs = [];
				for (const [ptrName, ptrIdx] of Object.entries(pointers)) {
					if (Number(ptrIdx) === cellIdx) topPtrs.push(ptrName);
				}

				const ptrEl = document.createElement("span");
				ptrEl.className = `stepper-ptr${topPtrs.length ? "" : " empty"}`;
				ptrEl.textContent = topPtrs.join(", ") || ".";

				const box = document.createElement("div");
				box.className = "stepper-cell";
				if (cellObj.state) box.classList.add(`state-${cellObj.state}`);
				box.textContent = String(cellObj.value ?? "");

				const idxEl = document.createElement("span");
				idxEl.className = "stepper-idx";
				idxEl.textContent = String(cellIdx);

				wrap.append(ptrEl, box, idxEl);
				cellsRow.appendChild(wrap);
			});

			card.appendChild(cellsRow);

			if (step.note) {
				const note = document.createElement("div");
				note.className = "stepper-note";
				note.innerHTML = renderInlineMarkdown(step.note);
				card.appendChild(note);
			}
		};

		renderIntoCard();
		return card;
	}

	function createQuizWidget(widgetKey, spec) {
		const card = document.createElement("div");
		card.className = "widget-card";

		const options = Array.isArray(spec.options) ? spec.options : [];
		const correctIdx = Number.isInteger(spec.correct_index)
			? spec.correct_index
			: Number.isInteger(spec.answer_index)
				? spec.answer_index
				: Number(spec.answer ?? 0);

		const renderIntoCard = () => {
			card.innerHTML = "";
			const chosen = state.quizSelections[widgetKey];

			const qEl = document.createElement("div");
			qEl.className = "quiz-question";
			qEl.innerHTML = renderInlineMarkdown(
				spec.question || spec.title || "Quick Check",
			);
			card.appendChild(qEl);

			const optWrap = document.createElement("div");
			optWrap.className = "quiz-options";

			options.forEach((optText, optIdx) => {
				const btn = document.createElement("button");
				btn.type = "button";
				btn.className = "quiz-option-btn";
				btn.innerHTML = renderInlineMarkdown(optText);

				if (chosen !== undefined) {
					if (optIdx === correctIdx) {
						btn.classList.add("correct");
					} else if (optIdx === chosen) {
						btn.classList.add("incorrect");
					}
				}

				btn.addEventListener("click", () => {
					state.quizSelections[widgetKey] = optIdx;
					renderIntoCard();
				});
				optWrap.appendChild(btn);
			});

			card.appendChild(optWrap);

			if (chosen !== undefined && spec.explanation) {
				const exp = document.createElement("div");
				exp.className = "quiz-explanation";
				exp.innerHTML = renderInlineMarkdown(spec.explanation);
				card.appendChild(exp);
			}
		};

		renderIntoCard();
		return card;
	}

	function renderLessonBlock(block, card) {
		if (!block || !block.type) return null;

		if (block.type === "heading") {
			const level = Math.max(2, Math.min(4, Number(block.level) || 2));
			const el = document.createElement(`h${level}`);
			el.innerHTML = renderInlineMarkdown(block.text);
			return el;
		}

		if (block.type === "markdown") {
			const div = document.createElement("div");
			div.innerHTML = renderMarkdownBlockHtml(block.markdown);
			return div;
		}

		if (block.type === "callout") {
			const kind = String(block.kind || "note").toLowerCase();
			const box = document.createElement("div");
			box.className = `lesson-callout kind-${kind}`;
			if (block.title) {
				const title = document.createElement("div");
				title.className = "callout-title";
				title.textContent = block.title;
				box.appendChild(title);
			}
			const body = document.createElement("div");
			body.innerHTML = renderMarkdownBlockHtml(block.markdown);
			box.appendChild(body);
			return box;
		}

		if (block.type === "code") {
			const wrap = document.createElement("div");
			wrap.className = "lesson-code-block";

			const header = document.createElement("div");
			header.className = "code-header";

			const lang = document.createElement("span");
			lang.textContent = block.language || "text";

			const copyBtn = document.createElement("button");
			copyBtn.type = "button";
			copyBtn.className = "code-copy-btn";
			copyBtn.textContent = "Copy";
			copyBtn.addEventListener("click", () => {
				if (navigator.clipboard && navigator.clipboard.writeText) {
					navigator.clipboard.writeText(block.code || "").catch(() => {});
				}
				copyBtn.textContent = "Copied";
				window.setTimeout(() => {
					copyBtn.textContent = "Copy";
				}, 1200);
			});

			header.append(lang, copyBtn);

			const pre = document.createElement("pre");
			const code = document.createElement("code");
			code.textContent = block.code || "";
			pre.appendChild(code);

			wrap.append(header, pre);
			return wrap;
		}

		if (block.type === "math") {
			const div = document.createElement("div");
			div.className = "lesson-math-block";
			div.textContent = block.latex || "";
			return div;
		}

		if (block.type === "diagram") {
			return createDiagramWidget(block.spec || {});
		}

		if (block.type === "widget_ref") {
			const spec = (card.widgets || {})[block.widget_id];
			if (!spec) {
				const fallback = document.createElement("div");
				fallback.className = "widget-card";
				fallback.textContent = `Widget "${block.widget_id}" not defined.`;
				return fallback;
			}
			const widgetKey = `${card.id}:${block.widget_id}`;
			if (spec.type === "diagram") return createDiagramWidget(spec);
			if (spec.type === "stepper") return createStepperWidget(widgetKey, spec);
			if (spec.type === "quiz") return createQuizWidget(widgetKey, spec);
			const generic = document.createElement("div");
			generic.className = "widget-card";
			generic.textContent = spec.title || block.widget_id;
			return generic;
		}

		if (block.type === "solution_drawer") {
			const details = document.createElement("details");
			details.className = "lesson-solution-drawer";
			const summary = document.createElement("summary");
			summary.textContent = block.title || "Solution";
			details.appendChild(summary);

			const body = document.createElement("div");
			body.className = "lesson-solution-body";
			for (const child of block.blocks || []) {
				const childEl = renderLessonBlock(child, card);
				if (childEl) body.appendChild(childEl);
			}
			details.appendChild(body);
			return details;
		}

		return null;
	}

	function createChipSection(title, ids) {
		const validIds = (ids || []).filter((id) => Boolean(state.cards[id]));
		if (!validIds.length) return null;

		const section = document.createElement("div");
		const heading = document.createElement("div");
		heading.className = "footer-section-title";
		heading.textContent = title;
		section.appendChild(heading);

		const row = document.createElement("div");
		row.className = "chip-row";
		for (const id of validIds) {
			const chip = document.createElement("button");
			chip.type = "button";
			chip.className = "concept-chip";
			chip.dataset.conceptId = id;
			chip.textContent = state.cards[id].title;
			row.appendChild(chip);
		}
		section.appendChild(row);
		return section;
	}

	function renderLessonReader() {
		const backBtn = $("nav-back-btn");
		const fwdBtn = $("nav-forward-btn");
		const upBtn = $("nav-up-btn");
		const lockBtn = $("lock-root-btn");
		const crumbsEl = $("reader-breadcrumbs");
		const contentEl = $("reader-content");
		if (!contentEl) return;

		if (backBtn) backBtn.disabled = state.navIndex <= 0;
		if (fwdBtn) fwdBtn.disabled = state.navIndex >= state.navHistory.length - 1;

		const card = state.activeCardId ? state.cards[state.activeCardId] : null;
		const upTarget =
			card &&
			card.used_by &&
			card.used_by.find((id) => Boolean(state.cards[id]));
		if (upBtn) {
			upBtn.disabled =
				!upTarget &&
				!(state.lockedRootId && state.lockedRootId !== state.activeCardId);
		}

		if (lockBtn) {
			const isLocked = Boolean(card && state.lockedRootId === card.id);
			lockBtn.classList.toggle("is-locked", isLocked);
			lockBtn.textContent = isLocked ? "Locked Root" : "Lock as Root";
			lockBtn.disabled = !card;
		}

		if (crumbsEl) {
			crumbsEl.innerHTML = "";
			const trail = [];
			if (state.lockedRootId && state.cards[state.lockedRootId]) {
				trail.push(state.lockedRootId);
			}
			if (card && card.id !== state.lockedRootId) {
				trail.push(card.id);
			}
			trail.forEach((id, idx) => {
				if (idx > 0) {
					const sep = document.createElement("span");
					sep.textContent = "›";
					crumbsEl.appendChild(sep);
				}
				const btn = document.createElement("button");
				btn.type = "button";
				btn.className = `crumb-btn${id === state.activeCardId ? " current" : ""}`;
				btn.textContent = state.cards[id].title;
				if (id !== state.activeCardId) {
					btn.addEventListener("click", () => navigateToCard(id));
				}
				crumbsEl.appendChild(btn);
			});
		}

		contentEl.innerHTML = "";
		if (!card) {
			contentEl.innerHTML =
				'<div class="reader-empty">Select a concept to begin reading.</div>';
			return;
		}

		const eyebrow = document.createElement("div");
		eyebrow.className = "card-eyebrow";
		const metaParts = [card.domain, card.depth_tier, card.role].filter(Boolean);
		eyebrow.innerHTML = `<span>${escapeHtml(metaParts.join(" · "))}</span><span class="status-badge ${escapeHtml(card.status)}">${escapeHtml(card.status)}</span><span class="tier-badge">T${card.tier}</span>`;
		contentEl.appendChild(eyebrow);

		const titleEl = document.createElement("h1");
		titleEl.className = "card-title";
		titleEl.textContent = card.title;
		contentEl.appendChild(titleEl);

		if (card.description) {
			const desc = document.createElement("p");
			desc.className = "card-description";
			desc.textContent = card.description;
			contentEl.appendChild(desc);
		}

		if (card.tags && card.tags.length) {
			const tagRow = document.createElement("div");
			tagRow.className = "tag-row";
			for (const tag of card.tags) {
				const pill = document.createElement("span");
				pill.className = "tag-pill";
				pill.textContent = `#${tag}`;
				tagRow.appendChild(pill);
			}
			contentEl.appendChild(tagRow);
		}

		if (!card.blocks || !card.blocks.length) {
			const stub = document.createElement("div");
			stub.className = "lesson-callout kind-note";
			stub.innerHTML = `<div class="callout-title">${
				card.is_external ? "External Concept Stub" : "Lesson Skeleton"
			}</div><p>This concept card does not have a full lesson yet. Explore its prerequisites or related concepts below.</p>`;
			contentEl.appendChild(stub);
		} else {
			for (const block of card.blocks) {
				const blockEl = renderLessonBlock(block, card);
				if (blockEl) contentEl.appendChild(blockEl);
			}
		}

		const footer = document.createElement("div");
		footer.className = "reader-footer";
		const prereqSection = createChipSection("Prerequisites", [
			...(card.prerequisites || []),
			...(card.composed_of || []),
		]);
		const usedBySection = createChipSection("Used By", card.used_by);
		const relatedSection = createChipSection("Related", card.related);

		if (prereqSection) footer.appendChild(prereqSection);
		if (usedBySection) footer.appendChild(usedBySection);
		if (relatedSection) footer.appendChild(relatedSection);
		if (footer.childElementCount > 0) {
			contentEl.appendChild(footer);
		}
	}

	function buildRawTreeGraphInJs(rootId) {
		const visited = new Set([rootId]);
		const queue = [rootId];
		const edges = [];
		const cycleEdges = [];
		const depthMap = new Map([[rootId, 0]]);
		const parentMap = new Map([[rootId, []]]);
		const childMap = new Map([[rootId, []]]);

		while (queue.length) {
			const curr = queue.shift();
			const card = state.cards[curr];
			if (!card) continue;
			const nextIds = Array.from(
				new Set([...(card.prerequisites || []), ...(card.composed_of || [])]),
			).filter((id) => Boolean(state.cards[id]));

			for (const childId of nextIds) {
				if (childId === curr) continue;
				const currDepth = depthMap.get(curr) || 0;
				if (!visited.has(childId)) {
					visited.add(childId);
					depthMap.set(childId, currDepth + 1);
					parentMap.set(childId, []);
					childMap.set(childId, []);
					queue.push(childId);
					edges.push([curr, childId]);
					childMap.get(curr).push(childId);
					parentMap.get(childId).push(curr);
				} else if ((depthMap.get(childId) || 0) <= currDepth) {
					cycleEdges.push([curr, childId]);
				} else {
					edges.push([curr, childId]);
					if (!childMap.get(curr).includes(childId))
						childMap.get(curr).push(childId);
					if (!parentMap.get(childId).includes(curr))
						parentMap.get(childId).push(curr);
				}
			}
		}

		let maxLayer = 0;
		for (const d of depthMap.values()) maxLayer = Math.max(maxLayer, d);
		const layers = Array.from({ length: maxLayer + 1 }, () => []);
		for (const [id, layer] of depthMap.entries()) {
			layers[layer].push(id);
		}
		layers.forEach((layerIds) => layerIds.sort());

		const nodes = {};
		const nodeW = 168;
		const nodeH = 48;
		const gapX = 28;
		const gapY = 92;

		layers.forEach((layerIds, layerIdx) => {
			const totalW =
				layerIds.length * nodeW + Math.max(0, layerIds.length - 1) * gapX;
			layerIds.forEach((id, posIdx) => {
				const x = -totalW / 2 + posIdx * (nodeW + gapX) + nodeW / 2;
				const y = layerIdx * (nodeH + gapY);
				nodes[id] = {
					layer: layerIdx,
					x,
					y,
					width: nodeW,
					height: nodeH,
					is_leaf_basic: (childMap.get(id) || []).length === 0,
					parent_ids: parentMap.get(id) || [],
					child_ids: childMap.get(id) || [],
				};
			});
		});

		return {
			root_id: rootId,
			max_layer: maxLayer,
			layers,
			nodes,
			edges,
			cycle_edges: cycleEdges,
		};
	}

	function getActiveTreeGraph() {
		if (!state.lockedRootId || !state.cards[state.lockedRootId]) return null;

		let graph;
		if (state.prefs.useHasse && state.trees[state.lockedRootId]) {
			const src = state.trees[state.lockedRootId];
			const nodes = {};
			for (const [id, n] of Object.entries(src.nodes || {})) {
				nodes[id] = {
					...n,
					parent_ids: [...(n.parent_ids || [])],
					child_ids: [...(n.child_ids || [])],
				};
			}
			graph = {
				root_id: src.root_id,
				max_layer: src.max_layer,
				layers: (src.layers || []).map((l) => [...l]),
				nodes,
				edges: (src.edges || []).map((e) => [...e]),
				cycle_edges: (src.cycle_edges || []).map((e) => [...e]),
			};
		} else {
			graph = buildRawTreeGraphInJs(state.lockedRootId);
		}

		if (state.prefs.treeStyle === "radial_rings") {
			graph.layers.forEach((layerIds, layerIdx) => {
				if (layerIdx === 0) {
					for (const id of layerIds) {
						if (graph.nodes[id]) {
							graph.nodes[id].x = 0;
							graph.nodes[id].y = 0;
						}
					}
					return;
				}
				const radius = layerIdx * 148;
				const count = Math.max(1, layerIds.length);
				layerIds.forEach((id, idx) => {
					const angle = (idx / count) * Math.PI * 2 - Math.PI / 2;
					if (graph.nodes[id]) {
						graph.nodes[id].x = Math.cos(angle) * radius;
						graph.nodes[id].y = Math.sin(angle) * radius;
					}
				});
			});
		} else if (state.prefs.treeDirection === "basics_top_root_bottom") {
			const allY = Object.values(graph.nodes).map((n) => n.y);
			const minY = Math.min(...allY);
			const maxY = Math.max(...allY);
			for (const node of Object.values(graph.nodes)) {
				node.y = minY + maxY - node.y;
			}
		}

		return graph;
	}

	function computeHighlightPath(graph, focusId) {
		const nodes = new Set();
		const edges = new Set();
		if (!graph || !focusId || !graph.nodes[focusId]) {
			return { nodes, edges };
		}

		nodes.add(focusId);

		// Walk upward through parent_ids
		const upQueue = [focusId];
		const upSeen = new Set([focusId]);
		while (upQueue.length) {
			const curr = upQueue.shift();
			for (const parentId of graph.nodes[curr]?.parent_ids || []) {
				edges.add(`${parentId}->${curr}`);
				nodes.add(parentId);
				if (!upSeen.has(parentId) && graph.nodes[parentId]) {
					upSeen.add(parentId);
					upQueue.push(parentId);
				}
			}
		}

		// Walk downward through child_ids
		const downQueue = [focusId];
		const downSeen = new Set([focusId]);
		while (downQueue.length) {
			const curr = downQueue.shift();
			for (const childId of graph.nodes[curr]?.child_ids || []) {
				edges.add(`${curr}->${childId}`);
				nodes.add(childId);
				if (!downSeen.has(childId) && graph.nodes[childId]) {
					downSeen.add(childId);
					downQueue.push(childId);
				}
			}
		}

		return { nodes, edges };
	}

	function renderOutlineTree(graph) {
		const wrap = $("tree-outline-wrap");
		if (!wrap) return;
		wrap.innerHTML = "";
		if (!graph) return;

		const buildList = (nodeId, ancestors) => {
			const li = document.createElement("li");
			li.className = "outline-item";

			const btn = document.createElement("button");
			btn.type = "button";
			btn.className = `outline-node-btn${
				nodeId === state.activeCardId ? " active" : ""
			}`;
			const card = state.cards[nodeId];
			btn.textContent = card ? `${card.title} (T${card.tier})` : nodeId;
			btn.addEventListener("click", () => navigateToCard(nodeId));
			btn.addEventListener("dblclick", () =>
				navigateToCard(nodeId, { lockRoot: true }),
			);
			li.appendChild(btn);

			const children = graph.nodes[nodeId]?.child_ids || [];
			if (children.length && !ancestors.has(nodeId)) {
				const nextAnc = new Set(ancestors);
				nextAnc.add(nodeId);
				const ul = document.createElement("ul");
				ul.className = "outline-list";
				for (const childId of children) {
					if (graph.nodes[childId]) {
						ul.appendChild(buildList(childId, nextAnc));
					}
				}
				li.appendChild(ul);
			}
			return li;
		};

		const rootUl = document.createElement("ul");
		rootUl.className = "outline-list root";
		rootUl.appendChild(buildList(graph.root_id, new Set()));
		wrap.appendChild(rootUl);
	}

	function renderPrerequisiteTree(shouldCenter = false) {
		const rootLabel = $("tree-root-label");
		const statsEl = $("tree-stats");
		const canvasWrap = $("tree-canvas-wrap");
		const outlineWrap = $("tree-outline-wrap");
		const svg = $("tree-svg");
		const dirBtn = $("tree-direction-btn");
		const hasseCheck = $("tree-hasse-checkbox");

		document.querySelectorAll("[data-tree-style]").forEach((btn) => {
			btn.classList.toggle(
				"active",
				btn.dataset.treeStyle === state.prefs.treeStyle,
			);
		});
		if (dirBtn) {
			dirBtn.textContent =
				state.prefs.treeDirection === "basics_top_root_bottom"
					? "Basics Top -> Root Bottom"
					: "Root Top -> Basics Bottom";
			dirBtn.disabled = state.prefs.treeStyle !== "layered_tree";
		}
		if (hasseCheck) {
			hasseCheck.checked = Boolean(state.prefs.useHasse);
		}

		const graph = getActiveTreeGraph();
		if (!graph) {
			if (rootLabel) rootLabel.textContent = "Locked: —";
			if (statsEl) statsEl.textContent = "";
			if (svg) svg.innerHTML = "";
			if (outlineWrap) outlineWrap.innerHTML = "";
			return;
		}

		const rootCard = state.cards[graph.root_id];
		if (rootLabel) {
			rootLabel.textContent = `Locked: ${rootCard ? rootCard.title : graph.root_id}`;
		}
		if (statsEl) {
			const nodeCount = Object.keys(graph.nodes).length;
			const layerCount = graph.layers.length;
			statsEl.textContent = `${nodeCount} nodes · ${layerCount} layers`;
		}

		if (state.prefs.treeStyle === "outline_tree") {
			if (canvasWrap) canvasWrap.hidden = true;
			if (outlineWrap) outlineWrap.hidden = false;
			renderOutlineTree(graph);
			return;
		}

		if (canvasWrap) canvasWrap.hidden = false;
		if (outlineWrap) outlineWrap.hidden = true;
		if (!svg || !canvasWrap) return;

		const allNodes = Object.entries(graph.nodes);
		if (!allNodes.length) {
			svg.innerHTML = "";
			return;
		}

		let minX = Infinity;
		let maxX = -Infinity;
		let minY = Infinity;
		let maxY = -Infinity;
		for (const [, node] of allNodes) {
			minX = Math.min(minX, node.x - node.width / 2);
			maxX = Math.max(maxX, node.x + node.width / 2);
			minY = Math.min(minY, node.y - node.height / 2);
			maxY = Math.max(maxY, node.y + node.height / 2);
		}

		if (shouldCenter) {
			const rect = canvasWrap.getBoundingClientRect();
			const vw = Math.max(240, rect.width || 480);
			const vh = Math.max(200, rect.height || 420);
			const contentW = Math.max(180, maxX - minX + 100);
			const contentH = Math.max(120, maxY - minY + 100);
			const fitZoom = Math.min(vw / contentW, vh / contentH, 1.15);
			state.zoom = Math.max(0.35, Math.min(2.0, fitZoom));
			const cx = (minX + maxX) / 2;
			const cy = (minY + maxY) / 2;
			state.panX = vw / 2 - cx * state.zoom;
			state.panY = vh / 2 - cy * state.zoom;
		}

		const focusId = state.hoveredTreeNodeId || state.activeCardId;
		const highlight = computeHighlightPath(graph, focusId);

		svg.innerHTML = "";
		const viewport = document.createElementNS(SVG_NS, "g");
		viewport.setAttribute(
			"transform",
			`translate(${state.panX.toFixed(1)}, ${state.panY.toFixed(1)}) scale(${state.zoom.toFixed(3)})`,
		);
		svg.appendChild(viewport);

		if (state.prefs.treeStyle === "layered_tree") {
			const bandX = minX - 60;
			const bandW = maxX - minX + 120;
			graph.layers.forEach((layerIds, layerIdx) => {
				if (!layerIds.length) return;
				const sampleNode = graph.nodes[layerIds[0]];
				if (!sampleNode) return;
				const bandH = sampleNode.height + 36;
				const bandY = sampleNode.y - bandH / 2;

				const bandRect = document.createElementNS(SVG_NS, "rect");
				bandRect.setAttribute("x", String(bandX));
				bandRect.setAttribute("y", String(bandY));
				bandRect.setAttribute("width", String(bandW));
				bandRect.setAttribute("height", String(bandH));
				bandRect.setAttribute("rx", "8");
				bandRect.setAttribute(
					"fill",
					layerIdx % 2 === 0 ? "var(--band-fill-a)" : "var(--band-fill-b)",
				);
				viewport.appendChild(bandRect);

				const bandLabel = document.createElementNS(SVG_NS, "text");
				bandLabel.setAttribute("x", String(bandX + 10));
				bandLabel.setAttribute("y", String(bandY + 16));
				bandLabel.setAttribute("fill", "var(--text-muted)");
				bandLabel.setAttribute("font-size", "11");
				bandLabel.textContent =
					layerIdx === 0
						? "Locked Root"
						: layerIdx === graph.max_layer
							? "Outermost Basics"
							: `Layer ${layerIdx}`;
				viewport.appendChild(bandLabel);
			});
		}

		const drawEdge = ([srcId, dstId], isCycle) => {
			const src = graph.nodes[srcId];
			const dst = graph.nodes[dstId];
			if (!src || !dst) return;

			const key = `${srcId}->${dstId}`;
			const isHighlighted = highlight.edges.has(key);

			const path = document.createElementNS(SVG_NS, "path");
			const midY = (src.y + dst.y) / 2;
			const d = `M ${src.x} ${src.y} C ${src.x} ${midY}, ${dst.x} ${midY}, ${dst.x} ${dst.y}`;
			path.setAttribute("d", d);
			path.setAttribute("fill", "none");
			path.setAttribute(
				"stroke",
				isHighlighted ? "var(--edge-hl)" : "var(--edge-color)",
			);
			path.setAttribute("stroke-width", isHighlighted ? "2.4" : "1.4");
			if (isCycle) {
				path.setAttribute("stroke-dasharray", "5 4");
			}
			viewport.appendChild(path);
		};

		for (const edge of graph.edges) drawEdge(edge, false);
		for (const edge of graph.cycle_edges) drawEdge(edge, true);

		for (const [conceptId, node] of allNodes) {
			const group = document.createElementNS(SVG_NS, "g");
			group.setAttribute("class", "tree-node-group");

			const isRoot = conceptId === graph.root_id;
			const isActive = conceptId === state.activeCardId;
			const isLeaf = Boolean(node.is_leaf_basic);
			const inPath = highlight.nodes.has(conceptId);

			let fill = "var(--node-default-fill)";
			let stroke = "var(--node-default-border)";
			let strokeWidth = "1.4";

			if (isActive) {
				fill = "var(--node-active-fill)";
				stroke = "var(--node-active-border)";
				strokeWidth = "2.5";
			} else if (isRoot) {
				fill = "var(--node-root-fill)";
				stroke = "var(--node-root-border)";
				strokeWidth = "2.2";
			} else if (isLeaf) {
				fill = "var(--node-leaf-fill)";
				stroke = "var(--node-leaf-border)";
			} else if (inPath) {
				fill = "var(--node-path-fill)";
				stroke = "var(--node-path-border)";
				strokeWidth = "2";
			}

			const rect = document.createElementNS(SVG_NS, "rect");
			rect.setAttribute("class", "tree-node-rect");
			rect.setAttribute("x", String(node.x - node.width / 2));
			rect.setAttribute("y", String(node.y - node.height / 2));
			rect.setAttribute("width", String(node.width));
			rect.setAttribute("height", String(node.height));
			rect.setAttribute("rx", "8");
			rect.setAttribute("fill", fill);
			rect.setAttribute("stroke", stroke);
			rect.setAttribute("stroke-width", strokeWidth);
			if (focusId && !inPath) {
				rect.setAttribute("opacity", "0.52");
			}

			const card = state.cards[conceptId];
			const label = document.createElementNS(SVG_NS, "text");
			label.setAttribute("class", "tree-node-label");
			label.setAttribute("x", String(node.x));
			label.setAttribute("y", String(node.y + 4));
			label.setAttribute("text-anchor", "middle");
			label.textContent = truncateText(card ? card.title : conceptId, 21);

			const titleTip = document.createElementNS(SVG_NS, "title");
			titleTip.textContent = `${card ? card.title : conceptId} (T${
				card ? card.tier : 0
			}) — Click to read, double-click to lock root`;

			group.append(titleTip, rect, label);

			group.addEventListener("mouseenter", () => {
				if (state.hoveredTreeNodeId !== conceptId) {
					state.hoveredTreeNodeId = conceptId;
					renderPrerequisiteTree(false);
				}
			});
			group.addEventListener("mouseleave", () => {
				if (state.hoveredTreeNodeId === conceptId) {
					state.hoveredTreeNodeId = null;
					renderPrerequisiteTree(false);
				}
			});
			group.addEventListener("click", (ev) => {
				ev.stopPropagation();
				navigateToCard(conceptId);
			});
			group.addEventListener("dblclick", (ev) => {
				ev.stopPropagation();
				navigateToCard(conceptId, { lockRoot: true });
			});

			viewport.appendChild(group);
		}
	}

	function wireTreeCanvasPanZoom() {
		const wrap = $("tree-canvas-wrap");
		if (!wrap) return;

		let dragging = false;
		let moved = false;
		let startX = 0;
		let startY = 0;
		let origPanX = 0;
		let origPanY = 0;

		wrap.addEventListener("pointerdown", (ev) => {
			if (ev.button !== 0) return;
			dragging = true;
			moved = false;
			startX = ev.clientX;
			startY = ev.clientY;
			origPanX = state.panX;
			origPanY = state.panY;
		});

		wrap.addEventListener("pointermove", (ev) => {
			if (!dragging) return;
			const dx = ev.clientX - startX;
			const dy = ev.clientY - startY;
			if (!moved && Math.hypot(dx, dy) < 4) return;
			moved = true;
			wrap.classList.add("panning");
			state.panX = origPanX + dx;
			state.panY = origPanY + dy;
			const viewport = wrap.querySelector("svg > g");
			if (viewport) {
				viewport.setAttribute(
					"transform",
					`translate(${state.panX.toFixed(1)}, ${state.panY.toFixed(1)}) scale(${state.zoom.toFixed(3)})`,
				);
			}
		});

		const endDrag = () => {
			dragging = false;
			wrap.classList.remove("panning");
		};
		wrap.addEventListener("pointerup", endDrag);
		wrap.addEventListener("pointercancel", endDrag);
		wrap.addEventListener("pointerleave", endDrag);

		wrap.addEventListener(
			"wheel",
			(ev) => {
				ev.preventDefault();
				const rect = wrap.getBoundingClientRect();
				const cursorX = ev.clientX - rect.left;
				const cursorY = ev.clientY - rect.top;
				const factor = ev.deltaY < 0 ? 1.12 : 0.89;
				const nextZoom = Math.max(0.35, Math.min(2.0, state.zoom * factor));
				const scaleRatio = nextZoom / state.zoom;
				state.panX = cursorX - (cursorX - state.panX) * scaleRatio;
				state.panY = cursorY - (cursorY - state.panY) * scaleRatio;
				state.zoom = nextZoom;
				const viewport = wrap.querySelector("svg > g");
				if (viewport) {
					viewport.setAttribute(
						"transform",
						`translate(${state.panX.toFixed(1)}, ${state.panY.toFixed(1)}) scale(${state.zoom.toFixed(3)})`,
					);
				}
			},
			{ passive: false },
		);

		$("tree-center-btn")?.addEventListener("click", () => {
			renderPrerequisiteTree(true);
		});

		document.querySelectorAll("[data-tree-style]").forEach((btn) => {
			btn.addEventListener("click", () => {
				state.prefs.treeStyle = btn.dataset.treeStyle;
				savePrefs();
				renderPrerequisiteTree(true);
			});
		});

		$("tree-direction-btn")?.addEventListener("click", () => {
			state.prefs.treeDirection =
				state.prefs.treeDirection === "root_top_basics_bottom"
					? "basics_top_root_bottom"
					: "root_top_basics_bottom";
			savePrefs();
			renderPrerequisiteTree(true);
		});

		$("tree-hasse-checkbox")?.addEventListener("change", (ev) => {
			state.prefs.useHasse = Boolean(ev.target.checked);
			savePrefs();
			renderPrerequisiteTree(true);
		});
	}

	function renderStatusBar() {
		const statusEl = $("status-text");
		if (!statusEl) return;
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
			renderFileBrowser();
		});

		document.querySelectorAll(".status-chips .filter-chip").forEach((chip) => {
			chip.addEventListener("click", () => {
				state.prefs.statusFilter = chip.dataset.status;
				document
					.querySelectorAll(".status-chips .filter-chip")
					.forEach((c) => c.classList.toggle("active", c === chip));
				savePrefs();
				renderFileBrowser();
			});
		});

		const sortSelect = $("sort-select");
		if (sortSelect) {
			sortSelect.value = state.prefs.sortMode;
			sortSelect.addEventListener("change", (ev) => {
				state.prefs.sortMode = ev.target.value;
				savePrefs();
				renderFileBrowser();
			});
		}

		const flatCheck = $("flat-mode-checkbox");
		if (flatCheck) {
			flatCheck.checked = Boolean(state.prefs.flatMode);
			flatCheck.addEventListener("change", (ev) => {
				state.prefs.flatMode = Boolean(ev.target.checked);
				savePrefs();
				renderFileBrowser();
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

	function init() {
		loadPrefs();
		applyThemeAndTypography();

		const data = window.CONCEPT_MAP_DATA;
		if (!data || !Array.isArray(data.maps) || !data.maps.length) {
			const content = $("reader-content");
			if (content) {
				content.innerHTML =
					'<div class="reader-empty"><h2>No concept map data found</h2><p>Run <code>./run-web.sh</code> to build <code>web/data.js</code> and launch the viewer.</p></div>';
			}
			applyPaneLayout();
			return;
		}

		state.maps = data.maps;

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

		document.querySelectorAll(".status-chips .filter-chip").forEach((chip) => {
			chip.classList.toggle(
				"active",
				chip.dataset.status === state.prefs.statusFilter,
			);
		});

		wireGlobalControls();
		wirePaneDragAndResize();
		wireTreeCanvasPanZoom();
		applyPaneLayout();
		selectMap(0);
	}

	document.addEventListener("DOMContentLoaded", init);
})();
