import { $, escapeHtml, state } from "./state.js";
import {
	createDiagramWidget,
	createQuizWidget,
	createStepperWidget,
} from "./widgets.js";

const LATEX_SYMBOLS = {
	lfloor: "⌊",
	rfloor: "⌋",
	lceil: "⌈",
	rceil: "⌉",
	times: "×",
	cdot: "·",
	quad: "\u2003",
	qquad: "\u2003\u2003",
	Rightarrow: "⇒",
	rightarrow: "→",
	to: "→",
	leftarrow: "←",
	le: "≤",
	leq: "≤",
	ge: "≥",
	geq: "≥",
	neq: "≠",
	ne: "≠",
	approx: "≈",
	pm: "±",
	infty: "∞",
	sum: "∑",
	prod: "∏",
	alpha: "α",
	beta: "β",
	gamma: "γ",
	delta: "δ",
	epsilon: "ε",
	zeta: "ζ",
	eta: "η",
	theta: "θ",
	iota: "ι",
	kappa: "κ",
	lambda: "λ",
	mu: "μ",
	nu: "ν",
	xi: "ξ",
	pi: "π",
	rho: "ρ",
	sigma: "σ",
	tau: "τ",
	upsilon: "υ",
	phi: "φ",
	chi: "χ",
	psi: "ψ",
	omega: "ω",
	Gamma: "Γ",
	Delta: "Δ",
	Theta: "Θ",
	Lambda: "Λ",
	Xi: "Ξ",
	Pi: "Π",
	Sigma: "Σ",
	Phi: "Φ",
	Psi: "Ψ",
	Omega: "Ω",
};

const LATEX_OPERATORS = new Set(["log", "ln", "min", "max", "O"]);

export function renderLatexHtml(latex, displayMode = false) {
	const raw = String(latex ?? "").trim();
	if (!raw) return "";

	let s = escapeHtml(raw);
	s = s.replace(/\\&amp;/g, "&amp;").replace(/\\([_%{}])/g, "$1");

	s = s.replace(
		/\\(?:text|mathrm)\{([^{}]*)\}/g,
		'<span class="math-text">$1</span>',
	);
	s = s.replace(/\\mathbf\{([^{}]*)\}/g, "<strong>$1</strong>");

	let prev;
	do {
		prev = s;
		s = s.replace(
			/\\frac\{([^{}]*)\}\{([^{}]*)\}/g,
			'<span class="math-frac"><span class="math-num">$1</span><span class="math-den">$2</span></span>',
		);
		s = s.replace(/\\sqrt\{([^{}]*)\}/g, '√<span class="math-sqrt">$1</span>');
	} while (s !== prev);

	s = s.replace(/\\(bmod|mod)\b/g, '<span class="math-text"> mod </span>');
	s = s.replace(/\\([A-Za-z]+)\b/g, (match, cmd) => {
		if (Object.hasOwn(LATEX_SYMBOLS, cmd)) return LATEX_SYMBOLS[cmd];
		if (LATEX_OPERATORS.has(cmd)) {
			return `<span class="math-text">${cmd}</span>`;
		}
		return match;
	});

	s = s.replace(/\^\{([^{}]*)\}/g, "<sup>$1</sup>");
	s = s.replace(/\^([A-Za-z0-9])/g, "<sup>$1</sup>");
	s = s.replace(/_\{([^{}]*)\}/g, "<sub>$1</sub>");
	s = s.replace(/_([A-Za-z0-9])/g, "<sub>$1</sub>");

	s = s.replace(/[{}]/g, "");

	const cls = displayMode ? "math-display" : "lesson-math-inline";
	return `<span class="${cls}">${s}</span>`;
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

	const mathTokens = [];
	const withMathPlaceholders = withPlaceholders.replace(
		/(^|[^\\$])\$(?!\$)([^$\n]+?)(?<!\\)\$(?!\$)/g,
		(match, prefix, expr) => {
			const trimmed = expr.trim();
			if (!trimmed) return match;
			const idx = mathTokens.length;
			mathTokens.push(renderLatexHtml(trimmed, false));
			return `${prefix}\u0000MATH${idx}\u0000`;
		},
	);

	let html = escapeHtml(withMathPlaceholders);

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

	html = html.replace(
		/\u0000MATH(\d+)\u0000/g,
		(_, idx) => mathTokens[Number(idx)],
	);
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
		div.innerHTML = renderLatexHtml(block.latex || "", true);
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
