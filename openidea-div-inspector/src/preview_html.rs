pub fn build_shell_html() -> String {
    r#"<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<style>
  :root {
    color-scheme: dark;
    --bg: #0f172a;
    --surface: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-bg: rgba(56, 189, 248, 0.16);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    width: 100vw;
    height: 100vh;
    overflow: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-size: 12px;
  }
  .shell {
    display: flex;
    flex-direction: column;
    width: 100vw;
    height: 100vh;
    overflow: hidden;
  }
  .header {
    height: 36px;
    flex: 0 0 36px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 0 10px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }
  .breadcrumbs {
    display: flex;
    align-items: center;
    gap: 4px;
    overflow-x: auto;
    white-space: nowrap;
    scrollbar-width: none;
    flex: 1 1 auto;
    min-width: 0;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11px;
  }
  .breadcrumbs::-webkit-scrollbar { display: none; }
  .crumb {
    padding: 2px 6px;
    border-radius: 4px;
    color: var(--muted);
  }
  .crumb.active {
    color: var(--accent);
    background: var(--accent-bg);
    font-weight: 600;
  }
  .crumb-sep {
    color: var(--border);
    user-select: none;
  }
  .controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex: 0 0 auto;
  }
  .size-pill {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11px;
    color: var(--muted);
    background: rgba(15, 23, 42, 0.7);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 2px 8px;
    white-space: nowrap;
  }
  .size-pill:empty { display: none; }
  .segmented {
    display: inline-flex;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 2px;
  }
  .segmented button {
    appearance: none;
    border: none;
    background: transparent;
    color: var(--muted);
    font-size: 11px;
    padding: 3px 8px;
    border-radius: 4px;
    cursor: pointer;
  }
  .segmented button.active {
    background: var(--accent-bg);
    color: var(--accent);
    font-weight: 600;
  }
  .stage {
    position: relative;
    flex: 1 1 auto;
    min-height: 0;
    background: #ffffff;
  }
  .stage.isolate {
    background-color: #0b1220;
    background-image:
      linear-gradient(45deg, rgba(148, 163, 184, 0.08) 25%, transparent 25%),
      linear-gradient(-45deg, rgba(148, 163, 184, 0.08) 25%, transparent 25%),
      linear-gradient(45deg, transparent 75%, rgba(148, 163, 184, 0.08) 75%),
      linear-gradient(-45deg, transparent 75%, rgba(148, 163, 184, 0.08) 75%);
    background-size: 16px 16px;
    background-position: 0 0, 0 8px, 8px -8px, -8px 0;
  }
  #stage-frame {
    width: 100%;
    height: 100%;
    border: none;
    display: block;
    background: transparent;
  }
  .empty-state {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
    background: var(--bg);
  }
  .empty-card {
    max-width: 320px;
    padding: 16px 20px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--muted);
    text-align: center;
    line-height: 1.5;
  }
  .hidden { display: none !important; }
</style>
</head>
<body>
<div class="shell">
  <header class="header">
    <div id="breadcrumbs" class="breadcrumbs"></div>
    <div class="controls">
      <span id="size-pill" class="size-pill"></span>
      <div class="segmented" role="group" aria-label="Preview mode">
        <button id="btn-highlight" type="button" class="active">Highlight</button>
        <button id="btn-isolate" type="button">Isolate</button>
      </div>
    </div>
  </header>
  <main id="stage" class="stage">
    <iframe id="stage-frame" sandbox="allow-same-origin"></iframe>
    <div id="empty-state" class="empty-state">
      <div id="empty-card" class="empty-card">Open an HTML, JSX, or JS file and move the caret onto an element.</div>
    </div>
  </main>
</div>
<script>
(function () {
  const breadcrumbsEl = document.getElementById("breadcrumbs");
  const sizePillEl = document.getElementById("size-pill");
  const btnHighlight = document.getElementById("btn-highlight");
  const btnIsolate = document.getElementById("btn-isolate");
  const stageEl = document.getElementById("stage");
  const frameEl = document.getElementById("stage-frame");
  const emptyStateEl = document.getElementById("empty-state");
  const emptyCardEl = document.getElementById("empty-card");

  let currentSnapshot = null;

  function postToHost(payload) {
    if (window.openidea && typeof window.openidea.postMessage === "function") {
      window.openidea.postMessage(JSON.stringify(payload));
    }
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderBreadcrumbs(items) {
    breadcrumbsEl.innerHTML = "";
    if (!Array.isArray(items) || items.length === 0) {
      return;
    }
    items.forEach(function (label, idx) {
      if (idx > 0) {
        const sep = document.createElement("span");
        sep.className = "crumb-sep";
        sep.textContent = "›";
        breadcrumbsEl.appendChild(sep);
      }
      const chip = document.createElement("span");
      chip.className = idx === items.length - 1 ? "crumb active" : "crumb";
      chip.textContent = label;
      breadcrumbsEl.appendChild(chip);
    });
    breadcrumbsEl.scrollLeft = breadcrumbsEl.scrollWidth;
  }

  function setModeButtons(isolateMode) {
    btnHighlight.classList.toggle("active", !isolateMode);
    btnIsolate.classList.toggle("active", !!isolateMode);
    stageEl.classList.toggle("isolate", !!isolateMode);
  }

  function buildFrameSrcdoc(snapshot) {
    const activeLabel =
      Array.isArray(snapshot.breadcrumb) && snapshot.breadcrumb.length > 0
        ? snapshot.breadcrumb[snapshot.breadcrumb.length - 1]
        : "";
    const inspectorCss = [
      "html, body { box-sizing: border-box; }",
      snapshot.isolateMode ? "html, body { background: transparent !important; }" : "",
      "[data-oi-active='true'] {",
      "  outline: 2px solid #38bdf8 !important;",
      "  outline-offset: 1px !important;",
      "  background-color: rgba(56, 189, 248, 0.14) !important;",
      "  position: relative;",
      "}",
      "[data-oi-active='true']::after {",
      "  content: '" + escapeHtml(activeLabel).replace(/'/g, "\\'") + "';",
      "  position: absolute;",
      "  top: -20px;",
      "  left: 0;",
      "  padding: 1px 6px;",
      "  border-radius: 3px;",
      "  background: #0284c7;",
      "  color: #f8fafc;",
      "  font: 600 10px/16px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;",
      "  white-space: nowrap;",
      "  pointer-events: none;",
      "  z-index: 2147483647;",
      "}",
      ".oi-dim-rect {",
      "  position: fixed;",
      "  background: rgba(15, 23, 42, 0.55);",
      "  pointer-events: none;",
      "  z-index: 2147483646;",
      "}",
      snapshot.isolateMode
        ? "[data-oi-isolated-dim='true'] { opacity: 0.06 !important; }"
        : ""
    ].join("\n");

    return (
      "<!DOCTYPE html><html><head><meta charset='utf-8'>" +
      "<style>" + (snapshot.inlineCss || "") + "</style>" +
      "<style id='oi-inspector-style'>" + inspectorCss + "</style>" +
      "</head><body>" +
      (snapshot.annotatedHtml || "") +
      "</body></html>"
    );
  }

  function updateBackdropRects(doc, activeEl) {
    const existing = doc.querySelectorAll(".oi-dim-rect");
    existing.forEach(function (el) { el.remove(); });
    if (!activeEl) {
      sizePillEl.textContent = "";
      return;
    }

    const rect = activeEl.getBoundingClientRect();
    const w = Math.round(rect.width);
    const h = Math.round(rect.height);
    sizePillEl.textContent = w + " × " + h + " px";

    if (currentSnapshot && currentSnapshot.isolateMode) {
      return;
    }

    const vw = doc.documentElement.clientWidth || window.innerWidth;
    const vh = doc.documentElement.clientHeight || window.innerHeight;
    const top = Math.max(0, rect.top);
    const left = Math.max(0, rect.left);
    const right = Math.min(vw, rect.right);
    const bottom = Math.min(vh, rect.bottom);

    const boxes = [
      { top: 0, left: 0, width: vw, height: top },
      { top: bottom, left: 0, width: vw, height: Math.max(0, vh - bottom) },
      { top: top, left: 0, width: left, height: Math.max(0, bottom - top) },
      { top: top, left: right, width: Math.max(0, vw - right), height: Math.max(0, bottom - top) }
    ];

    boxes.forEach(function (box) {
      if (box.width <= 0 || box.height <= 0) return;
      const div = doc.createElement("div");
      div.className = "oi-dim-rect";
      div.style.top = box.top + "px";
      div.style.left = box.left + "px";
      div.style.width = box.width + "px";
      div.style.height = box.height + "px";
      doc.body.appendChild(div);
    });
  }

  function applyIsolateDimming(doc, activeEl) {
    const keep = new Set();
    let cur = activeEl;
    while (cur && cur.nodeType === 1) {
      keep.add(cur);
      cur = cur.parentElement;
    }
    const all = doc.querySelectorAll("[data-oi-id]");
    all.forEach(function (el) {
      if (!keep.has(el) && !activeEl.contains(el)) {
        el.setAttribute("data-oi-isolated-dim", "true");
      }
    });
  }

  frameEl.addEventListener("load", function () {
    const snapshot = currentSnapshot;
    const doc = frameEl.contentDocument;
    if (!snapshot || !doc) return;

    let activeEl = null;
    if (snapshot.activeId !== null && snapshot.activeId !== undefined) {
      activeEl = doc.querySelector('[data-oi-id="' + snapshot.activeId + '"]');
    }

    if (activeEl) {
      activeEl.setAttribute("data-oi-active", "true");
      if (snapshot.isolateMode) {
        applyIsolateDimming(doc, activeEl);
      }
      if (typeof activeEl.scrollIntoView === "function") {
        activeEl.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
      updateBackdropRects(doc, activeEl);

      const syncOverlay = function () { updateBackdropRects(doc, activeEl); };
      if (frameEl.contentWindow) {
        frameEl.contentWindow.addEventListener("resize", syncOverlay, { passive: true });
        frameEl.contentWindow.addEventListener("scroll", syncOverlay, { passive: true });
      }
    } else {
      sizePillEl.textContent = "";
    }

    doc.addEventListener("click", function (ev) {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-oi-id]") : null;
      if (!target) return;
      ev.preventDefault();
      const line = parseInt(target.getAttribute("data-oi-line") || "0", 10);
      const col = parseInt(target.getAttribute("data-oi-col") || "0", 10);
      postToHost({ type: "select-element", line: line, col: col });
    });
  });

  function handleSnapshot(raw) {
    let snapshot;
    try {
      snapshot = typeof raw === "string" ? JSON.parse(raw) : raw;
    } catch (_err) {
      return;
    }
    if (!snapshot || typeof snapshot !== "object") return;
    currentSnapshot = snapshot;

    setModeButtons(!!snapshot.isolateMode);

    if (!snapshot.supported) {
      emptyStateEl.classList.remove("hidden");
      frameEl.classList.add("hidden");
      emptyCardEl.textContent = "Open an HTML, JSX, or JS file and move the caret onto an element.";
      renderBreadcrumbs([]);
      sizePillEl.textContent = "";
      return;
    }

    // <~>
    // Shows an explicit empty message when a supported JS/TS file (such as state.js or
    // data.js) builds no DOM elements, instead of displaying a blank preview stage.
    // <~>
    // if snapshot.annotatedHtml is empty or whitespace-only
      // show emptyStateEl and hide frameEl
      // set emptyCardEl.textContent to "No previewable DOM elements found in " + (snapshot.fileName || "this file") + "."
      // clear breadcrumbs and sizePillEl and return early

    emptyStateEl.classList.add("hidden");
    frameEl.classList.remove("hidden");
    renderBreadcrumbs(snapshot.breadcrumb || []);
    frameEl.srcdoc = buildFrameSrcdoc(snapshot);
  }

  btnHighlight.addEventListener("click", function () {
    postToHost({ type: "set-isolate", enabled: false });
  });

  btnIsolate.addEventListener("click", function () {
    postToHost({ type: "set-isolate", enabled: true });
  });

  if (window.openidea && typeof window.openidea.onMessage === "function") {
    window.openidea.onMessage(handleSnapshot);
  }

  document.addEventListener("DOMContentLoaded", function () {
    postToHost({ type: "ready" });
  });
})();
</script>
</body>
</html>"#
        .to_string()
}
