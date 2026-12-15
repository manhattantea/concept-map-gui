#!/usr/bin/env python3

import argparse
import http.server
import json
import os
import queue
import re
import socketserver
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

SNAPSHOT_ENDPOINT = "/__div_inspector__/snapshot"
CURSOR_ENDPOINT = "/__div_inspector__/cursor"
EVENTS_ENDPOINT = "/__div_inspector__/events"
HEALTH_ENDPOINT = "/__div_inspector__/health"
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
MAX_CURSOR_BYTES = 1 * 1024 * 1024
WATCH_EXTENSIONS = {
    ".html",
    ".htm",
    ".css",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".jsx",
    ".tsx",
    ".json",
}
IGNORE_DIRS = {
    ".git",
    ".openidea",
    "node_modules",
    "dist",
    "target",
    ".venv",
    "__pycache__",
}

INJECTED_CLIENT_SCRIPT = r"""
<script data-oi-bridge="true">
(function () {
  if (window.__oiDivInspectorBridgeInit) {
    return;
  }
  window.__oiDivInspectorBridgeInit = true;

  var captureTimer = null;

  function scheduleCapture(immediate) {
    if (captureTimer !== null) {
      clearTimeout(captureTimer);
      captureTimer = null;
    }
    if (immediate) {
      postSnapshot();
      return;
    }
    captureTimer = setTimeout(function () {
      captureTimer = null;
      postSnapshot();
    }, 250);
  }

  function collectCss() {
    var parts = [];
    var sheets = document.styleSheets || [];
    for (var i = 0; i < sheets.length; i += 1) {
      var sheet = sheets[i];
      try {
        var rules = sheet.cssRules;
        if (!rules) {
          continue;
        }
        var sheetText = [];
        for (var j = 0; j < rules.length; j += 1) {
          sheetText.push(rules[j].cssText);
        }
        if (sheetText.length > 0) {
          parts.push(sheetText.join("\n"));
        }
      } catch (_err) {
        // Skip cross-origin stylesheets blocked by SecurityError.
      }
    }
    return parts.join("\n");
  }

  function collectHtmlAttrs() {
    var out = [];
    var root = document.documentElement;
    if (!root || !root.attributes) {
      return out;
    }
    for (var i = 0; i < root.attributes.length; i += 1) {
      var attr = root.attributes[i];
      if (attr.name && attr.name.indexOf("data-oi-") === 0) {
        continue;
      }
      out.push([attr.name, attr.value]);
    }
    return out;
  }

  function cloneAndCleanBody() {
    if (!document.body) {
      return "";
    }
    var clone = document.body.cloneNode(true);
    var origFields = document.body.querySelectorAll("input, textarea, select");
    var cloneFields = clone.querySelectorAll("input, textarea, select");
    var count = Math.min(origFields.length, cloneFields.length);
    for (var i = 0; i < count; i += 1) {
      var orig = origFields[i];
      var copy = cloneFields[i];
      var tag = orig.tagName;
      if (tag === "INPUT") {
        var type = (orig.type || "").toLowerCase();
        if (type === "checkbox" || type === "radio") {
          if (orig.checked) {
            copy.setAttribute("checked", "");
          } else {
            copy.removeAttribute("checked");
          }
        } else {
          copy.setAttribute("value", orig.value);
        }
      } else if (tag === "TEXTAREA") {
        copy.textContent = orig.value;
      } else if (tag === "SELECT") {
        var origOpts = orig.options || [];
        var copyOpts = copy.options || [];
        var optCount = Math.min(origOpts.length, copyOpts.length);
        for (var j = 0; j < optCount; j += 1) {
          if (origOpts[j].selected) {
            copyOpts[j].setAttribute("selected", "");
          } else {
            copyOpts[j].removeAttribute("selected");
          }
        }
      }
    }

    var stripped = clone.querySelectorAll("script, [data-oi-bridge]");
    for (var k = 0; k < stripped.length; k += 1) {
      stripped[k].remove();
    }
    return clone.innerHTML;
  }

  function postSnapshot() {
    var payload = {
      version: 1,
      url: window.location.href,
      capturedAt: Date.now(),
      viewport: {
        width: window.innerWidth,
        height: window.innerHeight
      },
      htmlAttrs: collectHtmlAttrs(),
      bodyClass: document.body ? document.body.className : "",
      bodyHtml: cloneAndCleanBody(),
      css: collectCss()
    };

    try {
      fetch("/__div_inspector__/snapshot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        keepalive: false
      }).catch(function () {});
    } catch (_err) {}
  }

  function isBridgeNode(node) {
    if (!node) {
      return false;
    }
    var el = node.nodeType === 1 ? node : node.parentElement;
    return !!(el && typeof el.closest === "function" && el.closest("[data-oi-bridge]"));
  }

  function isBridgeMutation(record) {
    if (isBridgeNode(record.target)) {
      return true;
    }
    if (record.type === "childList") {
      var added = record.addedNodes || [];
      var removed = record.removedNodes || [];
      if (added.length > 0 || removed.length > 0) {
        var allBridge = true;
        for (var i = 0; i < added.length; i += 1) {
          if (!isBridgeNode(added[i])) {
            allBridge = false;
            break;
          }
        }
        if (allBridge) {
          for (var j = 0; j < removed.length; j += 1) {
            if (!isBridgeNode(removed[j])) {
              allBridge = false;
              break;
            }
          }
        }
        if (allBridge) {
          return true;
        }
      }
    }
    return false;
  }

  if (typeof MutationObserver === "function" && document.documentElement) {
    var observer = new MutationObserver(function (records) {
      var hasAppMutation = false;
      for (var i = 0; i < records.length; i += 1) {
        if (!isBridgeMutation(records[i])) {
          hasAppMutation = true;
          break;
        }
      }
      if (!hasAppMutation) {
        return;
      }
      scheduleCapture(false);
      scheduleHighlightSync();
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      characterData: true
    });
  }

  var currentCursorPayload = null;
  var highlightedEl = null;
  var matchCount = 0;
  var overlayEl = null;
  var labelEl = null;
  var liveCssEl = null;
  var syncRafId = 0;

  function ensureOverlayElements() {
    if (overlayEl && overlayEl.isConnected) {
      return;
    }
    overlayEl = document.createElement("div");
    overlayEl.setAttribute("data-oi-bridge", "overlay");
    overlayEl.style.position = "fixed";
    overlayEl.style.pointerEvents = "none";
    overlayEl.style.zIndex = "2147483647";
    overlayEl.style.display = "none";
    overlayEl.style.boxSizing = "border-box";
    overlayEl.style.border = "1.5px solid rgba(56, 189, 248, 0.85)";
    overlayEl.style.background = "rgba(56, 189, 248, 0.10)";
    overlayEl.style.borderRadius = "3px";
    overlayEl.style.transition =
      "left 90ms ease-out, top 90ms ease-out, width 90ms ease-out, height 90ms ease-out";

    labelEl = document.createElement("div");
    labelEl.setAttribute("data-oi-bridge", "label");
    labelEl.style.position = "absolute";
    labelEl.style.left = "0";
    labelEl.style.top = "-20px";
    labelEl.style.background = "rgba(15, 23, 42, 0.9)";
    labelEl.style.color = "#e0f2fe";
    labelEl.style.fontFamily = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
    labelEl.style.fontSize = "11px";
    labelEl.style.lineHeight = "1.2";
    labelEl.style.padding = "2px 6px";
    labelEl.style.borderRadius = "3px";
    labelEl.style.whiteSpace = "nowrap";
    labelEl.style.pointerEvents = "none";

    overlayEl.appendChild(labelEl);
    if (document.documentElement) {
      document.documentElement.appendChild(overlayEl);
    }
  }

  function ensureLiveCssElement() {
    if (liveCssEl && liveCssEl.isConnected) {
      return;
    }
    liveCssEl = document.createElement("style");
    liveCssEl.setAttribute("data-oi-bridge", "live-css");
    (document.head || document.documentElement).appendChild(liveCssEl);
  }

  function isVisibleLiveElement(el) {
    if (!el || el.nodeType !== 1 || isBridgeNode(el)) {
      return false;
    }
    var rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function findMatchingElement(selectors) {
    for (var i = 0; i < selectors.length; i += 1) {
      var selector = selectors[i];
      if (!selector) {
        continue;
      }
      var nodes;
      try {
        nodes = document.querySelectorAll(selector);
      } catch (_err) {
        continue;
      }
      var matches = [];
      for (var j = 0; j < nodes.length; j += 1) {
        if (!isBridgeNode(nodes[j])) {
          matches.push(nodes[j]);
        }
      }
      if (matches.length > 0) {
        var chosen = matches[0];
        for (var k = 0; k < matches.length; k += 1) {
          if (isVisibleLiveElement(matches[k])) {
            chosen = matches[k];
            break;
          }
        }
        return { element: chosen, count: matches.length };
      }
    }
    return { element: null, count: 0 };
  }

  function positionHighlight() {
    if (!overlayEl) {
      return;
    }
    if (!highlightedEl || !highlightedEl.isConnected) {
      overlayEl.style.display = "none";
      return;
    }
    var rect = highlightedEl.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      overlayEl.style.display = "none";
      return;
    }
    overlayEl.style.left = rect.left + "px";
    overlayEl.style.top = rect.top + "px";
    overlayEl.style.width = rect.width + "px";
    overlayEl.style.height = rect.height + "px";
    overlayEl.style.display = "block";

    if (labelEl) {
      labelEl.style.top = rect.top < 24 ? "2px" : "-20px";
      var summary =
        (currentCursorPayload && currentCursorPayload.activeTagSummary) ||
        highlightedEl.tagName.toLowerCase();
      labelEl.textContent = matchCount > 1 ? summary + " (1/" + matchCount + ")" : summary;
    }
  }

  function scheduleHighlightSync() {
    if (syncRafId !== 0) {
      return;
    }
    syncRafId = window.requestAnimationFrame(function () {
      syncRafId = 0;
      if (currentCursorPayload && (!highlightedEl || !highlightedEl.isConnected)) {
        var found = findMatchingElement(currentCursorPayload.focusSelectors || []);
        highlightedEl = found.element;
        matchCount = found.count;
      }
      positionHighlight();
    });
  }

  function applyCursorPayload(payload) {
    currentCursorPayload = payload;
    if (
      payload &&
      typeof payload.fileName === "string" &&
      payload.fileName.toLowerCase().slice(-4) === ".css"
    ) {
      ensureLiveCssElement();
      liveCssEl.textContent = payload.liveCssOverride || "";
    }
    ensureOverlayElements();
    var found = findMatchingElement((payload && payload.focusSelectors) || []);
    highlightedEl = found.element;
    matchCount = found.count;
    positionHighlight();
  }

  function hotReloadStylesheets() {
    var links = document.querySelectorAll('link[rel="stylesheet"]');
    var ts = String(Date.now());
    for (var i = 0; i < links.length; i += 1) {
      var link = links[i];
      var href = link.getAttribute("href");
      if (!href) {
        continue;
      }
      try {
        var url = new URL(href, window.location.href);
        url.searchParams.set("_oi_ts", ts);
        link.setAttribute("href", url.toString());
      } catch (_err) {
        var clean = href.replace(/([?&])_oi_ts=[^&]*/g, "").replace(/[?&]$/, "");
        var sep = clean.indexOf("?") === -1 ? "?" : "&";
        link.setAttribute("href", clean + sep + "_oi_ts=" + ts);
      }
    }
    if (liveCssEl) {
      liveCssEl.textContent = "";
    }
  }

  window.addEventListener("load", function () {
    scheduleCapture(true);
    scheduleHighlightSync();
  });
  window.addEventListener("resize", function () {
    scheduleCapture(false);
    scheduleHighlightSync();
  });
  // Capture-phase scroll tracks nested scroll containers and graph panes.
  window.addEventListener(
    "scroll",
    function () {
      scheduleHighlightSync();
    },
    true
  );

  if (document.readyState === "complete") {
    scheduleCapture(true);
  }

  if (typeof EventSource === "function") {
    try {
      var source = new EventSource("/__div_inspector__/events");
      source.addEventListener("reload", function () {
        window.location.reload();
      });
      source.addEventListener("css-reload", function () {
        hotReloadStylesheets();
      });
      source.addEventListener("cursor", function (event) {
        try {
          applyCursorPayload(JSON.parse(event.data));
        } catch (_err) {}
      });
    } catch (_err) {}
  }
})();
</script>
"""

_BODY_CLOSE_RE = re.compile(r"</body\s*>", re.IGNORECASE)


class BridgeState:
    def __init__(self, target_url: str, snapshot_path: Path, watch_dir: Path | None):
        self.target_url = target_url.rstrip("/")
        self.snapshot_path = snapshot_path
        self.watch_dir = watch_dir
        self.write_lock = threading.Lock()
        self.clients_lock = threading.Lock()
        self.sse_clients: list[queue.Queue[tuple[str, str]]] = []
        self.last_cursor_json: str | None = None
        self.last_capture_count = 0

    def write_snapshot(self, raw_bytes: bytes) -> None:
        if len(raw_bytes) > MAX_SNAPSHOT_BYTES:
            raise ValueError(f"snapshot exceeds {MAX_SNAPSHOT_BYTES} byte limit")

        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid snapshot JSON: {exc}") from exc

        if not isinstance(parsed, dict) or "bodyHtml" not in parsed:
            raise ValueError('snapshot JSON must be an object containing "bodyHtml"')

        with self.write_lock:
            self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.snapshot_path.with_name(self.snapshot_path.name + ".tmp")
            tmp_path.write_bytes(raw_bytes)
            # Atomic rename prevents the WASM plugin from reading a partial snapshot.
            os.replace(tmp_path, self.snapshot_path)
            self.last_capture_count += 1
            url = parsed.get("url", "")
            print(
                f"[div-inspector-bridge] capture #{self.last_capture_count}: "
                f"{len(raw_bytes)} bytes ({url})",
                flush=True,
            )

    def update_cursor(self, raw_bytes: bytes) -> None:
        if len(raw_bytes) > MAX_CURSOR_BYTES:
            raise ValueError(f"cursor payload exceeds {MAX_CURSOR_BYTES} byte limit")

        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid cursor JSON: {exc}") from exc

        if not isinstance(parsed, dict):
            raise ValueError("cursor JSON must be an object")

        # Compact single-line JSON keeps SSE data framing on one line.
        compact_json = json.dumps(parsed, separators=(",", ":"))
        with self.clients_lock:
            self.last_cursor_json = compact_json
            clients = list(self.sse_clients)

        self._enqueue_event(clients, "cursor", compact_json)

    def _enqueue_event(
        self,
        clients: list[queue.Queue[tuple[str, str]]],
        event_name: str,
        data: str,
    ) -> None:
        for client_queue in clients:
            try:
                client_queue.put_nowait((event_name, data))
            except queue.Full:
                try:
                    client_queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    client_queue.put_nowait((event_name, data))
                except queue.Full:
                    pass

    def broadcast_reload(self, changed_path: str) -> None:
        event_name = "css-reload" if changed_path.lower().endswith(".css") else "reload"
        with self.clients_lock:
            clients = list(self.sse_clients)
        self._enqueue_event(clients, event_name, "1")


class BridgeProxyHandler(http.server.BaseHTTPRequestHandler):
    state: BridgeState

    def do_GET(self) -> None:
        if self.path == EVENTS_ENDPOINT:
            self.handle_sse_stream()
            return
        # <~> Exposes a lightweight health endpoint so the Div Inspector plugin can probe whether a bridge is already listening. <~>
        # if self.path equals HEALTH_ENDPOINT
            # call self.handle_health_get and return
        self.proxy_request("GET")

    def do_POST(self) -> None:
        if self.path == SNAPSHOT_ENDPOINT:
            self.handle_snapshot_post()
            return
        if self.path == CURSOR_ENDPOINT:
            self.handle_cursor_post()
            return
        self.proxy_request("POST")

    def do_PUT(self) -> None:
        self.proxy_request("PUT")

    def do_DELETE(self) -> None:
        self.proxy_request("DELETE")

    def do_HEAD(self) -> None:
        self.proxy_request("HEAD")

    def do_OPTIONS(self) -> None:
        self.proxy_request("OPTIONS")

    def handle_snapshot_post(self) -> None:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_text(413, "Missing Content-Length header")
            return
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_text(400, "Invalid Content-Length header")
            return
        if content_length < 0 or content_length > MAX_SNAPSHOT_BYTES:
            self._send_text(413, f"Snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes")
            return

        body = self.rfile.read(content_length)
        try:
            self.state.write_snapshot(body)
        except ValueError as exc:
            self._send_text(400, str(exc))
            return

        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_cursor_post(self) -> None:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_text(413, "Missing Content-Length header")
            return
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_text(400, "Invalid Content-Length header")
            return
        if content_length < 0 or content_length > MAX_CURSOR_BYTES:
            self._send_text(413, f"Cursor payload exceeds {MAX_CURSOR_BYTES} bytes")
            return

        body = self.rfile.read(content_length)
        try:
            self.state.update_cursor(body)
        except ValueError as exc:
            self._send_text(400, str(exc))
            return

        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_health_get(self) -> None:
        # build JSON payload with ok=true, target=self.state.target_url, captures=self.state.last_capture_count
        # encode payload as UTF-8 bytes and send 200 OK with Content-Type application/json and Content-Length
        pass

    def handle_sse_stream(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        client_queue: queue.Queue[tuple[str, str]] = queue.Queue(maxsize=16)
        with self.state.clients_lock:
            self.state.sse_clients.append(client_queue)
            initial_cursor = self.state.last_cursor_json

        try:
            if initial_cursor is not None:
                self.wfile.write(
                    b"event: cursor\ndata: " + initial_cursor.encode("utf-8") + b"\n\n"
                )
                self.wfile.flush()
            while True:
                try:
                    event_name, event_data = client_queue.get(timeout=15.0)
                    self.wfile.write(
                        f"event: {event_name}\ndata: {event_data}\n\n".encode("utf-8")
                    )
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with self.state.clients_lock:
                if client_queue in self.state.sse_clients:
                    self.state.sse_clients.remove(client_queue)

    def proxy_request(self, method: str) -> None:
        upstream_url = f"{self.state.target_url}{self.path}"

        req_body: bytes | None = None
        raw_len = self.headers.get("Content-Length")
        if raw_len is not None:
            try:
                content_length = int(raw_len)
            except ValueError:
                content_length = 0
            if content_length > 0:
                req_body = self.rfile.read(content_length)

        # Strip Accept-Encoding so upstream sends uncompressed HTML for script injection.
        skip_req_headers = {"host", "connection", "accept-encoding"}
        forward_headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in skip_req_headers
        }

        request = urllib.request.Request(
            upstream_url,
            data=req_body,
            headers=forward_headers,
            method=method,
        )

        status: int
        resp_headers: list[tuple[str, str]]
        resp_body: bytes
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                status = response.status
                resp_headers = list(response.getheaders())
                resp_body = b"" if method == "HEAD" else response.read()
        except urllib.error.HTTPError as err:
            status = err.code
            resp_headers = list(err.headers.items()) if err.headers else []
            resp_body = b"" if method == "HEAD" else err.read()
        except urllib.error.URLError as err:
            self._send_text(
                502,
                f"Upstream unreachable at {self.state.target_url}: {err.reason}\n",
            )
            return

        content_type = ""
        for key, value in resp_headers:
            if key.lower() == "content-type":
                content_type = value
                break

        if content_type.lower().startswith("text/html") and method != "HEAD":
            html_text = resp_body.decode("utf-8", errors="replace")
            matches = list(_BODY_CLOSE_RE.finditer(html_text))
            if matches:
                insert_at = matches[-1].start()
                html_text = (
                    html_text[:insert_at]
                    + INJECTED_CLIENT_SCRIPT
                    + html_text[insert_at:]
                )
            else:
                html_text = html_text + INJECTED_CLIENT_SCRIPT
            resp_body = html_text.encode("utf-8")

        skip_resp_headers = {
            "transfer-encoding",
            "content-encoding",
            "content-length",
        }
        self.send_response(status)
        for key, value in resp_headers:
            if key.lower() not in skip_resp_headers:
                self.send_header(key, value)
        self.send_header("Content-Length", str(len(resp_body)))
        self.end_headers()
        if method != "HEAD" and resp_body:
            self.wfile.write(resp_body)

    def _send_text(self, status: int, message: str) -> None:
        encoded = message.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args) -> None:
        return


class ThreadingBridgeServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    # <~>
    # Suppresses benign client-disconnect socket tracebacks (such as Windows WinError 10053
    # when browsers or short-timeout IDE requests close idle keep-alive sockets).
    # <~>
    def handle_error(self, request, client_address) -> None:
        # inspect active exception via sys.exc_info()
        # if exception is ConnectionAbortedError, ConnectionResetError, or BrokenPipeError
            # return silently without printing a traceback
        # otherwise delegate to super().handle_error(request, client_address)
        pass


def _scan_watch_mtimes(watch_dir: Path) -> dict[str, int]:
    snapshot: dict[str, int] = {}
    for root, dirs, files in os.walk(watch_dir):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        root_path = Path(root)
        for filename in files:
            file_path = root_path / filename
            if file_path.suffix.lower() not in WATCH_EXTENSIONS:
                continue
            try:
                mtime_ns = file_path.stat().st_mtime_ns
            except OSError:
                continue
            rel_path = str(file_path.relative_to(watch_dir))
            snapshot[rel_path] = mtime_ns
    return snapshot


def run_file_watcher(state: BridgeState, stop_event: threading.Event) -> None:
    if state.watch_dir is None:
        return

    previous = _scan_watch_mtimes(state.watch_dir)
    while not stop_event.is_set():
        if stop_event.wait(0.4):
            break
        current = _scan_watch_mtimes(state.watch_dir)
        changed_path: str | None = None
        for rel_path, mtime_ns in current.items():
            if previous.get(rel_path) != mtime_ns:
                changed_path = rel_path
                break
        if changed_path is not None:
            previous = current
            state.broadcast_reload(changed_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reverse-proxy and live DOM snapshot bridge for OpenIDEA Div Inspector."
    )
    parser.add_argument(
        "--target",
        default="http://127.0.0.1:8765",
        help="Target local dev server URL (default: http://127.0.0.1:8765)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bridge listen host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8766,
        help="Bridge listen port (default: 8766)",
    )
    parser.add_argument(
        "--out",
        default=".openidea/div-inspector.snapshot.json",
        help="Output snapshot JSON path (default: .openidea/div-inspector.snapshot.json)",
    )
    parser.add_argument(
        "--watch",
        default=None,
        help="Optional directory path to watch for live reload (e.g. web)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    snapshot_path = Path(args.out).resolve()
    watch_dir = Path(args.watch).resolve() if args.watch else None

    state = BridgeState(args.target, snapshot_path, watch_dir)
    BridgeProxyHandler.state = state

    server = ThreadingBridgeServer((args.host, args.port), BridgeProxyHandler)
    stop_event = threading.Event()
    if watch_dir is not None:
        watcher = threading.Thread(
            target=run_file_watcher,
            args=(state, stop_event),
            daemon=True,
        )
        watcher.start()

    print(
        f"[div-inspector-bridge] proxy=http://{args.host}:{args.port} "
        f"target={state.target_url} out={snapshot_path} "
        f"watch={watch_dir if watch_dir is not None else 'disabled'}",
        flush=True,
    )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.shutdown()
        server.server_close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
