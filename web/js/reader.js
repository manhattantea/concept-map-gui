import { $, escapeHtml, state } from "./state.js";
import {
	createDiagramWidget,
	createQuizWidget,
	createStepperWidget,
} from "./widgets.js";

// <~>
// Formats common LaTeX math expressions into semantic HTML and Unicode symbols
// with zero external dependencies, matching the offline single-file web viewer.
// Called by renderInlineMarkdown for $...$ spans and renderLessonBlock for $$...$$ blocks.
// <~>
export function renderLatexHtml(latex, displayMode = false) {
	// normalize input string and trim outer whitespace
	// if normalized input is empty
	// return empty string

	// escape raw HTML entities first so user/card text cannot inject markup
	// unescape LaTeX-escaped literals (\_, \%, \{, \}, \&) into plain characters

	// convert \text{...}, \mathrm{...}, and \mathbf{...} wrappers into styled <span class="math-text"> / <strong>
	// convert \frac{num}{den} into stacked <span class="math-frac"><span class="math-num">...</span><span class="math-den">...</span></span>
	// convert \sqrt{body} into √<span class="math-sqrt">...</span>

	// replace standard LaTeX operator and symbol commands using a static lookup table:
	//   \lfloor -> ⌊, \rfloor -> ⌋, \lceil -> ⌈, \rceil -> ⌉, \times -> ×, \cdot -> ·,
	//   \bmod / \mod -> mod, \quad -> wide space, \qquad -> wider space,
	//   \Rightarrow -> ⇒, \rightarrow / \to -> →, \leftarrow -> ←, \le / \leq -> ≤, \ge / \geq -> ≥,
	//   \neq / \ne -> ≠, \approx -> ≈, \pm -> ±, \infty -> ∞, \sum -> ∑, \prod -> ∏,
	//   \log, \ln, \min, \max, \O -> upright operator spans, plus common Greek letters (alpha..omega)

	// convert braced and single-token superscripts (^{...}, ^x) into <sup>...</sup>
	// convert braced and single-token subscripts (_{...}, _x) into <sub>...</sub>
	// strip remaining bare grouping braces { } after macro expansion

	// wrap output in <span class="math-display"> when displayMode is true, else <span class="lesson-math-inline">
	return "";
}

export function renderInlineMarkdown(text) {
	const codeTokens = [];
	const withPlaceholders = String(text ?? "").replace(
		/`([^`]+)`/g,
		(_, code) => {
			const idx = codeTokens.length;
			codeTokens.push(`<code>${escapeHtml(code)}</code>`);
			return `\u0000CODE${idx}\u0000`;
		},
	);

	// <~>
	// Extracts inline $...$ math spans after backtick code protection so code
	// containing dollar signs stays untouched while inline formulas render via renderLatexHtml.
	// <~>
	// replace non-empty inline $...$ spans (excluding escaped \$ and $$) with placeholder tokens
	// render each captured expression via renderLatexHtml(expr, false) and store in mathTokens

	let html = escapeHtml(withPlaceholders);

	html = html.replace(
		/\[([^\]]+)\]\(concept:\/\/([a-z0-9-]+)\)/g,
		(_, label, conceptId) =>
			`<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}">${label}</a>`,
	);

	html = html.replace(
		/\[\[([a-z0-9-]+)(?:\|([^\]]+))?\]\]/g,
		(_, conceptId, explicitLabel) => {
			const fallback = state.cards[conceptId]?.title || conceptId;
			const label = explicitLabel ? explicitLabel.trim() : escapeHtml(fallback);
			return `<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}">${label}</a>`;
		},
	);

	html = html.replace(
		/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
		(_, label, url) =>
			`<a class="wikilink" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`,
	);

	html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
	html = html.replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>");

	// restore mathTokens placeholders into html before returning
	html = html.replace(
		/\u0000CODE(\d+)\u0000/g,
		(_, idx) => codeTokens[Number(idx)],
	);
	return html;
}

export function renderMarkdownBlockHtml(markdown) {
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

export function renderLessonBlock(block, card) {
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
		// <~> Renders display LaTeX blocks with formatted symbols, fractions, and scripts instead of raw text. <~>
		// set div.innerHTML using renderLatexHtml(block.latex || "", true)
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

export function createChipSection(title, ids, onNavigate) {
	const validIds = Array.from(
		new Set((ids || []).filter((id) => Boolean(state.cards[id]))),
	);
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
		if (onNavigate) {
			chip.addEventListener("click", (ev) => {
				ev.stopPropagation();
				onNavigate(id);
			});
		}
		row.appendChild(chip);
	}
	section.appendChild(row);
	return section;
}

export function renderLessonReader(onNavigate) {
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
		card && card.used_by && card.used_by.find((id) => Boolean(state.cards[id]));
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
				btn.addEventListener("click", () => onNavigate?.(id));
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
	const prereqSection = createChipSection(
		"Prerequisites",
		[...(card.prerequisites || []), ...(card.composed_of || [])],
		onNavigate,
	);
	const usedBySection = createChipSection("Used By", card.used_by, onNavigate);
	const relatedSection = createChipSection("Related", card.related, onNavigate);

	if (prereqSection) footer.appendChild(prereqSection);
	if (usedBySection) footer.appendChild(usedBySection);
	if (relatedSection) footer.appendChild(relatedSection);
	if (footer.childElementCount > 0) {
		contentEl.appendChild(footer);
	}
}
