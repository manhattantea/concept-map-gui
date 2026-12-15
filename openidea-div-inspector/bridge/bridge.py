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

  if (typeof MutationObserver === "function" && document.documentElement) {
    var observer = new MutationObserver(function (records) {
      // <~>
      // Ignores DOM mutations caused by our own highlight overlay or live-CSS tag
      // so moving the highlight never triggers an infinite snapshot loop, while
      // still repositioning the highlight when real app DOM shifts dynamically.
      // <~>
      // check if any record in records targets a node outside [data-oi-bridge]
      // if all records belong to [data-oi-bridge] elements, return early
      scheduleCapture(false);
      // call scheduleHighlightSync() so overlay tracks dynamic layout/DOM shifts
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      characterData: true
    });
  }

  // <~>
  // Draws a light, non-blocking highlight box and tag pill over the live element
  // matching the OpenIDEA caret, plus an in-place live CSS style tag, driven by
  // SSE events from bridge/bridge.py without reloading the running app.
  // <~>
  // state variables: currentCursorPayload (null), highlightedEl (null), matchCount (0), overlayEl (null), labelEl (null), liveCssEl (null), syncRafId (0)

  // function ensureOverlayElements()
    // if overlayEl is not created or disconnected from document.documentElement
      // create fixed-position div with data-oi-bridge="overlay", pointer-events: none, z-index: 2147483647, display: none
      // style box with light cyan border (1.5px solid rgba(56, 189, 248, 0.85)), subtle tint (rgba(56, 189, 248, 0.10)), 3px radius, and 90ms position/size transition
      // create child pill div with data-oi-bridge="label" pinned at top-left above box (-20px top, clamped inside viewport when near top edge)
      // style pill with dark translucent background, 11px monospace light text, 2px 6px padding, pointer-events: none
      // append overlayEl to document.documentElement

  // function ensureLiveCssElement()
    // if liveCssEl is not created or disconnected
      // create style tag with data-oi-bridge="live-css" and append to document.head

  // function isVisibleLiveElement(el)
    // reject null, non-element nodes, or elements inside [data-oi-bridge]
    // read getBoundingClientRect() and return true when width > 0 and height > 0

  // function findMatchingElement(selectors)
    // for each selector in selectors
      // run document.querySelectorAll(selector) inside try/catch (skip invalid selectors)
      // filter out elements inside [data-oi-bridge]
      // if any matches exist
        // pick first visible match via isVisibleLiveElement, falling back to first match
        // return { element, count: matches.length }
    // return { element: null, count: 0 }

  // function positionHighlight()
    // if highlightedEl is null or not connected to document
      // hide overlayEl (display: none) and return
    // read rect = highlightedEl.getBoundingClientRect()
    // if rect.width === 0 and rect.height === 0
      // hide overlayEl and return
    // set overlayEl left/top/width/height to rect values and display: block
    // position labelEl above box unless rect.top < 24, in which case tuck inside top-left (top: 2px)
    // format label text as activeTagSummary (or tagName) plus " (1/N)" when matchCount > 1

  // function scheduleHighlightSync()
    // if syncRafId is non-zero, return
    // schedule requestAnimationFrame to clear syncRafId, re-resolve highlightedEl if disconnected, and call positionHighlight()

  // function applyCursorPayload(payload)
    // store payload in currentCursorPayload
    // if payload.fileName ends with ".css"
      // call ensureLiveCssElement() and set liveCssEl.textContent = payload.liveCssOverride || ""
    // call ensureOverlayElements()
    // resolve { element, count } = findMatchingElement(payload.focusSelectors || [])
    // store element in highlightedEl and count in matchCount
    // call positionHighlight()

  // function hotReloadStylesheets()
    // query all link[rel="stylesheet"] elements in document
    // for each link with an href attribute
      // append or replace "_oi_ts=<Date.now()>" query param on href so browser fetches updated CSS without reloading JS/data state
    // clear liveCssEl.textContent after stylesheets start reloading

  window.addEventListener("load", function () {
    scheduleCapture(true);
    // call scheduleHighlightSync()
  });
  window.addEventListener("resize", function () {
    scheduleCapture(false);
    // call scheduleHighlightSync()
  });
  // attach capture-phase "scroll" listener on window calling scheduleHighlightSync() so highlight tracks scrolling containers and graph panes

  if (document.readyState === "complete") {
    scheduleCapture(true);
  }

  if (typeof EventSource === "function") {
    try {
      var source = new EventSource("/__div_inspector__/events");
      source.addEventListener("reload", function () {
        window.location.reload();
      });
      // add "css-reload" listener calling hotReloadStylesheets() so saving .css preserves live JS state and loaded data
      // add "cursor" listener parsing JSON event.data and calling applyCursorPayload(parsed)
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

    # <~>
    # Stores the latest cursor/live-CSS JSON from OpenIDEA and broadcasts it over SSE
    # to every connected live preview tab, dropping stale queued frames if a client lags.
    # <~>
    def update_cursor(self, raw_bytes: bytes) -> None:
        # validate len(raw_bytes) <= MAX_CURSOR_BYTES, raising ValueError if exceeded
        # decode UTF-8 and parse JSON, requiring a JSON object dict
        # re-serialize compact single-line JSON (separators=(",", ":")) so SSE data framing stays single-line
        # under self.clients_lock, store compact JSON in self.last_cursor_json and snapshot self.sse_clients
        # call self._enqueue_event(clients, "cursor", compact_json)

    # <~>
    # Delivers a named SSE event to all connected preview clients without blocking,
    # evicting the oldest unread event when a slow client's queue is full.
    # <~>
    def _enqueue_event(
        self,
        clients: list[queue.Queue[tuple[str, str]]],
        event_name: str,
        data: str,
    ) -> None:
        for client_queue in clients:
            # try client_queue.put_nowait((event_name, data))
            # if queue.Full: drop one oldest item via get_nowait() (ignoring queue.Empty) and retry put_nowait once

    def broadcast_reload(self, changed_path: str) -> None:
        # <~>
        # Routes .css file saves to an in-place "css-reload" SSE event so loaded app
        # data and JS graph state survive CSS saves; all other files trigger full "reload".
        # <~>
        # choose event_name = "css-reload" if changed_path.lower().endswith(".css") else "reload"
        # snapshot self.sse_clients under self.clients_lock
        # call self._enqueue_event(clients, event_name, "1")


class BridgeProxyHandler(http.server.BaseHTTPRequestHandler):
    state: BridgeState

    def do_GET(self) -> None:
        if self.path == EVENTS_ENDPOINT:
            self.handle_sse_stream()
            return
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

    # <~>
    # Receives live caret selector and CSS buffer updates posted by the OpenIDEA plugin
    # and forwards them into BridgeState for SSE broadcast.
    # <~>
    def handle_cursor_post(self) -> None:
        # validate Content-Length header exists, parses as int, and is in 0..=MAX_CURSOR_BYTES (respond 413/400 on error)
        # read content_length bytes from self.rfile
        # call self.state.update_cursor(body); on ValueError respond 400 with error message
        # respond 204 No Content with Content-Length 0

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
            # if initial_cursor is not None
                # write b"event: cursor\ndata: " + initial_cursor.encode("utf-8") + b"\n\n" and flush so newly opened/reloaded previews restore highlight immediately
            while True:
                try:
                    event_name, event_data = client_queue.get(timeout=15.0)
                    # write f"event: {event_name}\ndata: {event_data}\n\n".encode("utf-8")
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
