import { $, state, statusCode } from "./state.js";

export function createConceptRow(card, onNavigate) {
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
	row.addEventListener("click", () => onNavigate?.(card.id));
	row.addEventListener("dblclick", () =>
		onNavigate?.(card.id, { lockRoot: true }),
	);
	return row;
}

export function renderFileBrowser(onNavigate) {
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
			listEl.appendChild(createConceptRow(card, onNavigate));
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
			renderFileBrowser(onNavigate);
		});
		listEl.appendChild(header);

		if (!collapsed) {
			for (const card of tierCards) {
				listEl.appendChild(createConceptRow(card, onNavigate));
			}
		}
	}
}
