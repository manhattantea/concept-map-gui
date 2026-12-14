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
		warning: { fill: "var(--amber-soft)", stroke: "var(--amber)" },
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
		const nodeTitle = item.node.title || item.node.label || item.node.id;
		const nodeSubtitle = item.node.subtitle || item.node.sublabel || "";
		const tone = toneColors[item.node.tone] || toneColors.muted;
		let fill = tone.fill;
		let stroke = tone.stroke;
		let strokeWidth = "1.5";

		if (highlight) {
			if (highlight.activeNodes?.has(item.node.id)) {
				fill = "var(--accent-soft)";
				stroke = "var(--accent)";
				strokeWidth = "2.2";
			} else if (highlight.visitedNodes?.has(item.node.id)) {
				fill = "var(--green-soft)";
				stroke = "var(--green)";
				strokeWidth = "1.8";
			}
		}

		const rect = document.createElementNS(SVG_NS, "rect");
		rect.setAttribute("x", String(item.x));
		rect.setAttribute("y", String(item.y));
		rect.setAttribute("width", String(item.w));
		rect.setAttribute("height", String(item.h));
		rect.setAttribute("rx", "8");
		rect.setAttribute("fill", fill);
		rect.setAttribute("stroke", stroke);
		rect.setAttribute("stroke-width", strokeWidth);
		svg.appendChild(rect);

		const titleEl = document.createElementNS(SVG_NS, "text");
		titleEl.setAttribute("x", String(item.cx));
		titleEl.setAttribute("y", String(nodeSubtitle ? item.cy - 5 : item.cy + 4));
		titleEl.setAttribute("text-anchor", "middle");
		titleEl.setAttribute("fill", "var(--text-heading)");
		titleEl.setAttribute("font-size", "12.5");
		titleEl.setAttribute("font-weight", "600");
		titleEl.textContent = truncateText(String(nodeTitle), 28);
		svg.appendChild(titleEl);

		if (nodeSubtitle) {
			const subEl = document.createElementNS(SVG_NS, "text");
			subEl.setAttribute("x", String(item.cx));
			subEl.setAttribute("y", String(item.cy + 13));
			subEl.setAttribute("text-anchor", "middle");
			subEl.setAttribute("fill", "var(--text-muted)");
			subEl.setAttribute("font-size", "11");
			subEl.textContent = truncateText(String(nodeSubtitle), 34);
			svg.appendChild(subEl);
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

		const mode = spec.mode || "cells";

		if (mode === "trace") {
			if (step.action) {
				const actionEl = document.createElement("div");
				actionEl.className = "stepper-trace-action";
				actionEl.innerHTML = renderInlineMarkdown(step.action);
				card.appendChild(actionEl);
			}
			const changedSet = new Set(
				Array.isArray(step.changed) ? step.changed : [],
			);
			const table = document.createElement("table");
			table.className = "stepper-trace-table";
			const tbody = document.createElement("tbody");
			for (const [field, val] of Object.entries(step.state || {})) {
				const tr = document.createElement("tr");
				if (changedSet.has(field)) tr.className = "changed";
				const tdKey = document.createElement("td");
				tdKey.className = "trace-key";
				tdKey.textContent = field;
				const tdVal = document.createElement("td");
				tdVal.className = "trace-val";
				tdVal.textContent =
					val !== null && typeof val === "object"
						? JSON.stringify(val)
						: String(val ?? "");
				tr.append(tdKey, tdVal);
				tbody.appendChild(tr);
			}
			table.appendChild(tbody);
			card.appendChild(table);
		} else if (mode === "graph") {
			const highlight = {
				activeNodes: new Set(step.active_nodes || []),
				visitedNodes: new Set(step.visited_nodes || []),
				activeEdges: new Set(step.active_edges || []),
			};
			const embedded = createDiagramWidget(
				{
					nodes: spec.nodes,
					edges: spec.edges,
					direction: spec.direction,
				},
				highlight,
			);
			embedded.classList.remove("widget-card");
			card.appendChild(embedded);
		} else {
			const cells = Array.isArray(step.cells)
				? step.cells
				: Array.isArray(step.items)
					? step.items
					: [];
			const stepStates =
				step.states && typeof step.states === "object" ? step.states : {};
			const indexLabels = Array.isArray(spec.index_labels)
				? spec.index_labels
				: [];

			const topPointersByIdx = new Map();
			const bottomPointersByIdx = new Map();
			const addPointer = (map, cellIdx, entry) => {
				if (!map.has(cellIdx)) map.set(cellIdx, []);
				map.get(cellIdx).push(entry);
			};

			if (Array.isArray(step.pointers)) {
				for (const ptr of step.pointers) {
					if (!ptr || !Number.isFinite(ptr.index)) continue;
					const targetMap =
						ptr.position === "bottom" ? bottomPointersByIdx : topPointersByIdx;
					addPointer(targetMap, ptr.index, {
						label: ptr.label ?? "",
						tone: ptr.tone || "",
					});
				}
			} else if (step.pointers && typeof step.pointers === "object") {
				for (const [name, ptrIdx] of Object.entries(step.pointers)) {
					if (!Number.isFinite(ptrIdx)) continue;
					addPointer(topPointersByIdx, ptrIdx, { label: name, tone: "" });
				}
			}

			const row = document.createElement("div");
			row.className = "stepper-cells";

			cells.forEach((rawCell, cellIdx) => {
				const cellObj =
					rawCell && typeof rawCell === "object" ? rawCell : { value: rawCell };
				const wrap = document.createElement("div");
				wrap.className = "stepper-cell-wrap";

				const topPtrs = topPointersByIdx.get(cellIdx) || [];
				if (topPtrs.length) {
					for (const ptr of topPtrs) {
						const pill = document.createElement("span");
						pill.className = `stepper-ptr${ptr.tone ? ` tone-${ptr.tone}` : ""}`;
						pill.textContent = ptr.label;
						wrap.appendChild(pill);
					}
				} else {
					const emptyPtr = document.createElement("span");
					emptyPtr.className = "stepper-ptr empty";
					emptyPtr.textContent = "·";
					wrap.appendChild(emptyPtr);
				}

				const box = document.createElement("div");
				const cellState = stepStates[String(cellIdx)] || cellObj.state;
				box.className = `stepper-cell${cellState ? ` state-${cellState}` : ""}`;

				const main = document.createElement("div");
				main.textContent = String(cellObj.label ?? cellObj.value ?? "");
				box.appendChild(main);

				if (cellObj.sub) {
					const sub = document.createElement("div");
					sub.className = "stepper-cell-sub";
					sub.textContent = String(cellObj.sub);
					box.appendChild(sub);
				}
				wrap.appendChild(box);

				const idxEl = document.createElement("span");
				idxEl.className = "stepper-idx";
				idxEl.textContent = String(indexLabels[cellIdx] ?? cellIdx);
				wrap.appendChild(idxEl);

				const bottomPtrs = bottomPointersByIdx.get(cellIdx) || [];
				for (const ptr of bottomPtrs) {
					const pill = document.createElement("span");
					pill.className = `stepper-ptr${ptr.tone ? ` tone-${ptr.tone}` : ""}`;
					pill.textContent = ptr.label;
					wrap.appendChild(pill);
				}

				row.appendChild(wrap);
			});

			card.appendChild(row);
		}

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

	const questions =
		Array.isArray(spec.questions) && spec.questions.length > 0
			? spec.questions
			: Array.isArray(spec.options)
				? [spec]
				: [];

	const renderIntoCard = () => {
		card.innerHTML = "";

		if (spec.title) {
			const title = document.createElement("div");
			title.className = "widget-title";
			title.textContent = spec.title;
			card.appendChild(title);
		}

		if (spec.intro) {
			const intro = document.createElement("p");
			intro.className = "quiz-intro";
			intro.innerHTML = renderInlineMarkdown(spec.intro);
			card.appendChild(intro);
		}

		if (!questions.length) {
			const empty = document.createElement("div");
			empty.className = "widget-caption";
			empty.textContent = "No quiz questions defined.";
			card.appendChild(empty);
			return;
		}

		questions.forEach((q, qIdx) => {
			const selKey = `${widgetKey}:q${qIdx}`;
			const chosen = state.quizSelections[selKey];
			const correctIdx = q.answer ?? q.correct_index ?? q.answer_index ?? 0;

			const block = document.createElement("div");
			block.className = "quiz-question-block";

			const promptEl = document.createElement("div");
			promptEl.className = "quiz-question";
			const prefix = questions.length > 1 ? `${qIdx + 1}. ` : "";
			promptEl.innerHTML = `${prefix}${renderInlineMarkdown(q.prompt || q.question || "")}`;
			block.appendChild(promptEl);

			const optionsWrap = document.createElement("div");
			optionsWrap.className = "quiz-options";
			const opts = Array.isArray(q.options) ? q.options : [];

			opts.forEach((opt, optIdx) => {
				const optObj =
					opt && typeof opt === "object" ? opt : { label: String(opt ?? "") };
				const btn = document.createElement("button");
				btn.type = "button";
				btn.className = "quiz-option-btn";
				btn.innerHTML = renderInlineMarkdown(optObj.label ?? "");

				if (chosen !== undefined) {
					if (optIdx === correctIdx) {
						btn.classList.add("correct");
					} else if (optIdx === chosen) {
						btn.classList.add("incorrect");
					}
				}

				btn.addEventListener("click", () => {
					state.quizSelections[selKey] = optIdx;
					renderIntoCard();
				});
				optionsWrap.appendChild(btn);
			});

			block.appendChild(optionsWrap);

			if (chosen !== undefined) {
				const chosenOpt = opts[chosen];
				const chosenExplain =
					chosenOpt && typeof chosenOpt === "object" ? chosenOpt.explain : "";
				const explanation = chosenExplain || q.explanation || spec.explanation;
				if (explanation) {
					const expEl = document.createElement("div");
					expEl.className = `quiz-explanation${chosen !== correctIdx ? " incorrect" : ""}`;
					expEl.innerHTML = renderInlineMarkdown(explanation);
					block.appendChild(expEl);
				}
			}

			card.appendChild(block);
		});
	};

	renderIntoCard();
	return card;
}
