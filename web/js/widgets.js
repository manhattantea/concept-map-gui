import { renderInlineMarkdown } from "./reader.js";
import { SVG_NS, state, truncateText } from "./state.js";

export function createDiagramWidget(spec) {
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

export function createStepperWidget(widgetKey, spec) {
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

export function createQuizWidget(widgetKey, spec) {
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
