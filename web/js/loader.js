import { closeTopBarMenus } from "./layout.js";
import { $ } from "./state.js";

export async function fetchInitialBundle() {
	try {
		const res = await fetch("/api/data", { cache: "no-store" });
		if (res.ok) {
			return await res.json();
		}
	} catch {
		// Fall through to static offline data when opened without the Go server.
	}
	if (window.CONCEPT_MAP_DATA && Array.isArray(window.CONCEPT_MAP_DATA.maps)) {
		return window.CONCEPT_MAP_DATA;
	}
	return { version: 1, maps: [] };
}

export async function uploadZipFile(file) {
	if (!file || !file.name.toLowerCase().endsWith(".zip")) {
		throw new Error("Please select a .zip concept map archive.");
	}
	const formData = new FormData();
	formData.append("file", file);
	const res = await fetch("/api/upload", {
		method: "POST",
		body: formData,
	});
	if (!res.ok) {
		let msg = res.statusText || "Upload failed";
		try {
			const errBody = await res.json();
			if (errBody?.error) msg = errBody.error;
		} catch {
			// Use statusText fallback.
		}
		throw new Error(msg);
	}
	return await res.json();
}

export async function uploadFolderFiles(fileList, explicitMapName = "") {
	const entries = Array.from(fileList || [])
		.map((item) => {
			if (item && item.file instanceof File) {
				return {
					file: item.file,
					rel: (item.relPath || item.file.name).replace(/\\/g, "/"),
				};
			}
			return {
				file: item,
				rel: (item?.webkitRelativePath || item?.name || "").replace(/\\/g, "/"),
			};
		})
		.filter(({ file }) => file && file.name.toLowerCase().endsWith(".json"));

	const conceptFiles = entries.filter(
		({ rel }) => rel.includes("/concepts/") || rel.startsWith("concepts/"),
	);
	const selected = conceptFiles.length > 0 ? conceptFiles : entries;
	if (!selected.length) {
		throw new Error("No concept JSON files found in selected folder");
	}

	const firstSeg = selected[0].rel.split("/")[0];
	const mapName =
		explicitMapName.trim() ||
		(firstSeg && firstSeg !== "concepts" ? firstSeg : "Uploaded Map");

	const formData = new FormData();
	formData.append("mapName", mapName);
	for (const { file, rel } of selected) {
		formData.append("files", file, rel);
	}

	const res = await fetch("/api/upload", {
		method: "POST",
		body: formData,
	});
	if (!res.ok) {
		let msg = res.statusText || "Folder upload failed";
		try {
			const errBody = await res.json();
			if (errBody?.error) msg = errBody.error;
		} catch {
			// Use statusText fallback.
		}
		throw new Error(msg);
	}
	return await res.json();
}

export async function openLocalMap(kind) {
	let res;
	try {
		res = await fetch("/api/open-local", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ kind }),
		});
	} catch {
		return { status: "fallback" };
	}

	if (res.status === 501) {
		return { status: "fallback" };
	}

	if (!res.ok) {
		let msg = res.statusText || "Failed to open local map";
		try {
			const errBody = await res.json();
			if (errBody?.error) msg = errBody.error;
		} catch {
			// Use statusText fallback.
		}
		throw new Error(msg);
	}

	const payload = await res.json();
	if (payload?.canceled) {
		return { status: "canceled" };
	}
	return {
		status: "loaded",
		bundle: payload.bundle,
		selectedMapName: payload.selectedMapName,
	};
}

export async function reloadDiskMaps() {
	try {
		const res = await fetch("/api/reload", { method: "POST" });
		if (res.ok) {
			return await res.json();
		}
		throw new Error(`Reload failed (${res.status})`);
	} catch (err) {
		if (window.CONCEPT_MAP_DATA && Array.isArray(window.CONCEPT_MAP_DATA.maps)) {
			return window.CONCEPT_MAP_DATA;
		}
		throw err;
	}
}

export function wireMapLoaderControls({ onBundleLoaded, onStatusMessage }) {
	const openBtn = $("open-map-btn");
	const openMenu = $("open-map-dropdown");
	const zipInput = $("zip-file-input");
	const folderInput = $("folder-file-input");
	const dropOverlay = $("drop-overlay");

	const closeOpenMenu = () => {
		if (!openMenu) return;
		openMenu.hidden = true;
		openBtn?.setAttribute("aria-expanded", "false");
	};

	if (openBtn && openMenu) {
		openBtn.addEventListener("click", (ev) => {
			ev.stopPropagation();
			closeTopBarMenus("open-map-dropdown");
			const nextHidden = !openMenu.hidden;
			openMenu.hidden = nextHidden;
			openBtn.setAttribute("aria-expanded", String(!nextHidden));
		});
		document.addEventListener("click", (ev) => {
			if (
				!openMenu.hidden &&
				!openMenu.contains(ev.target) &&
				ev.target !== openBtn
			) {
				closeOpenMenu();
			}
		});
		document.addEventListener("keydown", (ev) => {
			if (ev.key === "Escape") closeOpenMenu();
		});
	}

	const handleOpenLocal = async (kind, fallbackInput) => {
		onStatusMessage?.(
			kind === "folder"
				? "Waiting for local folder..."
				: "Waiting for local .zip...",
		);
		try {
			const result = await openLocalMap(kind);
			if (result.status === "loaded") {
				onBundleLoaded?.(result.bundle, result.selectedMapName);
			} else if (result.status === "canceled") {
				onStatusMessage?.(null);
			} else if (result.status === "fallback") {
				onStatusMessage?.(null);
				fallbackInput?.click();
			}
		} catch (err) {
			onStatusMessage?.(`Error: ${err.message}`);
		}
	};

	$("open-zip-btn")?.addEventListener("click", () => {
		closeOpenMenu();
		handleOpenLocal("zip", zipInput);
	});

	$("open-folder-btn")?.addEventListener("click", () => {
		closeOpenMenu();
		handleOpenLocal("folder", folderInput);
	});

	$("reload-maps-btn")?.addEventListener("click", async () => {
		closeOpenMenu();
		onStatusMessage?.("Reloading local maps...");
		try {
			const bundle = await reloadDiskMaps();
			onBundleLoaded?.(bundle, null);
		} catch (err) {
			onStatusMessage?.(`Error: ${err.message}`);
		}
	});

	const handleZipUpload = async (file) => {
		onStatusMessage?.(`Loading ${file.name}...`);
		try {
			const result = await uploadZipFile(file);
			onBundleLoaded?.(result.bundle, result.selectedMapName);
		} catch (err) {
			onStatusMessage?.(`Error: ${err.message}`);
		}
	};

	zipInput?.addEventListener("change", async (ev) => {
		const file = ev.target.files?.[0];
		ev.target.value = "";
		if (!file) return;
		await handleZipUpload(file);
	});

	folderInput?.addEventListener("change", async (ev) => {
		const files = ev.target.files ? Array.from(ev.target.files) : [];
		ev.target.value = "";
		if (!files.length) return;
		onStatusMessage?.("Loading folder...");
		try {
			const result = await uploadFolderFiles(files);
			onBundleLoaded?.(result.bundle, result.selectedMapName);
		} catch (err) {
			onStatusMessage?.(`Error: ${err.message}`);
		}
	});

	let dragDepth = 0;
	const hasFiles = (ev) =>
		Array.from(ev.dataTransfer?.types || []).includes("Files");

	window.addEventListener("dragenter", (ev) => {
		if (!hasFiles(ev)) return;
		ev.preventDefault();
		dragDepth += 1;
		if (dropOverlay) dropOverlay.hidden = false;
	});

	window.addEventListener("dragover", (ev) => {
		if (!hasFiles(ev)) return;
		ev.preventDefault();
	});

	window.addEventListener("dragleave", (ev) => {
		if (!hasFiles(ev)) return;
		dragDepth -= 1;
		if (dragDepth <= 0) {
			dragDepth = 0;
			if (dropOverlay) dropOverlay.hidden = true;
		}
	});

	const readDirectoryEntry = async (dirEntry, prefix = "") => {
		const collected = [];
		const reader = dirEntry.createReader();
		const readBatch = () =>
			new Promise((resolve, reject) => reader.readEntries(resolve, reject));
		while (true) {
			const batch = await readBatch();
			if (!batch.length) break;
			for (const entry of batch) {
				const relPath = prefix ? `${prefix}/${entry.name}` : entry.name;
				if (entry.isDirectory) {
					collected.push(...(await readDirectoryEntry(entry, relPath)));
				} else if (entry.isFile && entry.name.toLowerCase().endsWith(".json")) {
					const file = await new Promise((resolve, reject) =>
						entry.file(resolve, reject),
					);
					collected.push({ file, relPath });
				}
			}
		}
		return collected;
	};

	window.addEventListener("drop", async (ev) => {
		if (!hasFiles(ev)) return;
		ev.preventDefault();
		dragDepth = 0;
		if (dropOverlay) dropOverlay.hidden = true;

		const items = Array.from(ev.dataTransfer?.items || []);
		const dirEntry = items
			.map((item) => item.webkitGetAsEntry?.())
			.find((entry) => entry?.isDirectory);

		if (dirEntry) {
			onStatusMessage?.(`Loading folder ${dirEntry.name}...`);
			try {
				const folderFiles = await readDirectoryEntry(dirEntry, dirEntry.name);
				const result = await uploadFolderFiles(folderFiles, dirEntry.name);
				onBundleLoaded?.(result.bundle, result.selectedMapName);
			} catch (err) {
				onStatusMessage?.(`Error: ${err.message}`);
			}
			return;
		}

		const dropped = Array.from(ev.dataTransfer?.files || []);
		const zipFile = dropped.find((f) => f.name.toLowerCase().endsWith(".zip"));
		if (zipFile) {
			await handleZipUpload(zipFile);
		} else {
			onStatusMessage?.("Drop a concept map folder or .zip file");
		}
	});
}
