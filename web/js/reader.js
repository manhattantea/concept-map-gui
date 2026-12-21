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
	in: "∈",
	notin: "∉",
	dots: "…",
	ldots: "…",
	cdots: "⋯",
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

const LATEX_BLACKBOARD = {
	R: "ℝ",
	N: "ℕ",
	Z: "ℤ",
	Q: "ℚ",
	C: "ℂ",
};

const ROLE_INFO = {
	primitive: {
		label: "Primitive",
		gloss: "Base atomic object, value, or entity.",
	},
	operation: {
		label: "Operation",
		gloss: "Action, transform, or procedure applied to objects.",
	},
	composite: {
		label: "Composite",
		gloss: "Concept synthesizing two or more concepts under specific rules.",
	},
	property: {
		label: "Property",
		gloss: "Attribute, state, or invariant of an object or operation.",
	},
	representation: {
		label: "Representation",
		gloss: "Notation, canonical form, or structural model.",
	},
	constraint: {
		label: "Constraint",
		gloss: "Structural condition, requirement, or boundary.",
	},
};

const LESSON_TAG_LABELS = {
	"mental-model": "Mental model",
	"worked-example": "Worked example",
	"visual-diagram": "Visual diagram",
	"math-formula": "Math formula",
	"code-snippet": "Code snippet",
	comparison: "Comparison",
	invariants: "Invariants",
	"failure-driven": "Failure-driven",
	"interactive-quiz": "Interactive quiz",
};

const STATUS_LABELS = {
	generated: "Generated",
	edited: "Edited",
	skeleton: "Skeleton",
	external_stub: "External",
};

function formatSentenceCase(value) {
	const s = String(value ?? "").trim();
	if (!s) return "";
	return s.charAt(0).toUpperCase() + s.slice(1).replace(/[-_]+/g, " ");
}

function buildCardTooltip(conceptId) {
	const target = state.cards[conceptId];
	if (!target) return "";
	const desc = String(target.description ?? "").trim();
	return desc ? `${target.title}: ${desc}` : target.title;
}

export function renderLatexHtml(latex, displayMode = false) {
	const raw = String(latex ?? "").trim();
	if (!raw) return "";

	let s = escapeHtml(raw);
	const ttTokens = [];
	const protectUnderscore = (str) => str.replace(/_/g, "\u0000USCORE\u0000");

	// Strip \left and \right sizing directives (including invisible \left. / \right.)
	s = s.replace(/\\(?:left|right)\s*\./g, "");
	s = s.replace(/\\(?:left|right)(?![A-Za-z])/g, "");

	// Preserve escaped braces, underscores, ampersands, percent signs, and math spacing
	s = s
		.replace(/\\&amp;/g, "&amp;")
		.replace(/\\\{/g, "\u0000LBRACE\u0000")
		.replace(/\\\}/g, "\u0000RBRACE\u0000")
		.replace(/\\_/g, "\u0000USCORE\u0000")
		.replace(/\\%/g, "%")
		.replace(/\\;/g, "\u2005")
		.replace(/\\,/g, "\u2009")
		.replace(/\\:/g, "\u2005");

	// Blackboard bold (\mathbb{R|N|Z|Q|C} or unbraced \mathbb R)
	const mapBlackboard = (chars) =>
		Array.from(chars)
			.map((ch) => LATEX_BLACKBOARD[ch] || ch)
			.join("");
	s = s.replace(/\\mathbb\{([A-Za-z]+)\}/g, (_, chars) => mapBlackboard(chars));
	s = s.replace(/\\mathbb\s+([RNZQC])\b/g, (_, ch) => mapBlackboard(ch));

	// Resolve nested brace constructs bottom-up so \text{...}, \texttt{...},
	// superscripts, and subscripts inside \frac{...}{...} all render cleanly.
	let prev;
	do {
		prev = s;
		s = s.replace(/\\texttt\{([^{}]*)\}/g, (_, inner) => {
			const idx = ttTokens.length;
			ttTokens.push(`<code>${inner}</code>`);
			return `\u0000TT${idx}\u0000`;
		});
		s = s.replace(
			/\\(?:text|mathrm)\{([^{}]*)\}/g,
			(_, inner) => `<span class="math-text">${protectUnderscore(inner)}</span>`,
		);
		s = s.replace(/\\mathbf\{([^{}]*)\}/g, "<strong>$1</strong>");
		s = s.replace(
			/\\frac\{([^{}]*)\}\{([^{}]*)\}/g,
			'<span class="math-frac"><span class="math-num">$1</span><span class="math-den">$2</span></span>',
		);
		s = s.replace(/\\sqrt\{([^{}]*)\}/g, '√<span class="math-sqrt">$1</span>');
		s = s.replace(/\^\{([^{}]*)\}/g, "<sup>$1</sup>");
		s = s.replace(/_\{([^{}]*)\}/g, "<sub>$1</sub>");
	} while (s !== prev);

	s = s.replace(/\\(bmod|mod)\b/g, '<span class="math-text"> mod </span>');
	s = s.replace(/\\([A-Za-z]+)\b/g, (match, cmd) => {
		if (Object.hasOwn(LATEX_SYMBOLS, cmd)) return LATEX_SYMBOLS[cmd];
		if (LATEX_OPERATORS.has(cmd)) {
			return `<span class="math-text">${cmd}</span>`;
		}
		return match;
	});

	s = s.replace(/\^([A-Za-z0-9])/g, "<sup>$1</sup>");
	s = s.replace(/_([A-Za-z0-9])/g, "<sub>$1</sub>");

	s = s.replace(/[{}]/g, "");
	s = s.replace(/\u0000TT(\d+)\u0000/g, (_, idx) => ttTokens[Number(idx)]);
	s = s
		.replace(/\u0000LBRACE\u0000/g, "{")
		.replace(/\u0000RBRACE\u0000/g, "}")
		.replace(/\u0000USCORE\u0000/g, "_");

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
		(_, label, conceptId) => {
			const tip = buildCardTooltip(conceptId);
			const titleAttr = tip ? ` title="${escapeHtml(tip)}"` : "";
			return `<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}"${titleAttr}>${label}</a>`;
		},
	);

	html = html.replace(
		/\[\[([a-z0-9-]+)(?:\|([^\]]+))?\]\]/g,
		(_, conceptId, explicitLabel) => {
			const fallback = state.cards[conceptId]?.title || conceptId;
			const label = explicitLabel ? explicitLabel.trim() : escapeHtml(fallback);
			const tip = buildCardTooltip(conceptId);
			const titleAttr = tip ? ` title="${escapeHtml(tip)}"` : "";
			return `<a class="wikilink" href="#${conceptId}" data-concept-id="${conceptId}"${titleAttr}>${label}</a>`;
		},
	);

	html = html.replace(
		/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
		(_, label, url) =>
			`<a class="wikilink" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`,
	);

	html = html.replace(
		/\[([^\]]+)\]\(#([A-Za-z0-9_-]+)\)/g,
		(_, label, anchorId) => {
			const cleanId = anchorId.toLowerCase();
			return `<a class="wikilink anchor-link" href="#${cleanId}" data-anchor-id="${cleanId}">${label}</a>`;
		},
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
			out.push(
				`<div class="table-scroll"><table>${thead}${tbody}</table></div>`,
			);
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

let trackedSectionHeadings = [];
const trackedSectionEntries = new Map();
let sectionRailCloseTimer = 0;
let sectionRailWired = false;
let sectionScrollWired = false;
let sectionScrollRaf = 0;
let programmaticScrollLock = null;

function slugifyHeading(text) {
	const base = String(text ?? "")
		.toLowerCase()
		.replace(/[`*_~]/g, "")
		.replace(/[^a-z0-9]+/g, "-")
		.replace(/^-+|-+$/g, "");
	return base || "section";
}

function assignUniqueHeadingId(el, rawText, usedIds) {
	const base = slugifyHeading(rawText);
	const count = usedIds.get(base) || 0;
	usedIds.set(base, count + 1);
	el.id = count === 0 ? base : `${base}-${count + 1}`;
	return el.id;
}

function setActiveSection(activeId) {
	const rail = $("reader-section-rail");
	const popoverOpen = Boolean(rail && rail.classList.contains("open"));
	for (const [id, entry] of trackedSectionEntries) {
		const isActive = id === activeId;
		entry.tick.classList.toggle("active", isActive);
		entry.item.classList.toggle("active", isActive);
		if (isActive) {
			entry.tick.setAttribute("aria-current", "true");
			entry.item.setAttribute("aria-current", "true");
			if (popoverOpen) {
				entry.item.scrollIntoView({ block: "nearest" });
			}
		} else {
			entry.tick.removeAttribute("aria-current");
			entry.item.removeAttribute("aria-current");
		}
	}
}

function updateActiveSectionFromScroll() {
	if (!trackedSectionHeadings.length) return;
	const readerScroll = $("reader-scroll");
	if (!readerScroll) return;

	if (
		programmaticScrollLock &&
		performance.now() < programmaticScrollLock.expiresAt
	) {
		if (trackedSectionEntries.has(programmaticScrollLock.targetId)) {
			setActiveSection(programmaticScrollLock.targetId);
			return;
		}
	} else {
		programmaticScrollLock = null;
	}

	const atBottom =
		readerScroll.scrollTop + readerScroll.clientHeight >=
		readerScroll.scrollHeight - 8;
	if (atBottom) {
		const last = trackedSectionHeadings[trackedSectionHeadings.length - 1];
		setActiveSection(last.id);
		return;
	}

	const scrollRect = readerScroll.getBoundingClientRect();
	let activeId = trackedSectionHeadings[0].id;
	for (const heading of trackedSectionHeadings) {
		const relTop = heading.getBoundingClientRect().top - scrollRect.top;
		if (relTop <= 36) {
			activeId = heading.id;
		} else {
			break;
		}
	}
	setActiveSection(activeId);
}

function ensureSectionScrollWired() {
	if (sectionScrollWired) return;
	const readerScroll = $("reader-scroll");
	if (!readerScroll) return;
	sectionScrollWired = true;
	const clearProgrammaticLock = () => {
		programmaticScrollLock = null;
	};
	readerScroll.addEventListener("wheel", clearProgrammaticLock, {
		passive: true,
	});
	readerScroll.addEventListener("touchstart", clearProgrammaticLock, {
		passive: true,
	});
	readerScroll.addEventListener("pointerdown", clearProgrammaticLock, {
		passive: true,
	});
	readerScroll.addEventListener(
		"scroll",
		() => {
			if (sectionScrollRaf) return;
			sectionScrollRaf = window.requestAnimationFrame(() => {
				sectionScrollRaf = 0;
				updateActiveSectionFromScroll();
			});
		},
		{ passive: true },
	);
	window.addEventListener("hashchange", () => {
		const hash = window.location.hash.replace(/^#/, "").trim();
		if (hash) scrollReaderToAnchor(hash, true);
	});
}

export function scrollReaderToAnchor(anchorId, smooth = true) {
	const clean = String(anchorId ?? "")
		.replace(/^#/, "")
		.trim()
		.toLowerCase();
	if (!clean) return false;

	const readerScroll = $("reader-scroll");
	const contentEl = $("reader-content");
	if (!readerScroll || !contentEl) return false;

	let target = null;
	for (const candidate of contentEl.querySelectorAll("[id]")) {
		if (candidate.id.toLowerCase() === clean) {
			target = candidate;
			break;
		}
	}
	if (!target) return false;

	const scrollRect = readerScroll.getBoundingClientRect();
	const targetRect = target.getBoundingClientRect();
	const nextTop = Math.max(
		0,
		readerScroll.scrollTop + (targetRect.top - scrollRect.top) - 12,
	);
	const reducedMotion =
		window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches || false;
	readerScroll.scrollTo({
		top: nextTop,
		behavior: smooth && !reducedMotion ? "smooth" : "auto",
	});
	if (trackedSectionEntries.has(target.id)) {
		programmaticScrollLock = {
			targetId: target.id,
			expiresAt: performance.now() + 900,
		};
		setActiveSection(target.id);
	}
	return true;
}

function renderSectionRail(contentEl) {
	const rail = $("reader-section-rail");
	if (!rail) return;

	programmaticScrollLock = null;
	if (sectionRailCloseTimer) {
		window.clearTimeout(sectionRailCloseTimer);
		sectionRailCloseTimer = 0;
	}
	trackedSectionEntries.clear();
	trackedSectionHeadings = Array.from(
		contentEl.querySelectorAll(":scope > h2"),
	).filter((h) => Boolean(h.id));
	rail.innerHTML = "";
	rail.classList.remove("open");

	if (trackedSectionHeadings.length < 2) {
		rail.hidden = true;
		return;
	}

	const popover = document.createElement("div");
	popover.className = "section-rail-popover";

	const header = document.createElement("div");
	header.className = "section-rail-popover-header";
	const headerTitle = document.createElement("span");
	headerTitle.className = "section-rail-popover-title";
	headerTitle.textContent = "Sections";
	const headerCount = document.createElement("span");
	headerCount.className = "section-rail-popover-count";
	headerCount.textContent = String(trackedSectionHeadings.length);
	header.append(headerTitle, headerCount);

	const list = document.createElement("div");
	list.className = "section-rail-list";
	popover.append(header, list);

	const ticks = document.createElement("div");
	ticks.className = "section-rail-ticks";

	for (let idx = 0; idx < trackedSectionHeadings.length; idx += 1) {
		const heading = trackedSectionHeadings[idx];
		const label = (heading.textContent || "").trim();

		const tick = document.createElement("button");
		tick.type = "button";
		tick.className = "section-rail-tick";
		tick.title = label;
		tick.setAttribute("aria-label", `#${idx + 1} ${label}`);
		const bar = document.createElement("span");
		bar.className = "section-rail-tick-bar";
		bar.setAttribute("aria-hidden", "true");
		tick.appendChild(bar);
		tick.addEventListener("click", () => {
			scrollReaderToAnchor(heading.id, true);
		});

		const item = document.createElement("button");
		item.type = "button";
		item.className = "section-rail-item";
		item.title = label;
		const indexSpan = document.createElement("span");
		indexSpan.className = "section-rail-index";
		indexSpan.textContent = `#${idx + 1}`;
		const labelSpan = document.createElement("span");
		labelSpan.className = "section-rail-label";
		labelSpan.textContent = label;
		item.append(indexSpan, labelSpan);
		item.addEventListener("click", () => {
			scrollReaderToAnchor(heading.id, true);
			if (sectionRailCloseTimer) {
				window.clearTimeout(sectionRailCloseTimer);
				sectionRailCloseTimer = 0;
			}
			rail.classList.remove("open");
		});

		ticks.appendChild(tick);
		list.appendChild(item);
		trackedSectionEntries.set(heading.id, { tick, item });
	}

	rail.append(popover, ticks);
	rail.hidden = false;

	if (!sectionRailWired) {
		sectionRailWired = true;
		const openPopover = () => {
			if (sectionRailCloseTimer) {
				window.clearTimeout(sectionRailCloseTimer);
				sectionRailCloseTimer = 0;
			}
			rail.classList.add("open");
		};
		const closePopoverNow = () => {
			if (sectionRailCloseTimer) {
				window.clearTimeout(sectionRailCloseTimer);
				sectionRailCloseTimer = 0;
			}
			rail.classList.remove("open");
		};
		rail.addEventListener("pointerenter", openPopover);
		rail.addEventListener("focusin", openPopover);
		// delay close so cursor transit from ticks to popover never flickers
		rail.addEventListener("pointerleave", () => {
			if (sectionRailCloseTimer) window.clearTimeout(sectionRailCloseTimer);
			sectionRailCloseTimer = window.setTimeout(() => {
				sectionRailCloseTimer = 0;
				rail.classList.remove("open");
			}, 120);
		});
		rail.addEventListener("focusout", (ev) => {
			if (!rail.contains(ev.relatedTarget)) {
				closePopoverNow();
			}
		});
		rail.addEventListener("keydown", (ev) => {
			if (ev.key === "Escape") {
				closePopoverNow();
			}
		});
	}

	ensureSectionScrollWired();
	setActiveSection(trackedSectionHeadings[0].id);
}

export function renderLessonBlock(block, card, headingIds = null) {
	if (!block || !block.type) return null;

	if (block.type === "heading") {
		const level = Math.max(2, Math.min(4, Number(block.level) || 2));
		const el = document.createElement(`h${level}`);
		el.innerHTML = renderInlineMarkdown(block.text);
		if (headingIds) {
			assignUniqueHeadingId(el, el.textContent || block.text, headingIds);
		}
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

		const actions = document.createElement("div");
		actions.className = "code-actions";

		const wrapBtn = document.createElement("button");
		wrapBtn.type = "button";
		wrapBtn.className = "code-wrap-btn";
		wrapBtn.textContent = "Wrap";
		wrapBtn.setAttribute("aria-pressed", "false");
		wrapBtn.title = "Toggle line wrapping";
		wrapBtn.addEventListener("click", () => {
			const wrapped = wrap.classList.toggle("wrapped");
			wrapBtn.classList.toggle("active", wrapped);
			wrapBtn.setAttribute("aria-pressed", String(wrapped));
		});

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

		actions.append(wrapBtn, copyBtn);
		header.append(lang, actions);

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
			const childEl = renderLessonBlock(child, card, headingIds);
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
		const tip = buildCardTooltip(id);
		if (tip) chip.title = tip;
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
		renderSectionRail(contentEl);
		contentEl.innerHTML =
			'<div class="reader-empty">Select a concept to begin reading.</div>';
		return;
	}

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

	const metaBar = document.createElement("div");
	metaBar.className = "card-meta";
	if (card.domain) {
		const domainEl = document.createElement("span");
		domainEl.className = "meta-item";
		domainEl.textContent = formatSentenceCase(card.domain);
		metaBar.appendChild(domainEl);
	}
	if (card.role) {
		const roleMeta = ROLE_INFO[card.role];
		const roleEl = document.createElement("span");
		roleEl.className = "meta-item";
		roleEl.textContent = roleMeta
			? roleMeta.label
			: formatSentenceCase(card.role);
		if (roleMeta?.gloss) roleEl.title = roleMeta.gloss;
		metaBar.appendChild(roleEl);
	}
	if (card.depth_tier) {
		const depthEl = document.createElement("span");
		depthEl.className = "meta-item";
		depthEl.textContent = formatSentenceCase(card.depth_tier);
		metaBar.appendChild(depthEl);
	}
	const statusEl = document.createElement("span");
	statusEl.className = `status-badge ${card.status}`;
	statusEl.textContent =
		STATUS_LABELS[card.status] || formatSentenceCase(card.status);
	metaBar.appendChild(statusEl);

	const tierEl = document.createElement("span");
	tierEl.className = "tier-badge";
	tierEl.textContent = `Tier ${card.tier}`;
	metaBar.appendChild(tierEl);

	if (card.foundational) {
		const foundEl = document.createElement("span");
		foundEl.className = "meta-badge foundational";
		foundEl.textContent = "Foundational";
		foundEl.title = "Foundational stop-card with no further prerequisites.";
		metaBar.appendChild(foundEl);
	}
	if (card.in_scope === false) {
		const scopeEl = document.createElement("span");
		scopeEl.className = "meta-badge out-of-scope";
		scopeEl.textContent = "External prerequisite";
		scopeEl.title =
			"Prerequisite pulled in from outside the primary concept map domain.";
		metaBar.appendChild(scopeEl);
	}
	contentEl.appendChild(metaBar);

	if (card.tags && card.tags.length) {
		const tagRow = document.createElement("div");
		tagRow.className = "tag-row";
		for (const tag of card.tags) {
			const pill = document.createElement("span");
			pill.className = "tag-pill";
			pill.textContent = tag;
			tagRow.appendChild(pill);
		}
		contentEl.appendChild(tagRow);
	}

	if (!card.blocks || !card.blocks.length) {
		const stub = document.createElement("div");
		stub.className = "lesson-callout kind-note";
		const stubTitle = document.createElement("div");
		stubTitle.className = "callout-title";
		stubTitle.textContent = card.is_external
			? "External concept stub"
			: "Lesson skeleton";
		stub.appendChild(stubTitle);

		const stubBody = document.createElement("p");
		stubBody.textContent =
			"This concept card does not have a full lesson yet. Explore its prerequisites or related concepts below.";
		stub.appendChild(stubBody);

		if (Array.isArray(card.lesson_tags) && card.lesson_tags.length) {
			const planRow = document.createElement("div");
			planRow.className = "lesson-plan-row";
			const planLabel = document.createElement("span");
			planLabel.className = "lesson-plan-label";
			planLabel.textContent = "Planned elements:";
			planRow.appendChild(planLabel);
			for (const lt of card.lesson_tags) {
				const tagEl = document.createElement("span");
				tagEl.className = "tag-pill";
				tagEl.textContent = LESSON_TAG_LABELS[lt] || formatSentenceCase(lt);
				planRow.appendChild(tagEl);
			}
			stub.appendChild(planRow);
		}
		contentEl.appendChild(stub);
	} else {
		const headingIds = new Map();
		for (const block of card.blocks) {
			const blockEl = renderLessonBlock(block, card, headingIds);
			if (blockEl) contentEl.appendChild(blockEl);
		}
	}

	renderSectionRail(contentEl);

	const footer = document.createElement("div");
	footer.className = "reader-footer";
	const composedIds = Array.isArray(card.composed_of) ? card.composed_of : [];
	const composedSet = new Set(composedIds);
	const directPrereqIds = (card.prerequisites || []).filter(
		(id) => !composedSet.has(id),
	);
	const composedSection = createChipSection(
		"Composed of",
		composedIds,
		onNavigate,
	);
	const prereqSection = createChipSection(
		composedIds.length ? "Other prerequisites" : "Prerequisites",
		directPrereqIds,
		onNavigate,
	);
	const usedBySection = createChipSection("Used by", card.used_by, onNavigate);
	const relatedSection = createChipSection("Related", card.related, onNavigate);

	if (composedSection) footer.appendChild(composedSection);
	if (prereqSection) footer.appendChild(prereqSection);
	if (usedBySection) footer.appendChild(usedBySection);
	if (relatedSection) footer.appendChild(relatedSection);
	if (footer.childElementCount > 0) {
		contentEl.appendChild(footer);
	}
}
