import { renderInlineMarkdown } from "./reader.js";
import { SVG_NS, state, truncateText } from "./state.js";

export function createDiagramWidget(spec, highlight = null) {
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

	// <~>
	// Resolves diagram node titles/subtitles from schema fields (title/subtitle)
	// with fallback to legacy (label/sublabel), and applies optional active/visited
	// highlights when invoked by a mode="graph" stepper.
	// <~>
	for (const item of posById.values()) {
		// read nodeTitle as item.node.title || item.node.label || item.node.id
		// read nodeSubtitle as item.node.subtitle || item.node.sublabel || ""
		// resolve fill and stroke colors from toneColors[item.node.tone] (including "warning" -> amber)
		// if highlight is provided
		// if item.node.id is in highlight.activeNodes -> override border/fill with accent highlight
		// else if item.node.id is in highlight.visitedNodes -> override border/fill with green highlight
		// render rounded SVG <rect> and centered <text> for nodeTitle (max 28 chars) and optional nodeSubtitle (max 34 chars)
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

		// <~>
		// Dispatches stepper body rendering by spec.mode ("cells", "trace", or "graph")
		// to match the concept-map schema while preserving Prev/Next navigation and step notes.
		// <~>
		// read mode as spec.mode || "cells"

		// if mode is "trace"
		// if step.action is present
		// render action banner (.stepper-trace-action) with renderInlineMarkdown(step.action)
		// build changedSet from step.changed array
		// render 2-column state table (.stepper-trace-table) iterating Object.entries(step.state || {})
		// for each [field, val] pair
		// mark row with .changed when changedSet has field
		// render monospace field cell and formatted value cell
		// else if mode is "graph"
		// build highlight sets from step.active_nodes, step.visited_nodes, and step.active_edges
		// call createDiagramWidget with { nodes: spec.nodes, edges: spec.edges, direction: spec.direction } and highlight
		// strip outer .widget-card border on embedded diagram and append to card
		// else (default "cells" mode)
		// read cells from step.cells or step.items (empty array fallback)
		// read stepStates map from step.states || {}
		// read indexLabels array from spec.index_labels || []
		// normalize step.pointers into topPointersByIdx and bottomPointersByIdx maps:
		// if Array.isArray(step.pointers) -> group { index, label, position, tone } by index and top/bottom position
		// else if step.pointers is plain object -> map [name, idx] entries into topPointersByIdx
		// render horizontal flex row (.stepper-cells) with one .stepper-cell-wrap per cell:
		// render top pointer pill(s) (or hidden placeholder when none) with optional tone-<tone> class
		// render .stepper-cell box applying state-<state> from stepStates[String(cellIdx)] || cellObj.state
		// inside box render main label (cellObj.label ?? cellObj.value ?? "") and optional .stepper-cell-sub (cellObj.sub)
		// render index label (.stepper-idx) from indexLabels[cellIdx] ?? String(cellIdx)
		// if bottomPointersByIdx has entries for cellIdx -> render bottom pointer pill(s) below index label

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

// <~>
// Renders interactive multiple-choice quiz cards supporting both the concept-map
// schema (title, intro, questions: [{ prompt, options: [{ label, explain }], answer }])
// and legacy single-question specs, tracking per-question selections in state.quizSelections.
// <~>
export function createQuizWidget(widgetKey, spec) {
	const card = document.createElement("div");
	card.className = "widget-card";

	// normalize spec into a questions array:
	// if Array.isArray(spec.questions) and spec.questions.length > 0 -> use spec.questions
	// else if Array.isArray(spec.options) -> wrap single legacy spec into a 1-item questions array
	// else -> empty array

	const renderIntoCard = () => {
		card.innerHTML = "";
		// if spec.title is present -> render .widget-title header
		// if spec.intro is present -> render .quiz-intro paragraph via renderInlineMarkdown(spec.intro)
		// if questions is empty -> render muted fallback "No quiz questions defined." and return

		// iterate questions with index qIdx:
		// compute selection key `${widgetKey}:q${qIdx}` and read chosen from state.quizSelections
		// read correctIdx from q.answer ?? q.correct_index ?? q.answer_index ?? 0
		// render .quiz-question-block container with numbered prompt (.quiz-question) via renderInlineMarkdown(q.prompt || q.question)
		// render .quiz-options stack of buttons for each option (supporting { label, explain } or plain string):
		// if chosen !== undefined -> add .correct to correctIdx button, and .incorrect to chosen button when wrong
		// on click -> store optIdx in state.quizSelections[selKey] and call renderIntoCard()
		// if chosen !== undefined
		// resolve explanation text from chosenOption.explain || q.explanation || spec.explanation
		// if explanation exists -> render .quiz-explanation box (with .incorrect border when chosen !== correctIdx)
	};

	renderIntoCard();
	return card;
}
