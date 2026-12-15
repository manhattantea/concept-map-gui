#!/usr/bin/env python3

import argparse
import base64
import hashlib
import http.server
import json
import os
import shutil
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_BODY_BYTES = 1 * 1024 * 1024
MAX_WS_FRAME_BYTES = 16 * 1024 * 1024
DEFAULT_VIEWPORT_WIDTH = 1280
DEFAULT_VIEWPORT_HEIGHT = 800

UNIVERSAL_OBSERVER_JS = r"""
(function () {
  if (window.__oiDivInspectorObserverInit) {
    return;
  }
  window.__oiDivInspectorObserverInit = true;

  var captureTimer = null;
  var reactHookWrapped = false;

  function hasViteClient() {
    return Boolean(
      window.__vite_plugin_react_preamble_installed__ ||
      document.querySelector('script[src*="@vite/client"]')
    );
  }

  function hasWebpackHmr() {
    try {
      var keys = Object.keys(window);
      for (var i = 0; i < keys.length; i += 1) {
        if (keys[i].indexOf("webpackHotUpdate") === 0) {
          return true;
        }
      }
    } catch (_err) {}
    return false;
  }

  function hasAnyReactFiber() {
    if (!document.body) {
      return false;
    }
    var stack = [document.body];
    var checked = 0;
    while (stack.length > 0 && checked < 80) {
      var node = stack.pop();
      checked += 1;
      try {
        var keys = Object.keys(node);
        for (var i = 0; i < keys.length; i += 1) {
          if (keys[i].indexOf("__reactFiber$") === 0 || keys[i].indexOf("__reactInternalInstance$") === 0) {
            return true;
          }
        }
      } catch (_err) {}
      var kids = node.children;
      if (kids) {
        for (var j = kids.length - 1; j >= 0; j -= 1) {
          stack.push(kids[j]);
        }
      }
    }
    return false;
  }

  function hasAnySvelteMeta() {
    if (!document.body) {
      return false;
    }
    var stack = [document.body];
    var checked = 0;
    while (stack.length > 0 && checked < 80) {
      var node = stack.pop();
      checked += 1;
      if (node && node.__svelte_meta) {
        return true;
      }
      var kids = node.children;
      if (kids) {
        for (var j = kids.length - 1; j >= 0; j -= 1) {
          stack.push(kids[j]);
        }
      }
    }
    return false;
  }

  function detectFramework() {
    var viteHmr = hasViteClient();
    var webpackHmr = hasWebpackHmr();

    if (window.__NEXT_DATA__) {
      return { framework: "next", hasHmr: true };
    }
    if (viteHmr) {
      var reactPresent = Boolean(
        window.__vite_plugin_react_preamble_installed__ ||
        window.__REACT_DEVTOOLS_GLOBAL_HOOK__ ||
        hasAnyReactFiber()
      );
      return { framework: reactPresent ? "react-vite" : "vite", hasHmr: true };
    }
    if (window.__NUXT__ || window.__VUE__ || document.querySelector("[data-v-app]")) {
      return { framework: "vue", hasHmr: Boolean(viteHmr || webpackHmr || window.__NUXT__) };
    }
    if (hasAnySvelteMeta()) {
      return { framework: "svelte", hasHmr: Boolean(viteHmr) };
    }
    if (window.ng || document.querySelector("[ng-version]")) {
      var ngDev = Boolean(window.ng && typeof window.ng.getComponent === "function");
      return { framework: "angular", hasHmr: ngDev };
    }
    if (document.querySelector("astro-island")) {
      return { framework: "astro", hasHmr: Boolean(viteHmr) };
    }
    if (window.__REACT_DEVTOOLS_GLOBAL_HOOK__ || hasAnyReactFiber()) {
      return { framework: "react", hasHmr: Boolean(webpackHmr || viteHmr) };
    }
    return { framework: "vanilla", hasHmr: false };
  }

  function normalizeSourceHint(file, line) {
    if (!file || typeof file !== "string") {
      return null;
    }
    var normalized = file.replace(/\\/g, "/");
    if (typeof line === "number" && isFinite(line) && line > 0) {
      return normalized + ":" + Math.floor(line);
    }
    return normalized;
  }

  function extractSourceHint(el) {
    if (!el || el.nodeType !== 1) {
      return null;
    }
    try {
      var keys = Object.keys(el);
      for (var i = 0; i < keys.length; i += 1) {
        var key = keys[i];
        if (key.indexOf("__reactFiber$") === 0 || key.indexOf("__reactInternalInstance$") === 0) {
          var fiber = el[key];
          var hops = 0;
          while (fiber && hops < 8) {
            if (fiber._debugSource && fiber._debugSource.fileName) {
              return normalizeSourceHint(fiber._debugSource.fileName, fiber._debugSource.lineNumber);
            }
            fiber = fiber.return;
            hops += 1;
          }
          break;
        }
      }
    } catch (_err) {}

    try {
      if (el.__svelte_meta && el.__svelte_meta.loc && el.__svelte_meta.loc.file) {
        var svelteLine = el.__svelte_meta.loc.line;
        return normalizeSourceHint(
          el.__svelte_meta.loc.file,
          typeof svelteLine === "number" ? svelteLine + 1 : null
        );
      }
    } catch (_err) {}

    try {
      if (
        el.__vueParentComponent &&
        el.__vueParentComponent.type &&
        el.__vueParentComponent.type.__file
      ) {
        return normalizeSourceHint(el.__vueParentComponent.type.__file, null);
      }
    } catch (_err) {}

    return null;
  }

  function cloneAndAnnotateBody() {
    if (!document.body) {
      return "";
    }
    var clone = document.body.cloneNode(true);
    var liveStack = [document.body];
    var cloneStack = [clone];
    var visited = 0;

    while (liveStack.length > 0 && visited < 4000) {
      var liveEl = liveStack.pop();
      var cloneEl = cloneStack.pop();
      if (!liveEl || !cloneEl) {
        continue;
      }
      visited += 1;

      var tag = liveEl.tagName;
      if (tag === "INPUT") {
        var inputType = (liveEl.type || "").toLowerCase();
        if (inputType === "checkbox" || inputType === "radio") {
          if (liveEl.checked) {
            cloneEl.setAttribute("checked", "");
          } else {
            cloneEl.removeAttribute("checked");
          }
        } else {
          cloneEl.setAttribute("value", liveEl.value || "");
        }
      } else if (tag === "TEXTAREA") {
        cloneEl.textContent = liveEl.value || "";
      } else if (tag === "SELECT") {
        var liveOpts = liveEl.options || [];
        var cloneOpts = cloneEl.options || [];
        for (var o = 0; o < liveOpts.length && o < cloneOpts.length; o += 1) {
          if (liveOpts[o].selected) {
            cloneOpts[o].setAttribute("selected", "");
          } else {
            cloneOpts[o].removeAttribute("selected");
          }
        }
      }

      if (liveEl !== document.body) {
        var srcHint = extractSourceHint(liveEl);
        if (srcHint) {
          cloneEl.setAttribute("data-oi-src", srcHint);
        }
      }

      var liveKids = liveEl.children;
      var cloneKids = cloneEl.children;
      if (liveKids && cloneKids) {
        var count = Math.min(liveKids.length, cloneKids.length);
        for (var i = count - 1; i >= 0; i -= 1) {
          liveStack.push(liveKids[i]);
          cloneStack.push(cloneKids[i]);
        }
      }
    }

    var toRemove = clone.querySelectorAll("script, [data-oi-bridge]");
    for (var r = 0; r < toRemove.length; r += 1) {
      if (toRemove[r].parentNode) {
        toRemove[r].parentNode.removeChild(toRemove[r]);
      }
    }
    return clone.innerHTML;
  }

  function collectCss() {
    var chunks = [];
    var sheets = document.styleSheets || [];
    for (var i = 0; i < sheets.length; i += 1) {
      var sheet = sheets[i];
      try {
        if (sheet.ownerNode && sheet.ownerNode.hasAttribute && sheet.ownerNode.hasAttribute("data-oi-bridge")) {
          continue;
        }
        var rules = sheet.cssRules;
        if (!rules) {
          continue;
        }
        var sheetLines = [];
        for (var j = 0; j < rules.length; j += 1) {
          sheetLines.push(rules[j].cssText);
        }
        if (sheetLines.length > 0) {
          chunks.push(sheetLines.join("\n"));
        }
      } catch (_err) {
        // Skip cross-origin SecurityError stylesheets.
      }
    }
    return chunks.join("\n");
  }

  function collectHtmlAttrs() {
    var out = [];
    var root = document.documentElement;
    if (!root || !root.attributes) {
      return out;
    }
    for (var i = 0; i < root.attributes.length; i += 1) {
      var attr = root.attributes[i];
      out.push([attr.name, attr.value]);
    }
    return out;
  }

  function pushSnapshot() {
    if (typeof window.__oiPushSnapshot !== "function") {
      return;
    }
    var detected = detectFramework();
    var payload = {
      version: 2,
      url: String(window.location.href || ""),
      capturedAt: Date.now(),
      framework: detected.framework,
      hasHmr: detected.hasHmr,
      viewport: {
        width: window.innerWidth || 1280,
        height: window.innerHeight || 800
      },
      htmlAttrs: collectHtmlAttrs(),
      bodyClass: document.body ? String(document.body.className || "") : "",
      bodyHtml: cloneAndAnnotateBody(),
      css: collectCss()
    };
    try {
      window.__oiPushSnapshot(JSON.stringify(payload));
    } catch (_err) {}
  }

  function scheduleCapture(delayMs) {
    var wait = typeof delayMs === "number" ? delayMs : 180;
    if (captureTimer !== null) {
      clearTimeout(captureTimer);
    }
    captureTimer = setTimeout(function () {
      captureTimer = null;
      pushSnapshot();
    }, wait);
  }

  function isBridgeNode(node) {
    var cur = node;
    while (cur && cur.nodeType !== 9) {
      if (cur.nodeType === 1 && cur.hasAttribute && cur.hasAttribute("data-oi-bridge")) {
        return true;
      }
      cur = cur.parentNode;
    }
    return false;
  }

  function hookReactDevtools() {
    if (reactHookWrapped) {
      return;
    }
    var hook = window.__REACT_DEVTOOLS_GLOBAL_HOOK__;
    if (!hook || typeof hook.onCommitFiberRoot !== "function") {
      return;
    }
    try {
      var orig = hook.onCommitFiberRoot;
      hook.onCommitFiberRoot = function () {
        var res = orig.apply(this, arguments);
        scheduleCapture(120);
        return res;
      };
      reactHookWrapped = true;
    } catch (_err) {}
  }

  if (typeof MutationObserver === "function" && document.documentElement) {
    var observer = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i += 1) {
        if (!isBridgeNode(mutations[i].target)) {
          scheduleCapture(180);
          return;
        }
      }
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      characterData: true
    });
  }

  hookReactDevtools();
  window.addEventListener("load", function () {
    hookReactDevtools();
    scheduleCapture(50);
  });
  window.addEventListener("resize", function () {
    scheduleCapture(200);
  });
  window.addEventListener("vite:afterUpdate", function () {
    scheduleCapture(100);
  });

  if (document.readyState === "complete") {
    scheduleCapture(10);
  } else {
    document.addEventListener("DOMContentLoaded", function () {
      hookReactDevtools();
      scheduleCapture(80);
    });
  }

  function updateBrowserOverlay(targetEl, label) {
    var existing = document.querySelector('[data-oi-bridge="overlay"]');
    if (!targetEl) {
      if (existing && existing.parentNode) {
        existing.parentNode.removeChild(existing);
      }
      return;
    }
    var rect = targetEl.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      if (existing && existing.parentNode) {
        existing.parentNode.removeChild(existing);
      }
      return;
    }
    var overlay = existing;
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.setAttribute("data-oi-bridge", "overlay");
      overlay.style.position = "fixed";
      overlay.style.pointerEvents = "none";
      overlay.style.zIndex = "2147483647";
      overlay.style.border = "2px solid #38bdf8";
      overlay.style.background = "rgba(56, 189, 248, 0.14)";
      overlay.style.boxSizing = "border-box";
      overlay.style.transition = "all 90ms ease-out";
      (document.body || document.documentElement).appendChild(overlay);
    }
    overlay.style.left = rect.left + "px";
    overlay.style.top = rect.top + "px";
    overlay.style.width = rect.width + "px";
    overlay.style.height = rect.height + "px";
    overlay.title = label || "";
  }

  window.__oiApplyCursor = function (payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    var fileName = String(payload.fileName || "").toLowerCase();
    if (fileName.endsWith(".css")) {
      var styleEl = document.querySelector('style[data-oi-bridge="live-css"]');
      if (!styleEl) {
        styleEl = document.createElement("style");
        styleEl.setAttribute("data-oi-bridge", "live-css");
        (document.head || document.documentElement).appendChild(styleEl);
      }
      styleEl.textContent = String(payload.liveCssOverride || "");
      scheduleCapture(80);
    }

    var matched = null;
    var selectors = Array.isArray(payload.focusSelectors) ? payload.focusSelectors : [];
    for (var i = 0; i < selectors.length; i += 1) {
      try {
        var candidate = document.querySelector(selectors[i]);
        if (candidate && !isBridgeNode(candidate)) {
          matched = candidate;
          break;
        }
      } catch (_err) {}
    }
    updateBrowserOverlay(matched, payload.activeTagSummary || "");
  };

  window.__oiHotReloadCss = function () {
    var liveStyle = document.querySelector('style[data-oi-bridge="live-css"]');
    if (liveStyle) {
      liveStyle.textContent = "";
    }
    var links = document.querySelectorAll('link[rel="stylesheet"]');
    var pending = 0;
    var ts = Date.now();
    for (var i = 0; i < links.length; i += 1) {
      var link = links[i];
      var href = link.getAttribute("href");
      if (!href) {
        continue;
      }
      try {
        var parsed = new URL(href, window.location.href);
        parsed.searchParams.set("_oi_ts", String(ts));
        pending += 1;
        var done = function () {
          pending -= 1;
          if (pending <= 0) {
            scheduleCapture(180);
          }
        };
        link.addEventListener("load", done, { once: true });
        link.addEventListener("error", done, { once: true });
        link.setAttribute("href", parsed.toString());
      } catch (_err) {}
    }
    scheduleCapture(180);
  };
})();
"""


def _recv_exact(sock: socket.socket, count: int) -> bytes | None:
    chunks: list[bytes] = []
    remaining = count
    while remaining > 0:
        try:
            data = sock.recv(remaining)
        except OSError:
            return None
        if not data:
            return None
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


class Rfc6455Frame:
    @staticmethod
    def encode_frame(payload: bytes, opcode: int = 0x1, mask: bool = False) -> bytes:
        header = bytearray()
        header.append(0x80 | (opcode & 0x0F))
        length = len(payload)
        mask_bit = 0x80 if mask else 0x00
        if length < 126:
            header.append(mask_bit | length)
        elif length < 65536:
            header.append(mask_bit | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(mask_bit | 127)
            header.extend(struct.pack("!Q", length))
        if mask:
            mask_key = os.urandom(4)
            header.extend(mask_key)
            masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
            return bytes(header) + masked
        return bytes(header) + payload

    @staticmethod
    def read_frame(sock: socket.socket) -> tuple[int, bytes] | None:
        hdr = _recv_exact(sock, 2)
        if hdr is None:
            return None
        b0, b1 = hdr[0], hdr[1]
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            ext = _recv_exact(sock, 2)
            if ext is None:
                return None
            length = struct.unpack("!H", ext)[0]
        elif length == 127:
            ext = _recv_exact(sock, 8)
            if ext is None:
                return None
            length = struct.unpack("!Q", ext)[0]
        if length > MAX_WS_FRAME_BYTES:
            return None
        mask_key = b""
        if masked:
            key = _recv_exact(sock, 4)
            if key is None:
                return None
            mask_key = key
        payload = _recv_exact(sock, length) if length > 0 else b""
        if payload is None:
            return None
        if masked and payload:
            payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return opcode, payload


class ConnectorState:
    def __init__(self, app_url: str, requested_framework: str):
        self.app_url = app_url
        self.framework = requested_framework or "unknown"
        self.has_hmr = False
        self.connected = False
        self.browser_name = ""
        self.cdp_port = 0
        self.attached = False
        self.last_error: str | None = None
        self.seq = 0
        self.latest_snapshot_bytes: bytes | None = None
        self.lock = threading.Lock()
        self.ws_clients: list[socket.socket] = []

    def _broadcast_text(self, text: str) -> None:
        frame = Rfc6455Frame.encode_frame(text.encode("utf-8"), opcode=0x1, mask=False)
        with self.lock:
            clients = list(self.ws_clients)
        broken: list[socket.socket] = []
        for client in clients:
            try:
                client.sendall(frame)
            except OSError:
                broken.append(client)
        if broken:
            with self.lock:
                for client in broken:
                    if client in self.ws_clients:
                        self.ws_clients.remove(client)
                    try:
                        client.close()
                    except OSError:
                        pass

    def update_snapshot(self, raw_json: str) -> None:
        try:
            parsed = json.loads(raw_json)
        except (ValueError, TypeError):
            return
        if not isinstance(parsed, dict) or "bodyHtml" not in parsed:
            return

        encoded = raw_json.encode("utf-8")
        with self.lock:
            self.latest_snapshot_bytes = encoded
            self.seq += 1
            seq = self.seq
            fw = parsed.get("framework")
            if isinstance(fw, str) and fw.strip():
                self.framework = fw.strip()
            self.has_hmr = bool(parsed.get("hasHmr", self.has_hmr))
            url = parsed.get("url")
            if isinstance(url, str) and url.strip():
                self.app_url = url.strip()
            self.connected = True
            self.last_error = None
            wakeup = json.dumps(
                {
                    "type": "snapshot",
                    "seq": seq,
                    "framework": self.framework,
                    "hasHmr": self.has_hmr,
                    "url": self.app_url,
                },
                separators=(",", ":"),
            )
        self._broadcast_text(wakeup)

    def broadcast_status(self, event_type: str, message: str = "") -> None:
        with self.lock:
            payload = json.dumps(
                {
                    "type": event_type,
                    "seq": self.seq,
                    "framework": self.framework,
                    "hasHmr": self.has_hmr,
                    "connected": self.connected,
                    "error": message,
                },
                separators=(",", ":"),
            )
        self._broadcast_text(payload)


class CdpClient:
    def __init__(self, ws_url: str, state: ConnectorState):
        self.ws_url = ws_url
        self.state = state
        self.sock: socket.socket | None = None
        self.send_lock = threading.Lock()
        self.next_id = 1
        self.stop_event = threading.Event()
        self.reader_thread: threading.Thread | None = None

    def connect(self) -> None:
        parsed = urllib.parse.urlsplit(self.ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        sock = socket.create_connection((host, port), timeout=5.0)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        sock.sendall(req.encode("ascii"))

        # Read headers byte-by-byte so the handshake never consumes initial WebSocket frames.
        response_buf = bytearray()
        while b"\r\n\r\n" not in response_buf:
            chunk = sock.recv(1)
            if not chunk:
                sock.close()
                raise RuntimeError("CDP WebSocket handshake closed unexpectedly")
            response_buf.extend(chunk)
            if len(response_buf) > 16384:
                sock.close()
                raise RuntimeError("CDP WebSocket handshake headers exceeded limit")

        status_line = response_buf.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        if " 101 " not in status_line:
            sock.close()
            raise RuntimeError(f"CDP WebSocket upgrade failed: {status_line}")

        sock.settimeout(None)
        self.sock = sock
        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

        self.send_command("Page.enable")
        self.send_command("Runtime.enable")
        self.send_command("Runtime.addBinding", {"name": "__oiPushSnapshot"})
        self.send_command("Page.addScriptToEvaluateOnNewDocument", {"source": UNIVERSAL_OBSERVER_JS})
        self.evaluate_js(UNIVERSAL_OBSERVER_JS)

    def send_command(self, method: str, params: dict | None = None) -> int:
        with self.send_lock:
            if self.sock is None:
                return 0
            cmd_id = self.next_id
            self.next_id += 1
            body = json.dumps(
                {"id": cmd_id, "method": method, "params": params or {}},
                separators=(",", ":"),
            ).encode("utf-8")
            frame = Rfc6455Frame.encode_frame(body, opcode=0x1, mask=True)
            self.sock.sendall(frame)
            return cmd_id

    def evaluate_js(self, expression: str) -> None:
        self.send_command(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": False, "silent": True},
        )

    def navigate(self, url: str) -> None:
        self.send_command("Page.navigate", {"url": url})

    def reload_page(self) -> None:
        self.send_command("Page.reload", {"ignoreCache": False})

    def _read_loop(self) -> None:
        while not self.stop_event.is_set():
            sock = self.sock
            if sock is None:
                break
            frame = Rfc6455Frame.read_frame(sock)
            if frame is None:
                break
            opcode, payload = frame
            if opcode == 0x8:
                break
            if opcode == 0x9:
                pong = Rfc6455Frame.encode_frame(payload, opcode=0xA, mask=True)
                try:
                    with self.send_lock:
                        if self.sock is not None:
                            self.sock.sendall(pong)
                except OSError:
                    break
                continue
            if opcode == 0x1:
                try:
                    message = json.loads(payload.decode("utf-8", errors="replace"))
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                method = message.get("method")
                if method == "Runtime.bindingCalled":
                    params = message.get("params") or {}
                    if params.get("name") == "__oiPushSnapshot":
                        self.state.update_snapshot(params.get("payload", ""))
                elif method == "Page.loadEventFired":
                    try:
                        self.evaluate_js(UNIVERSAL_OBSERVER_JS)
                    except OSError:
                        break

        with self.state.lock:
            self.state.connected = False
            self.state.last_error = "Browser CDP session closed"
        self.state.broadcast_status("disconnected", "Browser CDP session closed")

    def close(self) -> None:
        self.stop_event.set()
        sock = self.sock
        self.sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def find_browser_binary() -> str | None:
    for name in ("msedge", "chrome", "chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found

    if os.name == "nt":
        roots = [
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        rel_paths = (
            Path("Microsoft") / "Edge" / "Application" / "msedge.exe",
            Path("Google") / "Chrome" / "Application" / "chrome.exe",
        )
        for root in roots:
            if not root:
                continue
            for rel in rel_paths:
                candidate = Path(root) / rel
                if candidate.is_file():
                    return str(candidate)

    if sys.platform == "darwin":
        mac_candidates = (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        )
        for candidate in mac_candidates:
            if os.path.isfile(candidate):
                return candidate

    return None


def _query_cdp_page_ws_url(port: int, app_url: str, timeout_s: float) -> str | None:
    url = f"http://127.0.0.1:{port}/json/list"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            targets = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if not isinstance(targets, list):
        return None

    fallback_ws: str | None = None
    for target in targets:
        if not isinstance(target, dict):
            continue
        if target.get("type") != "page":
            continue
        ws_url = target.get("webSocketDebuggerUrl")
        if not isinstance(ws_url, str) or not ws_url:
            continue
        target_url = str(target.get("url") or "")
        if app_url and target_url.startswith(app_url):
            return ws_url
        if fallback_ws is None:
            fallback_ws = ws_url
    return fallback_ws


def _is_loopback_http_url(raw_url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme != "http":
        return False
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


class BrowserSession:
    def __init__(self, app_url: str, cdp_attach_port: int, state: ConnectorState):
        self.app_url = app_url
        self.cdp_attach_port = cdp_attach_port
        self.state = state
        self.proc: subprocess.Popen | None = None
        self.temp_dir: Path | None = None
        self.cdp: CdpClient | None = None

    def start(self) -> None:
        ws_url: str | None = None
        if self.cdp_attach_port > 0:
            ws_url = _query_cdp_page_ws_url(self.cdp_attach_port, self.app_url, timeout_s=2.0)
            if not ws_url:
                raise RuntimeError(
                    f"No attachable browser page target found on CDP port {self.cdp_attach_port}"
                )
            self.state.attached = True
            self.state.cdp_port = self.cdp_attach_port
            self.state.browser_name = "attached"
        else:
            binary = find_browser_binary()
            if not binary:
                raise RuntimeError("No Chromium/Edge/Chrome browser found for live preview")
            port = pick_free_port()
            self.temp_dir = Path(tempfile.mkdtemp(prefix="oi-div-inspector-"))
            cmd = [
                binary,
                "--headless=new",
                f"--remote-debugging-port={port}",
                "--remote-allow-origins=*",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-gpu",
                f"--window-size={DEFAULT_VIEWPORT_WIDTH},{DEFAULT_VIEWPORT_HEIGHT}",
                f"--user-data-dir={self.temp_dir}",
                self.app_url,
            ]
            # Suppress browser stdout/stderr so they never corrupt our stdout JSON handshake.
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError(
                        f"Headless browser exited immediately with code {self.proc.returncode}"
                    )
                ws_url = _query_cdp_page_ws_url(port, self.app_url, timeout_s=0.5)
                if ws_url:
                    break
                time.sleep(0.1)

            if not ws_url:
                self.stop()
                raise RuntimeError("Timed out waiting for headless browser DevTools endpoint")

            self.state.attached = False
            self.state.cdp_port = port
            self.state.browser_name = os.path.basename(binary)

        self.cdp = CdpClient(ws_url, self.state)
        self.cdp.connect()

    def stop(self) -> None:
        if self.cdp is not None:
            self.cdp.close()
            self.cdp = None
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
                        self.proc.wait(timeout=1.0)
            except OSError:
                pass
            self.proc = None
        if self.temp_dir is not None:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None


class ControlHandler(http.server.BaseHTTPRequestHandler):
    rbufsize = 0
    state: ConnectorState
    session: BrowserSession

    def _send_json(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            with self.state.lock:
                payload = json.dumps(
                    {
                        "ok": True,
                        "appUrl": self.state.app_url,
                        "framework": self.state.framework,
                        "hasHmr": self.state.has_hmr,
                        "connected": self.state.connected,
                        "seq": self.state.seq,
                        "cdpPort": self.state.cdp_port,
                        "attached": self.state.attached,
                        "error": self.state.last_error,
                    },
                    separators=(",", ":"),
                ).encode("utf-8")
            self._send_json(200, payload)
            return

        if path == "/snapshot":
            with self.state.lock:
                snap = self.state.latest_snapshot_bytes
            if snap is None:
                self._send_empty(204)
            else:
                self._send_json(200, snap)
            return

        if path == "/ws":
            self._handle_ws_upgrade()
            return

        self._send_text(404, "not found")

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send_text(400, "invalid content-length")
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_text(413, "payload too large")
            return

        raw_body = self.rfile.read(length) if length > 0 else b""
        body_text = raw_body.decode("utf-8", errors="replace").strip()
        parsed_body: dict = {}
        if body_text:
            try:
                loaded = json.loads(body_text)
                if isinstance(loaded, dict):
                    parsed_body = loaded
            except ValueError:
                self._send_text(400, "invalid json")
                return

        if path == "/cursor":
            cdp = self.session.cdp
            if cdp is not None:
                json_str = json.dumps(parsed_body, separators=(",", ":"))
                try:
                    cdp.evaluate_js(
                        "window.__oiApplyCursor && window.__oiApplyCursor(" + json_str + ")"
                    )
                except OSError:
                    pass
            self._send_empty(204)
            return

        if path == "/reload":
            file_path = str(parsed_body.get("filePath") or "")
            cdp = self.session.cdp
            if cdp is not None:
                try:
                    if file_path.lower().endswith(".css"):
                        cdp.evaluate_js("window.__oiHotReloadCss && window.__oiHotReloadCss()")
                    else:
                        with self.state.lock:
                            has_hmr = self.state.has_hmr
                        # Skip forced reload when React/Vite/Next HMR handles edits natively.
                        if not has_hmr:
                            cdp.reload_page()
                except OSError:
                    pass
            self._send_empty(204)
            return

        if path == "/navigate":
            target_url = str(parsed_body.get("url") or "").strip()
            if not _is_loopback_http_url(target_url):
                self._send_text(400, "loopback http url required")
                return
            with self.state.lock:
                self.state.app_url = target_url
            cdp = self.session.cdp
            if cdp is not None:
                try:
                    cdp.navigate(target_url)
                except OSError:
                    pass
            self._send_empty(204)
            return

        if path == "/shutdown":
            self._send_empty(204)
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        self._send_text(404, "not found")

    def _handle_ws_upgrade(self) -> None:
        ws_key = self.headers.get("Sec-WebSocket-Key")
        if not ws_key:
            self._send_text(400, "missing Sec-WebSocket-Key")
            return

        accept = base64.b64encode(
            hashlib.sha1((ws_key.strip() + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n"
            "\r\n"
        )
        self.connection.sendall(handshake.encode("ascii"))
        self.close_connection = True

        initial_wakeup: str | None = None
        with self.state.lock:
            self.state.ws_clients.append(self.connection)
            if self.state.latest_snapshot_bytes is not None:
                initial_wakeup = json.dumps(
                    {
                        "type": "snapshot",
                        "seq": self.state.seq,
                        "framework": self.state.framework,
                        "hasHmr": self.state.has_hmr,
                        "url": self.state.app_url,
                    },
                    separators=(",", ":"),
                )

        try:
            if initial_wakeup is not None:
                self.connection.sendall(
                    Rfc6455Frame.encode_frame(
                        initial_wakeup.encode("utf-8"), opcode=0x1, mask=False
                    )
                )
            while True:
                frame = Rfc6455Frame.read_frame(self.connection)
                if frame is None:
                    break
                opcode, payload = frame
                if opcode == 0x8:
                    try:
                        self.connection.sendall(
                            Rfc6455Frame.encode_frame(b"", opcode=0x8, mask=False)
                        )
                    except OSError:
                        pass
                    break
                if opcode == 0x9:
                    self.connection.sendall(
                        Rfc6455Frame.encode_frame(payload, opcode=0xA, mask=False)
                    )
        except OSError:
            pass
        finally:
            with self.state.lock:
                if self.connection in self.state.ws_clients:
                    self.state.ws_clients.remove(self.connection)

    def log_message(self, format: str, *args) -> None:
        return


class ThreadingControlServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def install_shutdown_signals(server: http.server.HTTPServer) -> None:
    def _on_signal(_signum, _frame) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _on_signal)
            except (OSError, ValueError):
                pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Managed universal CDP live host connector for OpenIDEA Div Inspector."
    )
    parser.add_argument(
        "--app-url", required=True, help="Target local app URL (e.g. http://localhost:5173)"
    )
    parser.add_argument(
        "--control-port", type=int, default=0, help="Loopback control port (0 for ephemeral)"
    )
    parser.add_argument(
        "--cdp-port", type=int, default=0, help="Optional existing Chromium/Edge CDP port to attach"
    )
    parser.add_argument("--framework", default="unknown", help="Workspace-detected framework hint")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    state = ConnectorState(args.app_url, args.framework)
    session = BrowserSession(args.app_url, args.cdp_port, state)

    ControlHandler.state = state
    ControlHandler.session = session
    server = ThreadingControlServer(("127.0.0.1", args.control_port), ControlHandler)
    actual_port = int(server.server_address[1])

    try:
        session.start()
    except Exception as exc:
        server.server_close()
        sys.stderr.write(json.dumps({"error": str(exc)}, separators=(",", ":")) + "\n")
        sys.stderr.flush()
        return 1

    handshake = {
        "controlPort": actual_port,
        "cdpPort": state.cdp_port,
        "attached": state.attached,
        "browser": state.browser_name,
    }
    sys.stdout.write(json.dumps(handshake, separators=(",", ":")) + "\n")
    sys.stdout.flush()

    install_shutdown_signals(server)
    try:
        server.serve_forever()
    finally:
        session.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
