import { $, SVG_NS, savePrefs, state, truncateText } from "./state.js";

let lastNavigateHandler = null;

export function buildRawTreeGraphInJs(rootId) {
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

export function getActiveTreeGraph() {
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

export function computeHighlightPath(graph, focusId) {
	const nodes = new Set();
	const edges = new Set();
	if (!graph || !focusId || !graph.nodes[focusId]) {
		return { nodes, edges };
	}

	nodes.add(focusId);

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

export function renderOutlineTree(graph, onNavigate) {
	const wrap = $("tree-outline-wrap");
	if (!wrap) return;
	wrap.innerHTML = "";
	if (!graph) return;

	const nav = onNavigate || lastNavigateHandler;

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
		btn.addEventListener("click", () => nav?.(nodeId));
		btn.addEventListener("dblclick", () => nav?.(nodeId, { lockRoot: true }));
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

export function collectTreeNodesRootToLeaf(graph) {
	if (!graph) return [];
	const ordered = [];
	const seen = new Set();
	for (const layer of graph.layers || []) {
		for (const nodeId of layer) {
			if (!seen.has(nodeId) && graph.nodes?.[nodeId]) {
				seen.add(nodeId);
				ordered.push(nodeId);
			}
		}
	}
	for (const nodeId of Object.keys(graph.nodes || {}).sort()) {
		if (!seen.has(nodeId)) {
			seen.add(nodeId);
			ordered.push(nodeId);
		}
	}
	return ordered;
}

function getNodeFilename(nodeId) {
	const card = state.cards[nodeId];
	if (card?.file_path) {
		const parts = String(card.file_path).split(/[/\\]/);
		const base = parts[parts.length - 1];
		if (base) return base;
	}
	return `${nodeId}.json`;
}

function getNodeFullPath(nodeId) {
	const card = state.cards[nodeId];
	if (card?.file_path) {
		return String(card.file_path);
	}
	const mapPath = state.currentMap?.path;
	if (mapPath && !card?.is_external) {
		const sep = mapPath.includes("\\") ? "\\" : "/";
		const trimmed = mapPath.replace(/[/\\]+$/, "");
		return `${trimmed}${sep}concepts${sep}${nodeId}.json`;
	}
	return `${nodeId}.json`;
}

export function formatTreeLessonPrompt(graph) {
	const orderedIds = collectTreeNodesRootToLeaf(graph);
	if (orderedIds.length === 0) return "";
	const rootFile = getNodeFilename(orderedIds[0]);
	const descendantFiles = orderedIds.slice(1).map(getNodeFilename);
	const lines = [
		`/concept-map write lesson files for the root ${rootFile} and for the following leaves, ignore any already completed files.`,
		"Each file should cover the topic sufficiently so that it fully teaches the concept where you can simply explain it and work/replicate it by hand",
	];
	if (descendantFiles.length > 0) {
		lines.push("");
		for (const name of descendantFiles) {
			lines.push(`- ${name}`);
		}
	}
	return lines.join("\n");
}

export function formatTreeFileList(graph, fullPaths = false) {
	const orderedIds = collectTreeNodesRootToLeaf(graph);
	const formatter = fullPaths ? getNodeFullPath : getNodeFilename;
	return orderedIds.map(formatter).join("\n");
}

function copyTextWithFeedback(text, btn, feedbackLabel) {
	if (!text) return;
	const fallbackCopy = () => {
		const ta = document.createElement("textarea");
		ta.value = text;
		ta.setAttribute("readonly", "");
		ta.style.position = "fixed";
		ta.style.opacity = "0";
		document.body.appendChild(ta);
		ta.select();
		try {
			document.execCommand("copy");
		} catch {
			// ignore clipboard errors
		}
		ta.remove();
	};

	if (navigator.clipboard?.writeText) {
		navigator.clipboard.writeText(text).catch(fallbackCopy);
	} else {
		fallbackCopy();
	}

	if (btn) {
		const original = btn.dataset.originalLabel || btn.textContent;
		btn.dataset.originalLabel = original;
		btn.textContent = feedbackLabel;
		window.clearTimeout(btn._copyResetTimer);
		btn._copyResetTimer = window.setTimeout(() => {
			btn.textContent = original;
		}, 1400);
	}
}

export function renderPrerequisiteTree(
	shouldCenter = false,
	onNavigate = null,
) {
	if (onNavigate) {
		lastNavigateHandler = onNavigate;
	}
	const nav = onNavigate || lastNavigateHandler;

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
				? "Basics at top"
				: "Root at top";
		dirBtn.disabled = state.prefs.treeStyle !== "layered_tree";
	}
	if (hasseCheck) {
		hasseCheck.checked = Boolean(state.prefs.useHasse);
	}

	const lockSelectedBtn = $("tree-lock-selected-btn");
	if (lockSelectedBtn) {
		const activeCard = state.activeCardId
			? state.cards[state.activeCardId]
			: null;
		const canLock =
			Boolean(activeCard) && state.activeCardId !== state.lockedRootId;
		lockSelectedBtn.disabled = !canLock;
		lockSelectedBtn.textContent = "Lock as Root";
		lockSelectedBtn.title = canLock
			? `Lock ${activeCard.title} as tree root`
			: activeCard
				? "Selected concept is already the tree root"
				: "Select a concept first";
	}

	const graph = getActiveTreeGraph();
	const hasGraph = Boolean(graph);
	for (const id of [
		"tree-copy-prompt-btn",
		"tree-copy-files-btn",
		"tree-copy-paths-btn",
	]) {
		const btn = $(id);
		if (btn) btn.disabled = !hasGraph;
	}
	if (!graph) {
		if (rootLabel) rootLabel.textContent = "Locked: none";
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
		statsEl.textContent = `${nodeCount} nodes, ${layerCount} layers`;
	}

	if (state.prefs.treeStyle === "outline_tree") {
		if (canvasWrap) canvasWrap.hidden = true;
		if (outlineWrap) outlineWrap.hidden = false;
		renderOutlineTree(graph, nav);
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
		const tipDesc = card?.description ? `\n${card.description}` : "";
		titleTip.textContent = `${card ? card.title : conceptId} (Tier ${
			card ? card.tier : 0
		})${tipDesc}\nClick to read, double-click to lock root.`;

		group.append(titleTip, rect, label);

		group.addEventListener("mouseenter", () => {
			if (state.hoveredTreeNodeId !== conceptId) {
				state.hoveredTreeNodeId = conceptId;
				renderPrerequisiteTree(false, nav);
			}
		});
		group.addEventListener("mouseleave", () => {
			if (state.hoveredTreeNodeId === conceptId) {
				state.hoveredTreeNodeId = null;
				renderPrerequisiteTree(false, nav);
			}
		});
		group.addEventListener("click", (ev) => {
			ev.stopPropagation();
			nav?.(conceptId);
		});
		group.addEventListener("dblclick", (ev) => {
			ev.stopPropagation();
			nav?.(conceptId, { lockRoot: true });
		});

		viewport.appendChild(group);
	}
}

export function wireTreeCanvasPanZoom(onNavigate = null) {
	if (onNavigate) {
		lastNavigateHandler = onNavigate;
	}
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

	$("tree-lock-selected-btn")?.addEventListener("click", () => {
		if (state.activeCardId && state.activeCardId !== state.lockedRootId) {
			lastNavigateHandler?.(state.activeCardId, {
				recordHistory: false,
				lockRoot: true,
			});
		}
	});

	$("tree-copy-prompt-btn")?.addEventListener("click", (ev) => {
		const graph = getActiveTreeGraph();
		if (!graph) return;
		copyTextWithFeedback(
			formatTreeLessonPrompt(graph),
			ev.currentTarget,
			"Copied prompt",
		);
	});

	$("tree-copy-files-btn")?.addEventListener("click", (ev) => {
		const graph = getActiveTreeGraph();
		if (!graph) return;
		copyTextWithFeedback(
			formatTreeFileList(graph, false),
			ev.currentTarget,
			"Copied files",
		);
	});

	$("tree-copy-paths-btn")?.addEventListener("click", (ev) => {
		const graph = getActiveTreeGraph();
		if (!graph) return;
		copyTextWithFeedback(
			formatTreeFileList(graph, true),
			ev.currentTarget,
			"Copied paths",
		);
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
