// <~>
// File Browser sidebar: clicking a concept opens its lesson and locks it as the
// Prerequisite Tree root by default. Status filter chips are removed, and a
// Collapse All / Expand All helper toggles every visible tier folder at once.
// <~>
import { $, state, statusCode } from "./state.js";

// <~>
// Builds a single clickable concept row in the left sidebar. Single-clicking a
// row selects the concept and locks it as the Prerequisite Tree root on the right.
// <~>
export function createConceptRow(card, onNavigate) {
	const row = document.createElement("button");
	row.type = "button";
	row.className = "concept-row";
	if (card.id === state.activeCardId) {
		row.classList.add("active");
		row.setAttribute("aria-current", "page");
	}
	if (card.id === state.lockedRootId) row.classList.add("locked-root");
	const desc = card.description ? `${card.description}\n` : "";
	// set row.title tooltip to "<title> (<id>)\n<desc>Click to open and show prerequisite tree."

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
	// on single click, call onNavigate(card.id, { lockRoot: true }) so sidebar selection locks the right-hand tree root
	// remove the separate dblclick handler
	return row;
}

// <~>
// Toggles all visible tier groups between collapsed and expanded, then re-renders
// the File Browser. Wired to #browser-collapse-toggle-btn in main.js.
// <~>
export function toggleAllTiers(onNavigate) {
	// if state.prefs.flatMode is true, return early (no tier headers exist in flat mode)
	// collect the unique tier numbers from cards matching state.filterText
	// if no visible tiers exist, return early
	// if every visible tier is already present in state.collapsedTiers
	// clear state.collapsedTiers to expand all tiers
	// else
	// add every visible tier number to state.collapsedTiers to collapse all tiers
	// call renderFileBrowser(onNavigate)
}

export function renderFileBrowser(onNavigate) {
	const listEl = $("browser-list");
	const countEl = $("browser-count");
	if (!listEl) return;

	const allCards = Object.values(state.cards);
	const query = state.filterText.trim().toLowerCase();

	// <~> Filters concepts by search query only (title, id, domain, tags); retired status filter chips are removed. <~>
	const matching = allCards.filter((card) => {
		// if query is empty, include card
		// join card.title, card.id, card.domain, and card.tags into lowercase haystack
		// return whether haystack includes query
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

	// <~> Syncs the Collapse All / Expand All button label and disabled state with the currently visible tier groups. <~>
	// look up #browser-collapse-toggle-btn
	// if button exists
	// compute distinct tier numbers present in matching
	// disable button when state.prefs.flatMode is true or visible tier count is 0
	// if not disabled and every visible tier is in state.collapsedTiers
	// set button text to "Expand All"
	// else
	// set button text to "Collapse All"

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
