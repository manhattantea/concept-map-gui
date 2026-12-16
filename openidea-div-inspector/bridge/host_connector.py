#!/usr/bin/env python3
# <~>
# Manages the headless or attached Chromium CDP session, injects the DOM/CSS observer,
# caches split DOM and CSS snapshots in memory, and serves authenticated HTTP/1.1 and
# WebSocket wakeups to OpenIDEA's Rust WASM plugin. Reuses a persistent browser profile,
# reassembles fragmented CDP WebSocket frames, and binds browser lifetime to a Win32 Job
# Object plus an idle/parent watchdog so no orphaned Chromium processes leak.
# <~>

import argparse
import base64
import ctypes
import hashlib
import http.client
import http.server
import json
import os
import secrets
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
import urllib.parse
from pathlib import Path

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_BODY_BYTES = 1 * 1024 * 1024
MAX_WS_FRAME_BYTES = 16 * 1024 * 1024
DEFAULT_VIEWPORT_WIDTH = 1280
DEFAULT_VIEWPORT_HEIGHT = 800
IDLE_SHUTDOWN_SECONDS = 90.0
WS_SEND_TIMEOUT_SECONDS = 2.0
PERSISTENT_PROFILE_DIR_NAME = "oi-div-inspector-profile"

UNIVERSAL_OBSERVER_JS = r"""
(function () {
  if (window.__oiDivInspectorObserverInit) {
    return;
  }
  window.__oiDivInspectorObserverInit = true;

  var captureTimer = null;
  var maxWaitTimer = null;
  var reactHookWrapped = false;
  var cachedFramework = null;
  var cachedReactFiberKey = null;
  var cssDirty = true;
  var cachedCssText = "";
  var cachedCssHash = "";
  var lastPushedHtmlHash = "";
  var lastPushedCssHash = "";
  var lastPushedMetaKey = "";
  var lastLiveCssOverride = "";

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

  // <~>
  // Detects framework and HMR capability once per document load and caches the result so
  // subsequent snapshots skip window key enumeration and repeated DOM scans.
  // <~>
  function detectFramework(forceRefresh) {
    // if not forceRefresh and cachedFramework is set
      // return cachedFramework

    // evaluate window.__NEXT_DATA__, hasViteClient, hasWebpackHmr, Vue/Nuxt, Svelte, Angular, Astro, React, or vanilla fallback
    // store result in cachedFramework and return it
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

  // <~>
  // Extracts a normalized file:line source hint from React, Svelte, or Vue element metadata.
  // Caches the React fiber property suffix on first discovery for O(1) lookups across 4000 nodes
  // and falls back to React 19 _debugStack frames when _debugSource is absent.
  // <~>
  function extractSourceHint(el) {
    // if el is missing or nodeType is not 1
      // return null

    // React lookup
    // if cachedReactFiberKey is set
      // read fiber from el[cachedReactFiberKey]
    // else if framework is React-based or unknown
      // scan Object.keys(el) once for "__reactFiber$" or "__reactInternalInstance$" prefix
      // if found, cache key in cachedReactFiberKey and read fiber
    // walk up fiber.return at most 8 hops
      // if fiber._debugSource and fiber._debugSource.fileName exist
        // return normalizeSourceHint(fileName, lineNumber)
      // if fiber._debugStack and fiber._debugStack.stack is a string (React 19 owner stack)
        // parse first non-node_modules frame URL/path and 1-based line number via regex
        // strip origin/query params and return normalizeSourceHint(path, line)

    // Svelte lookup: check el.__svelte_meta.loc.file and loc.line + 1
    // Vue lookup: check el.__vueParentComponent.type.__file
    // return null when no framework metadata matches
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

  // <~>
  // Computes a fast 32-bit FNV-1a hex digest for DOM and CSS deduplication so unchanged
  // payloads never cross CDP or trigger downstream WASM and WebView re-renders.
  // <~>
  function hashFnv1a(text) {
    // compute 32-bit FNV-1a hash over UTF-16 code units of text and return length + ":" + unsigned hex
  }

  // <~>
  // Rewrites relative url(...) asset references inside a CSS sheet against its base URL
  // so fonts and background images load inside OpenIDEA's isolated Shadow DOM webview.
  // <~>
  function rewriteCssUrls(cssText, baseUrl) {
    // if cssText does not contain "url(" (case-insensitive)
      // return cssText
    // replace url(...) tokens whose target is not data:, blob:, http:, https:, //, or #
      // resolve relative path against baseUrl via new URL(raw, baseUrl).href
      // leave malformed URLs untouched
  }

  // <~>
  // Collects CSS rules from document.styleSheets and document.adoptedStyleSheets only when
  // stylesheets changed (cssDirty or sheet count changed), caching the combined text and hash.
  // <~>
  function collectCssIfNeeded() {
    // count current document.styleSheets and document.adoptedStyleSheets lengths
    // if not cssDirty and counts match last captured counts and cachedCssText is populated
      // return { css: cachedCssText, hash: cachedCssHash }

    // iterate document.styleSheets (skipping ownerNode with data-oi-bridge) and document.adoptedStyleSheets
      // read sheet.cssRules safely (catch cross-origin SecurityError)
      // join rules[j].cssText and pass through rewriteCssUrls using sheet.href || window.location.href
    // join chunks into cachedCssText, compute cachedCssHash via hashFnv1a, clear cssDirty
    // return { css: cachedCssText, hash: cachedCssHash }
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

  // <~>
  // Captures body HTML and (only when changed) CSS, hashes both with FNV-1a to drop
  // duplicate pushes, and omits unchanged CSS from the CDP binding payload.
  // <~>
  function pushSnapshot(forceFull) {
    // if typeof window.__oiPushSnapshot !== "function"
      // return

    // call detectFramework(Boolean(forceFull))
    // capture htmlAttrs, bodyClass, url, viewport, bodyHtml via cloneAndAnnotateBody()
    // compute htmlHash via hashFnv1a(bodyHtml) and metaKey from url + bodyClass + viewport + htmlAttrs
    // call collectCssIfNeeded() to obtain cssResult.css and cssResult.hash

    // skip CDP push when nothing changed
    // if not forceFull and htmlHash === lastPushedHtmlHash and cssResult.hash === lastPushedCssHash and metaKey === lastPushedMetaKey
      // return

    // determine whether cssChanged (forceFull or cssResult.hash !== lastPushedCssHash)
    // build payload object with version: 2, url, capturedAt, framework, hasHmr, viewport, htmlAttrs, bodyClass, bodyHtml, htmlHash, cssHash
    // if cssChanged
      // include payload.css = cssResult.css and payload.cssUnchanged = false
    // else
      // omit payload.css and set payload.cssUnchanged = true

    // update lastPushedHtmlHash, lastPushedCssHash, lastPushedMetaKey
    // call window.__oiPushSnapshot(JSON.stringify(payload)) inside try/catch
  }

  // <~>
  // Schedules snapshot capture with a short trailing debounce (default 50ms) bounded by
  // a 180ms max-wait throttle cap so rapid animations or streaming updates cannot starve capture.
  // <~>
  function scheduleCapture(delayMs) {
    // normalize wait = typeof delayMs === "number" ? delayMs : 50
    // clear existing captureTimer and arm a new timeout of wait ms calling flushCapture
    // if maxWaitTimer is null
      // arm maxWaitTimer for 180ms calling flushCapture so continuous mutations still emit
    // flushCapture clears both captureTimer and maxWaitTimer, then calls pushSnapshot(false)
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

  // <~>
  // Checks whether a DOM mutation touched stylesheet nodes (<head>, <style>, or <link>)
  // so collectCssIfNeeded only re-serializes CSSOM rules when styles actually changed.
  // <~>
  function isStyleMutationTarget(node) {
    // walk up from node to document; return true if tagName is STYLE, LINK, or HEAD
    // return false otherwise
  }

  if (typeof MutationObserver === "function" && document.documentElement) {
    var observer = new MutationObserver(function (mutations) {
      var sawAppMutation = false;
      for (var i = 0; i < mutations.length; i += 1) {
        var mut = mutations[i];
        if (isBridgeNode(mut.target)) {
          continue;
        }
        sawAppMutation = true;
        // mark cssDirty when target is head/style/link or added/removed nodes contain style/link
        // if isStyleMutationTarget(mut.target) or addedNodes/removedNodes include STYLE or LINK
          // set cssDirty = true
      }
      if (sawAppMutation) {
        scheduleCapture(50);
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
    cachedFramework = null;
    cssDirty = true;
    hookReactDevtools();
    scheduleCapture(30);
  });
  window.addEventListener("resize", function () {
    scheduleCapture(120);
  });
  window.addEventListener("vite:afterUpdate", function () {
    cssDirty = true;
    scheduleCapture(40);
  });

  if (document.readyState === "complete") {
    scheduleCapture(10);
  } else {
    document.addEventListener("DOMContentLoaded", function () {
      cssDirty = true;
      hookReactDevtools();
      scheduleCapture(40);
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

  // <~>
  // Applies attached-browser highlight overlay and live CSS buffer without triggering
  // a snapshot re-capture loop (the webview already renders liveCssOverride directly).
  // <~>
  window.__oiApplyCursor = function (payload) {
    // if payload is not an object -> return
    // if fileName ends with ".css" and payload.liveCssOverride differs from lastLiveCssOverride
      // update or create style[data-oi-bridge="live-css"] textContent and save lastLiveCssOverride
      // do NOT call scheduleCapture here to prevent CSS caret feedback loops

    // if payload.focusSelectors is empty
      // clear overlay via updateBrowserOverlay(null, "") and return
    // find first non-bridge element matching payload.focusSelectors and call updateBrowserOverlay
  };

  // <~>
  // Hot-reloads only the saved <link rel="stylesheet"> (falling back to all links if none
  // match savedFileName) and captures once after stylesheet load settles instead of twice.
  // <~>
  window.__oiHotReloadCss = function (savedFileName) {
    // clear style[data-oi-bridge="live-css"] and reset lastLiveCssOverride = ""
    // set cssDirty = true
    // collect matching link[rel="stylesheet"] elements whose href path ends with savedFileName (case-insensitive)
    // if no link matches savedFileName, fall back to all link[rel="stylesheet"] elements
    // if target links list is empty
      // call scheduleCapture(40) and return
    // bust cache with _oi_ts=Date.now() on each target link, wait for all load/error events (with 800ms safety timeout)
      // when pending reaches 0, set cssDirty = true and call scheduleCapture(30) once
  };
})();
"""


# <~>
# Fast RFC 6455 framing with prefill buffer support (so buffered HTTP handshakes never
# drop trailing WebSocket bytes), vectorized XOR masking, and full fragmented-frame
# reassembly so large Chromium CDP snapshots never silently break.
# <~>
def _xor_mask(payload: bytes, mask_key: bytes) -> bytes:
    # if payload is empty -> return b""
    # repeat 4-byte mask_key to len(payload) and XOR in C via int.from_bytes(..., "big") ^ repeated mask int, then .to_bytes(len(payload), "big")


def _recv_exact(
    sock: socket.socket, count: int, prefill: bytearray | None = None
) -> bytes | None:
    # if count <= 0 -> return b""
    # consume up to count bytes from prefill first (deleting consumed prefix from prefill)
    # loop sock.recv(remaining) until remaining == 0; return None on OSError or EOF


class Rfc6455Frame:
    @staticmethod
    def encode_frame(payload: bytes, opcode: int = 0x1, mask: bool = False) -> bytes:
        # build RFC 6455 header with FIN=1, opcode, 7-bit/16-bit/64-bit length, and mask bit
        # if mask is True -> generate 4-byte os.urandom(4) key and apply _xor_mask(payload, mask_key)
        # return header + payload

    @staticmethod
    def read_frame(
        sock: socket.socket, prefill: bytearray | None = None
    ) -> tuple[bool, int, bytes] | None:
        # read 2-byte header via _recv_exact(sock, 2, prefill)
        # extract fin = bool(b0 & 0x80), opcode = b0 & 0x0F, masked = bool(b1 & 0x80), length = b1 & 0x7F
        # read 2-byte or 8-byte extended length if length is 126 or 127; reject if length > MAX_WS_FRAME_BYTES
        # read 4-byte mask_key if masked, then payload via _recv_exact(sock, length, prefill)
        # unmask with _xor_mask if masked and return (fin, opcode, payload)

    @staticmethod
    def read_message(
        sock: socket.socket, prefill: bytearray | None = None
    ) -> tuple[int, bytes] | None:
        # loop reading frames via read_frame(sock, prefill)
        # if control frame (opcode >= 0x8: close 0x8, ping 0x9, pong 0xA) -> return (opcode, payload) immediately
        # if first data frame (opcode in (0x1, 0x2)) and fin is True -> return (opcode, payload)
        # otherwise accumulate fragments across continuation frames (opcode == 0x0) enforcing MAX_WS_FRAME_BYTES total
        # when fin is True -> join fragments and return (initial_opcode, joined_bytes)


# <~>
# Holds split DOM and CSS snapshot caches, per-session auth token, activity timestamp,
# and per-client WebSocket write locks so concurrent broadcasts and pongs never interleave
# bytes or stall the CDP reader thread.
# <~>
class ConnectorState:
    def __init__(self, app_url: str, requested_framework: str, token: str):
        self.app_url = app_url
        self.framework = requested_framework or "unknown"
        self.token = token
        self.has_hmr = False
        self.connected = False
        self.browser_name = ""
        self.cdp_port = 0
        self.attached = False
        self.last_error: str | None = None
        self.seq = 0
        self.dom_seq = 0
        self.css_seq = 0
        self.latest_html_hash = ""
        self.latest_css_hash = ""
        self.latest_meta_key = ""
        self.latest_dom_bytes: bytes | None = None
        self.latest_css_bytes: bytes = b""
        self.latest_snapshot_dict: dict | None = None
        self.latest_snapshot_bytes: bytes | None = None
        self.last_activity = time.monotonic()
        self.lock = threading.Lock()
        self.ws_clients: list[tuple[socket.socket, threading.Lock]] = []

    def touch_activity(self) -> None:
        # record time.monotonic() into self.last_activity under self.lock

    def register_ws_client(self, sock: socket.socket) -> threading.Lock:
        # create per-client threading.Lock, append (sock, client_lock) to self.ws_clients under self.lock, return client_lock

    def unregister_ws_client(self, sock: socket.socket) -> None:
        # remove matching (sock, _) entry from self.ws_clients under self.lock

    def send_ws_frame(
        self, sock: socket.socket, client_lock: threading.Lock, frame: bytes
    ) -> bool:
        # acquire client_lock, temporarily set WS_SEND_TIMEOUT_SECONDS timeout, sendall(frame), restore blocking mode
        # return True on success or False on OSError

    def _broadcast_text(self, text: str) -> None:
        # encode text frame once via Rfc6455Frame.encode_frame(..., opcode=0x1, mask=False)
        # snapshot list(self.ws_clients) under self.lock
        for client, client_lock in list(self.ws_clients):
            # call self.send_ws_frame(client, client_lock, frame)
            # collect failed sockets in broken list
        # remove and close any broken sockets under self.lock

    def update_snapshot(self, raw_json: str) -> None:
        # parse raw_json; ignore non-dict or payloads missing "bodyHtml"
        # extract htmlHash, cssHash, cssUnchanged, framework, hasHmr, url, bodyClass, htmlAttrs, viewport
        # under self.lock:
            # compute meta_key from (url, bodyClass, viewport, htmlAttrs)
            # check dom_changed (htmlHash != latest_html_hash or meta_key != latest_meta_key or latest_dom_bytes is None)
            # check css_changed (not cssUnchanged and cssHash != latest_css_hash, or latest_css_bytes is empty when "css" provided)
            # if neither dom_changed nor css_changed -> return early without bumping seq or waking OpenIDEA
            # if css_changed: update latest_css_bytes (UTF-8), latest_css_hash, increment css_seq
            # if dom_changed: update latest_html_hash, latest_meta_key, increment dom_seq
            # store latest_dom_bytes (JSON without "css", carrying domSeq/cssSeq) and clear cached latest_snapshot_bytes for lazy full assembly
            # store latest_snapshot_dict (without copying css string unnecessarily)
            # increment seq, update framework/has_hmr/app_url/connected/last_error/last_activity
            # build <256B wakeup JSON with type:"snapshot", seq, domSeq, cssSeq, framework, hasHmr, url
        # broadcast wakeup outside self.lock

    def get_full_snapshot_bytes(self) -> bytes | None:
        # under self.lock:
            # if latest_snapshot_dict is None -> return None
            # if latest_snapshot_bytes is None -> assemble full JSON combining latest_snapshot_dict + latest_css_bytes decoded and cache it
            # return latest_snapshot_bytes

    def broadcast_status(self, event_type: str, message: str = "") -> None:
        # build status JSON with type, seq, domSeq, cssSeq, framework, hasHmr, connected, error under self.lock
        # call self._broadcast_text(payload)


class CdpClient:
    def __init__(self, ws_url: str, state: ConnectorState):
        self.ws_url = ws_url
        self.state = state
        self.sock: socket.socket | None = None
        self._prefill = bytearray()
        self.send_lock = threading.Lock()
        self.next_id = 1
        self.stop_event = threading.Event()
        self.reader_thread: threading.Thread | None = None

    # <~>
    # Connects to Chromium CDP with TCP_NODELAY and buffered 4 KiB handshake reads,
    # preserving any trailing WebSocket frame bytes in self._prefill.
    # <~>
    def connect(self) -> None:
        # parse self.ws_url into host, port, path (with query)
        # connect TCP socket with 5.0s timeout and enable TCP_NODELAY
        # send RFC 6455 HTTP/1.1 Upgrade request without an Origin header
        # read 4096-byte chunks until b"\r\n\r\n" appears (cap headers at 16384 bytes)
        # verify " 101 " status line; store any bytes after b"\r\n\r\n" into self._prefill
        # set socket timeout to None, save self.sock, start daemon _read_loop thread
        # send Page.enable, Runtime.enable, Runtime.addBinding("__oiPushSnapshot"),
        # Page.addScriptToEvaluateOnNewDocument(UNIVERSAL_OBSERVER_JS), and initial evaluate_js(UNIVERSAL_OBSERVER_JS)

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

    # <~>
    # Reads complete reassembled CDP WebSocket messages and avoids re-sending the entire
    # 14 KiB observer script on Page.loadEventFired unless the document missed new-doc init.
    # <~>
    def _read_loop(self) -> None:
        while not self.stop_event.is_set():
            sock = self.sock
            if sock is None:
                break
            # read complete message via Rfc6455Frame.read_message(sock, self._prefill)
            # break on None or close opcode 0x8; answer ping opcode 0x9 with masked pong 0xA under self.send_lock
            # on text opcode 0x1: decode UTF-8 and json.loads
                # if method == "Runtime.bindingCalled" and params.name == "__oiPushSnapshot"
                    # call self.state.update_snapshot(params.payload)
                # elif method == "Page.loadEventFired"
                    # only inject UNIVERSAL_OBSERVER_JS if window.__oiDivInspectorObserverInit is falsy (tiny check avoids resending 14 KiB when addScriptToEvaluateOnNewDocument already ran)
                    # otherwise trigger a lightweight capture if none has arrived yet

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


# <~>
# Queries Chromium's /json/list directly over http.client.HTTPConnection so Windows
# startup never pays urllib.request's per-call registry proxy lookup overhead.
# <~>
def _query_cdp_page_ws_url(port: int, app_url: str, timeout_s: float) -> str | None:
    # open http.client.HTTPConnection("127.0.0.1", port, timeout=timeout_s)
    # GET /json/list, read body, close connection in finally, parse JSON targets list
    # return webSocketDebuggerUrl of page matching app_url prefix, falling back to first page target or None


# <~>
# Assigns the spawned headless browser on Windows to a Win32 Job Object configured with
# JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE so abrupt termination of Python kills the entire
# Edge/Chrome process tree automatically.
# <~>
def _attach_win32_kill_job(proc: subprocess.Popen) -> int | None:
    # if os.name != "nt" -> return None
    # call kernel32.CreateJobObjectW, configure JOBOBJECT_EXTENDED_LIMIT_INFORMATION with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000)
    # call kernel32.SetInformationJobObject (JobObjectExtendedLimitInformation = 9) and AssignProcessToJobObject(job, proc._handle)
    # return job handle (or close and return None on failure so launch still succeeds)


def _close_win32_job(job_handle: int | None) -> None:
    # if os.name == "nt" and job_handle -> call kernel32.CloseHandle(job_handle) safely


def _is_pid_alive(pid: int) -> bool:
    # if pid <= 0 -> return True
    # on Windows: OpenProcess(SYNCHRONIZE=0x00100000, False, pid) + WaitForSingleObject(h, 0) == WAIT_TIMEOUT (0x102), closing handle
    # on POSIX: os.kill(pid, 0) returning False on ProcessLookupError


def _is_loopback_http_url(raw_url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(raw_url.strip())
    except ValueError:
        return False
    if parsed.scheme != "http":
        return False
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


# <~>
# Launches or attaches to Chromium/Edge using a persistent reusable profile directory,
# fast-start headless flags (without --remote-allow-origins=*), fast backoff polling,
# and Win32 Job Object teardown protection.
# <~>
class BrowserSession:
    def __init__(self, app_url: str, cdp_attach_port: int, state: ConnectorState):
        self.app_url = app_url
        self.cdp_attach_port = cdp_attach_port
        self.state = state
        self.proc: subprocess.Popen | None = None
        self.profile_dir: Path | None = None
        self.ephemeral_profile = False
        self.win32_job: int | None = None
        self.cdp: CdpClient | None = None

    def start(self) -> None:
        # if self.cdp_attach_port > 0
            # query _query_cdp_page_ws_url with timeout_s=2.0; raise RuntimeError if absent
            # mark state.attached = True, state.cdp_port, state.browser_name = "attached"
        # else
            # find browser binary via find_browser_binary(); raise RuntimeError if missing
            # pick free port via pick_free_port()
            # use persistent profile Path(tempfile.gettempdir()) / PERSISTENT_PROFILE_DIR_NAME (create if missing)
            # build headless cmd with --headless=new, --remote-debugging-port={port}, --no-first-run,
            # --no-default-browser-check, --disable-gpu, --disable-extensions, --disable-background-networking,
            # --disable-sync, --disable-component-update, --disable-default-apps,
            # --disable-features=Translate,BackForwardCache,OptimizationHints,
            # --metrics-recording-only, --no-pings, --window-size=1280,800, --user-data-dir={profile_dir}, self.app_url
            # omit --remote-allow-origins=* so external browser tabs cannot attach to headless CDP
            # spawn subprocess.Popen with stdin/stdout/stderr=DEVNULL and attach _attach_win32_kill_job(self.proc)
            # poll _query_cdp_page_ws_url up to 6.0s starting at 25ms sleep and stepping up to 75ms
            # if browser exits immediately on persistent profile lock, retry once with a fresh mkdtemp profile (ephemeral_profile = True)
            # on timeout call self.stop() and raise RuntimeError
            # record state.attached = False, state.cdp_port, state.browser_name

        self.cdp = CdpClient(ws_url, self.state)
        self.cdp.connect()

    def stop(self) -> None:
        # close self.cdp if active
        # terminate/wait/kill self.proc if running
        # close self.win32_job via _close_win32_job
        # only rmtree self.profile_dir when self.ephemeral_profile is True (keep persistent profile warm)


# <~>
# Serves authenticated HTTP/1.1 (keep-alive + TCP_NODELAY + buffered rfile) control
# endpoints including split DOM/CSS snapshot routes and authenticated WebSocket wakeups.
# <~>
class ControlHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    state: ConnectorState
    session: BrowserSession

    def setup(self) -> None:
        super().setup()
        # enable TCP_NODELAY on self.connection so headers + body flush without Nagle/Delayed-ACK stalls

    def _is_authorized(self) -> bool:
        # compare self.headers.get("X-OI-Token", "") against self.state.token via secrets.compare_digest

    def _send_json(self, status: int, body: bytes, extra_headers: list[tuple[str, str]] | None = None) -> None:
        # send HTTP/1.1 response with Content-Type application/json, Content-Length, Cache-Control: no-store, Connection: keep-alive, and extra_headers
        # write body in a single wfile.write(body) call

    def _send_text(self, status: int, text: str, extra_headers: list[tuple[str, str]] | None = None) -> None:
        # encode UTF-8 and send HTTP/1.1 text/plain response with Content-Length and Connection: keep-alive

    def _send_empty(self, status: int, close: bool = False) -> None:
        # send HTTP/1.1 response with Content-Length: 0 and Connection: close if close else keep-alive

    def do_GET(self) -> None:
        # verify _is_authorized(); on failure send 403 and return
        # call self.state.touch_activity()
        # parse path and query params via urllib.parse.urlsplit + parse_qs
        # if path == "/health": return JSON status with ok, appUrl, framework, hasHmr, connected, seq, domSeq, cssSeq, cdpPort, attached, error
        # if path == "/snapshot":
            # if excludeCss=1 in query -> serve latest_dom_bytes (or 204 if None)
            # else -> serve state.get_full_snapshot_bytes() (or 204 if None)
        # if path == "/snapshot/css":
            # serve latest_css_bytes as text/css with X-OI-Css-Seq and X-OI-Css-Hash headers (or 204 if css_seq == 0)
        # if path == "/ws": call self._handle_ws_upgrade()
        # otherwise send 404

    def do_POST(self) -> None:
        # verify _is_authorized(); on failure send 403 and return
        # call self.state.touch_activity()
        # parse Content-Length (0..MAX_BODY_BYTES); if length > 0 require Content-Type starting with "application/json" (415 otherwise)
        # read and parse JSON dict body when length > 0
        # if path == "/cursor":
            # evaluate window.__oiApplyCursor(json) on session.cdp; send 204
        # if path == "/reload":
            # extract filePath and basename; read has_hmr under state.lock
            # if has_hmr is True -> skip forced reload and skip __oiHotReloadCss so native Vite/Next/Webpack HMR handles edits cleanly
            # elif filePath ends with ".css" -> evaluate window.__oiHotReloadCss(basename_json)
            # else -> call cdp.reload_page()
            # send 204
        # if path == "/navigate":
            # validate loopback HTTP url; update state.app_url and reset cached hashes/seq state so next page pushes cleanly
            # call cdp.navigate(target_url); send 204
        # if path == "/shutdown":
            # send 204 with close=True and start daemon server.shutdown thread
        # otherwise send 404

    def _handle_ws_upgrade(self) -> None:
        # validate Sec-WebSocket-Key header; send 101 Switching Protocols response and set self.close_connection = True
        # drain any already-buffered bytes from self.rfile.peek() (if available) into prefill bytearray so buffered HTTP reads never lose initial WS frames
        # register (self.connection, client_lock) via self.state.register_ws_client(self.connection)
        # if latest_dom_bytes is already present, send initial snapshot wakeup (with seq, domSeq, cssSeq) via state.send_ws_frame
        # loop Rfc6455Frame.read_message(self.connection, prefill)
            # on None or close 0x8 -> send close frame via state.send_ws_frame and break
            # on ping 0x9 -> send pong 0xA via state.send_ws_frame
            # touch state activity on incoming frames
        # in finally: call self.state.unregister_ws_client(self.connection)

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


# <~>
# Monitors parent process liveness and idle client inactivity so orphaned connector
# instances shut down automatically even if OpenIDEA exits without calling /shutdown.
# <~>
def start_lifecycle_watchdog(
    server: http.server.HTTPServer, state: ConnectorState, parent_pid: int, stop_event: threading.Event
) -> None:
    # start daemon thread polling every 5.0s until stop_event is set
        # if parent_pid > 0 and not _is_pid_alive(parent_pid) -> call server.shutdown() and return
        # under state.lock check len(state.ws_clients) == 0 and (time.monotonic() - state.last_activity) >= IDLE_SHUTDOWN_SECONDS
            # if idle past threshold -> call server.shutdown() and return


def main() -> int:
    args = parse_args()
    token = secrets.token_urlsafe(24)
    state = ConnectorState(args.app_url, args.framework, token)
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
        "token": token,
    }
    sys.stdout.write(json.dumps(handshake, separators=(",", ":")) + "\n")
    sys.stdout.flush()

    install_shutdown_signals(server)
    watchdog_stop = threading.Event()
    start_lifecycle_watchdog(server, state, os.getppid(), watchdog_stop)
    try:
        server.serve_forever()
    finally:
        watchdog_stop.set()
        session.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
