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

const STEP_KINDS = new Set(["normal", "attempt", "failure", "patch"]);

const STEP_KIND_LABELS = {
	attempt: "TRY",
	failure: "BUG",
	patch: "FIX",
};

function normalizeStepKind(rawKind) {
	const k = String(rawKind ?? "normal").toLowerCase();
	return STEP_KINDS.has(k) ? k : "normal";
}

function normalizeHexTone(rawTone) {
	const t = String(rawTone ?? "active").toLowerCase();
	if (
		t === "active" ||
		t === "found" ||
		t === "warning" ||
		t === "compare" ||
		t === "muted"
	) {
		return t;
	}
	if (t === "green") return "found";
	if (t === "accent" || t === "error" || t === "red") return "warning";
	if (t === "highlight" || t === "amber") return "compare";
	if (t === "blue" || t === "primary") return "active";
	return "active";
}

function formatHexAddress(addr) {
	const safe = Math.max(0, Math.floor(Number(addr) || 0));
	return `0x${safe.toString(16).toUpperCase().padStart(4, "0")}`;
}

function parseHexByte(rawByte) {
	const cleaned = String(rawByte ?? "")
		.trim()
		.replace(/^0x/i, "");
	const value = Number.parseInt(cleaned, 16);
	if (!Number.isFinite(value) || value < 0 || value > 255) {
		return {
			display: String(rawByte ?? "--").toUpperCase(),
			valid: false,
			value: null,
			binary: null,
			ascii: null,
		};
	}
	const display = value.toString(16).toUpperCase().padStart(2, "0");
	const binary = value.toString(2).padStart(8, "0");
	const ascii = value >= 32 && value <= 126 ? String.fromCharCode(value) : null;
	return { display, valid: true, value, binary, ascii };
}

function buildHexInspector(byteIndex, rawByte, baseAddress) {
	const bar = document.createElement("div");
	bar.className = "hex-inspector";
	bar.setAttribute("aria-live", "polite");

	if (byteIndex === null || byteIndex === undefined || rawByte === undefined) {
		bar.classList.add("empty");
		bar.textContent =
			"Click any byte cell to inspect its 8-bit binary breakdown.";
		return bar;
	}

	const parsed = parseHexByte(rawByte);
	const addrStr = formatHexAddress(baseAddress + byteIndex);

	const addrBadge = document.createElement("span");
	addrBadge.className = "hex-inspector-addr";
	addrBadge.textContent = addrStr;
	bar.appendChild(addrBadge);

	const breakdown = document.createElement("span");
	breakdown.className = "hex-inspector-formula";
	if (parsed.valid) {
		const asciiPart = parsed.ascii ? ` · '${parsed.ascii}'` : "";
		breakdown.textContent = `0x${parsed.display} = ${parsed.binary} = ${parsed.value}${asciiPart}`;
	} else {
		breakdown.textContent = parsed.display;
	}
	bar.appendChild(breakdown);

	return bar;
}

function createHexGridView(widgetKey, spec, step) {
	const container = document.createElement("div");
	container.className = "hex-grid-block";

	const bytesPerRow = Number(spec.bytes_per_row) === 16 ? 16 : 8;
	const baseAddress = Number.isFinite(Number(spec.base_address))
		? Number(spec.base_address)
		: 0;
	const bytes = Array.isArray(step.bytes) ? step.bytes : [];
	const highlights =
		step.highlights && typeof step.highlights === "object"
			? step.highlights
			: {};
	const spans = Array.isArray(step.spans) ? step.spans : [];
	const pointers = Array.isArray(step.pointers) ? step.pointers : [];

	// Map span styling onto byte indices (explicit highlights take precedence)
	const spanInfoByIdx = new Map();
	for (const span of spans) {
		if (!span) continue;
		const start = Number(span.start);
		const length = Number(span.length);
		if (!Number.isFinite(start) || !Number.isFinite(length) || length <= 0) {
			continue;
		}
		const tone = normalizeHexTone(span.tone);
		const end = start + length - 1;
		for (let i = start; i <= end; i += 1) {
			if (!spanInfoByIdx.has(i)) {
				spanInfoByIdx.set(i, {
					tone,
					isStart: i === start,
					isEnd: i === end,
					label: span.label || "",
				});
			}
		}
	}

	const pointersByIdx = new Map();
	for (const ptr of pointers) {
		if (!ptr || !Number.isFinite(Number(ptr.index))) continue;
		const idx = Number(ptr.index);
		if (!pointersByIdx.has(idx)) pointersByIdx.set(idx, []);
		pointersByIdx.get(idx).push({
			label: String(ptr.label ?? ""),
			tone: ptr.tone ? normalizeHexTone(ptr.tone) : "",
			rawTone: String(ptr.tone ?? ""),
		});
	}

	let selectedIdx = state.hexSelectedIndex[widgetKey];
	if (
		!Number.isInteger(selectedIdx) ||
		selectedIdx < 0 ||
		selectedIdx >= bytes.length
	) {
		selectedIdx = null;
	}

	const scrollWrap = document.createElement("div");
	scrollWrap.className = "hex-grid-scroll";

	const grid = document.createElement("div");
	grid.className = `hex-grid cols-${bytesPerRow}`;
	grid.style.setProperty("--hex-cols", String(bytesPerRow));

	// Column header row
	const headerRow = document.createElement("div");
	headerRow.className = "hex-grid-row hex-grid-header";
	const corner = document.createElement("div");
	corner.className = "hex-addr-gutter";
	corner.textContent = "Addr";
	headerRow.appendChild(corner);

	for (let c = 0; c < bytesPerRow; c += 1) {
		const colEl = document.createElement("div");
		colEl.className = "hex-col-hdr";
		colEl.textContent = `+${c.toString(16).toUpperCase()}`;
		headerRow.appendChild(colEl);
	}
	grid.appendChild(headerRow);

	const inspectorMount = document.createElement("div");
	inspectorMount.className = "hex-inspector-mount";
	const renderInspector = () => {
		inspectorMount.innerHTML = "";
		inspectorMount.appendChild(
			buildHexInspector(
				selectedIdx,
				selectedIdx !== null ? bytes[selectedIdx] : undefined,
				baseAddress,
			),
		);
	};

	const cellButtons = new Map();
	const rowCount = Math.max(1, Math.ceil(bytes.length / bytesPerRow));

	for (let r = 0; r < rowCount; r += 1) {
		const rowEl = document.createElement("div");
		rowEl.className = "hex-grid-row";

		const rowStart = r * bytesPerRow;
		const addrEl = document.createElement("div");
		addrEl.className = "hex-addr-gutter";
		addrEl.textContent = formatHexAddress(baseAddress + rowStart);
		rowEl.appendChild(addrEl);

		for (let c = 0; c < bytesPerRow; c += 1) {
			const byteIdx = rowStart + c;
			const slot = document.createElement("div");
			slot.className = "hex-byte-slot";

			if (byteIdx >= bytes.length) {
				slot.classList.add("empty");
				rowEl.appendChild(slot);
				continue;
			}

			const ptrs = pointersByIdx.get(byteIdx) || [];
			if (ptrs.length) {
				const ptrWrap = document.createElement("div");
				ptrWrap.className = "hex-ptr-stack";
				for (const ptr of ptrs) {
					const pill = document.createElement("span");
					const toneClass = ptr.rawTone ? ` tone-${ptr.rawTone}` : "";
					pill.className = `stepper-ptr${toneClass}`;
					pill.textContent = ptr.label;
					ptrWrap.appendChild(pill);
				}
				slot.appendChild(ptrWrap);
			}

			const parsed = parseHexByte(bytes[byteIdx]);
			const explicitState = highlights[String(byteIdx)];
			const spanInfo = spanInfoByIdx.get(byteIdx);
			const cellTone = explicitState
				? normalizeHexTone(explicitState)
				: spanInfo
					? spanInfo.tone
					: "";

			const btn = document.createElement("button");
			btn.type = "button";
			btn.className = `hex-byte-cell${cellTone ? ` state-${cellTone}` : ""}`;
			if (spanInfo) {
				btn.classList.add("in-span");
				if (spanInfo.isStart) btn.classList.add("span-start");
				if (spanInfo.isEnd) btn.classList.add("span-end");
			}
			if (selectedIdx === byteIdx) {
				btn.classList.add("selected");
				btn.setAttribute("aria-pressed", "true");
			} else {
				btn.setAttribute("aria-pressed", "false");
			}
			btn.textContent = parsed.display;
			const byteAddr = formatHexAddress(baseAddress + byteIdx);
			const spanSuffix = spanInfo?.label ? ` (${spanInfo.label})` : "";
			btn.title = `${byteAddr}: 0x${parsed.display}${spanSuffix} — click for binary breakdown`;
			btn.addEventListener("click", () => {
				if (selectedIdx !== null && cellButtons.has(selectedIdx)) {
					const prevBtn = cellButtons.get(selectedIdx);
					prevBtn.classList.remove("selected");
					prevBtn.setAttribute("aria-pressed", "false");
				}
				selectedIdx = byteIdx;
				state.hexSelectedIndex[widgetKey] = byteIdx;
				btn.classList.add("selected");
				btn.setAttribute("aria-pressed", "true");
				renderInspector();
			});

			cellButtons.set(byteIdx, btn);
			slot.appendChild(btn);
			rowEl.appendChild(slot);
		}

		grid.appendChild(rowEl);
	}

	scrollWrap.appendChild(grid);
	container.appendChild(scrollWrap);

	const labeledSpans = spans.filter(
		(sp) =>
			sp &&
			Number.isFinite(Number(sp.start)) &&
			Number.isFinite(Number(sp.length)) &&
			Number(sp.length) > 0 &&
			sp.label,
	);
	if (labeledSpans.length) {
		const legend = document.createElement("div");
		legend.className = "hex-span-legend";
		for (const sp of labeledSpans) {
			const start = Number(sp.start);
			const end = start + Number(sp.length) - 1;
			const tone = normalizeHexTone(sp.tone);
			const chip = document.createElement("span");
			chip.className = `hex-span-chip state-${tone}`;
			const rangeText =
				start === end
					? formatHexAddress(baseAddress + start)
					: `${formatHexAddress(baseAddress + start)}..${formatHexAddress(baseAddress + end)}`;
			chip.textContent = `${rangeText}: ${sp.label}`;
			legend.appendChild(chip);
		}
		container.appendChild(legend);
	}

	renderInspector();
	container.appendChild(inspectorMount);
	return container;
}

export function createStepperWidget(widgetKey, spec) {
	const card = document.createElement("div");
	card.className = "widget-card stepper-widget";
	card.tabIndex = 0;
	card.setAttribute("role", "region");
	card.setAttribute("aria-label", spec.title || "Interactive Stepper");

	const steps = Array.isArray(spec.steps) ? spec.steps : [];
	if (!steps.length) {
		card.textContent = spec.title || "Empty stepper widget";
		return card;
	}

	const renderIntoCard = (options = {}) => {
		card.innerHTML = "";
		const idx = Math.max(
			0,
			Math.min(steps.length - 1, Number(state.stepperIndex[widgetKey]) || 0),
		);
		state.stepperIndex[widgetKey] = idx;
		const step = steps[idx];
		const stepKind = normalizeStepKind(step.kind);

		const header = document.createElement("div");
		header.className = "stepper-header";

		const titleEl = document.createElement("div");
		titleEl.className = "stepper-title";
		titleEl.textContent = spec.title || "Interactive Stepper";

		const counterEl = document.createElement("div");
		counterEl.className = "stepper-counter";
		counterEl.textContent = `Step ${idx + 1} of ${steps.length}`;

		header.append(titleEl, counterEl);
		card.appendChild(header);

		const kindLabel = STEP_KIND_LABELS[stepKind] || "";
		const narrative = document.createElement("div");
		narrative.className = "stepper-narrative";

		if (step.label || kindLabel) {
			const headlineRow = document.createElement("div");
			headlineRow.className = "stepper-headline-row";

			if (step.label) {
				const headlineEl = document.createElement("div");
				headlineEl.className = "stepper-headline";
				headlineEl.textContent = step.label;
				headlineRow.appendChild(headlineEl);
			}

			if (kindLabel) {
				const tagEl = document.createElement("span");
				tagEl.className = `stepper-kind-tag kind-${stepKind}`;

				const dotEl = document.createElement("span");
				dotEl.className = "stepper-kind-dot";
				dotEl.setAttribute("aria-hidden", "true");

				tagEl.append(dotEl, document.createTextNode(kindLabel));
				headlineRow.appendChild(tagEl);
			}

			narrative.appendChild(headlineRow);
		}

		if (step.note) {
			const noteEl = document.createElement("div");
			noteEl.className = "stepper-note";
			noteEl.innerHTML = renderInlineMarkdown(step.note);
			narrative.appendChild(noteEl);
		}

		if (narrative.childNodes.length > 0) {
			card.appendChild(narrative);
		}

		const exprText = typeof step.expr === "string" ? step.expr.trim() : "";
		if (exprText) {
			const exprEl = document.createElement("div");
			exprEl.className = "stepper-expr";
			exprEl.textContent = exprText;
			card.appendChild(exprEl);
		}

		const mode = spec.mode || "cells";

		if (mode === "hex-grid") {
			card.appendChild(createHexGridView(widgetKey, spec, step));
		} else if (mode === "trace") {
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

		const footer = document.createElement("div");
		footer.className = "stepper-footer";

		const prevBtn = document.createElement("button");
		prevBtn.type = "button";
		prevBtn.className = "stepper-nav-btn stepper-nav-prev";
		if (idx > 0) {
			const prevLabel = steps[idx - 1]?.label || `Step ${idx}`;
			prevBtn.textContent = `← ${prevLabel}`;
			prevBtn.title = `← ${prevLabel}`;
			prevBtn.addEventListener("click", () => {
				state.stepperIndex[widgetKey] = idx - 1;
				renderIntoCard({ focusTarget: "prev" });
			});
		} else {
			prevBtn.disabled = true;
			prevBtn.textContent = "← Prev";
		}

		const rail = document.createElement("div");
		rail.className = "stepper-rail";
		rail.setAttribute("role", "tablist");
		rail.setAttribute("aria-label", "Step progress");

		let activeRailSeg = null;
		for (let stepIdx = 0; stepIdx < steps.length; stepIdx += 1) {
			const segStep = steps[stepIdx];
			const segKind = normalizeStepKind(segStep?.kind);
			const isActive = stepIdx === idx;
			const segBtn = document.createElement("button");
			segBtn.type = "button";
			segBtn.className = `stepper-rail-seg${isActive ? " active" : ""}${segKind !== "normal" ? ` kind-${segKind}` : ""}`;
			segBtn.setAttribute("role", "tab");
			segBtn.setAttribute("aria-selected", isActive ? "true" : "false");
			if (isActive) {
				segBtn.setAttribute("aria-current", "step");
				activeRailSeg = segBtn;
			}
			const segTitle = segStep?.label
				? `Step ${stepIdx + 1}: ${segStep.label}`
				: `Step ${stepIdx + 1}`;
			segBtn.title = segTitle;
			segBtn.setAttribute("aria-label", segTitle);

			const bar = document.createElement("span");
			bar.className = "stepper-rail-bar";
			bar.setAttribute("aria-hidden", "true");
			segBtn.appendChild(bar);

			segBtn.addEventListener("click", () => {
				state.stepperIndex[widgetKey] = stepIdx;
				renderIntoCard({ focusTarget: "rail" });
			});
			rail.appendChild(segBtn);
		}

		const nextBtn = document.createElement("button");
		nextBtn.type = "button";
		nextBtn.className = "stepper-nav-btn stepper-nav-next";
		if (idx < steps.length - 1) {
			const nextLabel = steps[idx + 1]?.label || `Step ${idx + 2}`;
			nextBtn.textContent = `Next: ${nextLabel} →`;
			nextBtn.title = `Next: ${nextLabel} →`;
			nextBtn.addEventListener("click", () => {
				state.stepperIndex[widgetKey] = idx + 1;
				renderIntoCard({ focusTarget: "next" });
			});
		} else {
			nextBtn.disabled = true;
			nextBtn.textContent = "Done";
		}

		footer.append(prevBtn, rail, nextBtn);
		card.appendChild(footer);

		// Restore focus after innerHTML rebuild so keyboard navigation never drops to document.body.
		if (options.focusTarget === "rail" && activeRailSeg) {
			activeRailSeg.focus({ preventScroll: true });
		} else if (options.focusTarget === "prev") {
			(prevBtn.disabled ? card : prevBtn).focus({ preventScroll: true });
		} else if (options.focusTarget === "next") {
			(nextBtn.disabled ? card : nextBtn).focus({ preventScroll: true });
		} else if (options.focusTarget === "card") {
			card.focus({ preventScroll: true });
		}
	};

	card.addEventListener("keydown", (ev) => {
		if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
		if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
		const curIdx = Math.max(
			0,
			Math.min(steps.length - 1, Number(state.stepperIndex[widgetKey]) || 0),
		);
		const delta = ev.key === "ArrowLeft" ? -1 : 1;
		const nextIdx = Math.max(0, Math.min(steps.length - 1, curIdx + delta));
		ev.preventDefault();
		if (nextIdx !== curIdx) {
			state.stepperIndex[widgetKey] = nextIdx;
			renderIntoCard({ focusTarget: "card" });
		}
	});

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
