#!/usr/bin/env python3

import argparse
import base64
import collections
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
SESSION_DISCOVERY_FILENAME = "oi-div-inspector-session.json"
DEBUG_CONSOLE_MAX = 200
DEBUG_EXCEPTIONS_MAX = 100
DEBUG_NETWORK_MAX = 150
DEBUG_BRIDGE_EVENTS_MAX = 200
DEBUG_CDP_RPC_TIMEOUT_SECONDS = 3.0
DEBUG_EVAL_MAX_BYTES = 256 * 1024
DEBUG_NODES_DEFAULT_LIMIT = 40
DEBUG_NODES_MAX_LIMIT = 150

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
  var lastSheetCount = -1;
  var lastAdoptedCount = -1;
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

  function detectFramework(forceRefresh) {
    if (!forceRefresh && cachedFramework) {
      return cachedFramework;
    }
    var vite = hasViteClient();
    var webpack = hasWebpackHmr();
    var detected;
    if (window.__NEXT_DATA__ || document.getElementById("__next")) {
      detected = { framework: "next", hasHmr: true };
    } else if (window.__NUXT__ || window.__VUE__ || document.querySelector("[data-v-app]")) {
      detected = { framework: "vue", hasHmr: vite || webpack };
    } else if (hasAnySvelteMeta()) {
      detected = { framework: "svelte", hasHmr: vite || webpack };
    } else if (window.ng || document.querySelector("[ng-version]")) {
      detected = { framework: "angular", hasHmr: vite || webpack };
    } else if (document.querySelector("astro-island")) {
      detected = { framework: "astro", hasHmr: vite };
    } else if (
      window.__REACT_DEVTOOLS_GLOBAL_HOOK__ ||
      window.$RefreshReg$ ||
      hasAnyReactFiber()
    ) {
      detected = {
        framework: vite ? "react-vite" : "react",
        hasHmr: Boolean(vite || webpack || window.$RefreshReg$)
      };
    } else if (vite) {
      detected = { framework: "vite", hasHmr: true };
    } else {
      detected = { framework: "vanilla", hasHmr: webpack };
    }
    cachedFramework = detected;
    return detected;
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

    var fiber = null;
    if (cachedReactFiberKey) {
      fiber = el[cachedReactFiberKey] || null;
    } else {
      var fw = cachedFramework ? cachedFramework.framework : "unknown";
      if (
        fw === "react" ||
        fw === "react-vite" ||
        fw === "next" ||
        fw === "unknown"
      ) {
        try {
          var keys = Object.keys(el);
          for (var i = 0; i < keys.length; i += 1) {
            if (
              keys[i].indexOf("__reactFiber$") === 0 ||
              keys[i].indexOf("__reactInternalInstance$") === 0
            ) {
              cachedReactFiberKey = keys[i];
              fiber = el[cachedReactFiberKey];
              break;
            }
          }
        } catch (_err) {}
      }
    }

    for (var hops = 0; fiber && hops < 8; hops += 1) {
      if (fiber._debugSource && fiber._debugSource.fileName) {
        return normalizeSourceHint(fiber._debugSource.fileName, fiber._debugSource.lineNumber);
      }
      if (fiber._debugStack && typeof fiber._debugStack.stack === "string") {
        var stackLines = fiber._debugStack.stack.split("\n");
        for (var s = 0; s < stackLines.length; s += 1) {
          var lineText = stackLines[s];
          if (!lineText || lineText.indexOf("node_modules") !== -1) {
            continue;
          }
          var m = lineText.match(/(?:\(|at\s+|@)([^\s()@]+?):(\d+)(?::\d+)?\)?\s*$/);
          if (m && m[1]) {
            var rawPath = m[1]
              .split("?")[0]
              .split("#")[0]
              .replace(/^https?:\/\/[^/]+/i, "")
              .replace(/^\/@fs\//, "");
            if (rawPath && rawPath.indexOf("node_modules") === -1) {
              var hint = normalizeSourceHint(rawPath, parseInt(m[2], 10));
              if (hint) {
                return hint;
              }
            }
          }
        }
      }
      fiber = fiber.return;
    }

    if (el.__svelte_meta && el.__svelte_meta.loc && el.__svelte_meta.loc.file) {
      var svelteLine =
        typeof el.__svelte_meta.loc.line === "number" ? el.__svelte_meta.loc.line + 1 : null;
      return normalizeSourceHint(el.__svelte_meta.loc.file, svelteLine);
    }

    if (
      el.__vueParentComponent &&
      el.__vueParentComponent.type &&
      el.__vueParentComponent.type.__file
    ) {
      return normalizeSourceHint(el.__vueParentComponent.type.__file, null);
    }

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

  // 32-bit FNV-1a digest over UTF-16 code units for fast snapshot deduplication.
  function hashFnv1a(text) {
    var h = 0x811c9dc5;
    for (var i = 0; i < text.length; i += 1) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
    return text.length + ":" + (h >>> 0).toString(16);
  }

  function rewriteCssUrls(cssText, baseUrl) {
    if (!cssText || !baseUrl || !/url\s*\(/i.test(cssText)) {
      return cssText;
    }
    return cssText.replace(/url\(\s*(['"]?)([^'")]+)\1\s*\)/gi, function (match, _quote, raw) {
      var trimmed = (raw || "").trim();
      if (!trimmed || /^(?:data:|blob:|https?:|\/\/|#)/i.test(trimmed)) {
        return match;
      }
      try {
        var resolved = new URL(trimmed, baseUrl).href;
        return 'url("' + resolved + '")';
      } catch (_err) {
        return match;
      }
    });
  }

  function collectCssIfNeeded() {
    var sheets = document.styleSheets || [];
    var adopted = document.adoptedStyleSheets || [];
    if (
      !cssDirty &&
      sheets.length === lastSheetCount &&
      adopted.length === lastAdoptedCount &&
      cachedCssHash !== ""
    ) {
      return { css: cachedCssText, hash: cachedCssHash };
    }

    var chunks = [];
    var fallbackBase = window.location.href;
    for (var i = 0; i < sheets.length; i += 1) {
      var sheet = sheets[i];
      if (
        sheet.ownerNode &&
        sheet.ownerNode.hasAttribute &&
        sheet.ownerNode.hasAttribute("data-oi-bridge")
      ) {
        continue;
      }
      try {
        var rules = sheet.cssRules;
        if (!rules) {
          continue;
        }
        var sheetParts = [];
        for (var j = 0; j < rules.length; j += 1) {
          sheetParts.push(rules[j].cssText);
        }
        var sheetText = sheetParts.join("\n");
        if (sheetText) {
          chunks.push(rewriteCssUrls(sheetText, sheet.href || fallbackBase));
        }
      } catch (_err) {}
    }

    for (var a = 0; a < adopted.length; a += 1) {
      try {
        var aRules = adopted[a].cssRules;
        if (!aRules) {
          continue;
        }
        var aParts = [];
        for (var k = 0; k < aRules.length; k += 1) {
          aParts.push(aRules[k].cssText);
        }
        var aText = aParts.join("\n");
        if (aText) {
          chunks.push(rewriteCssUrls(aText, fallbackBase));
        }
      } catch (_err) {}
    }

    cachedCssText = chunks.join("\n");
    cachedCssHash = hashFnv1a(cachedCssText);
    lastSheetCount = sheets.length;
    lastAdoptedCount = adopted.length;
    cssDirty = false;
    return { css: cachedCssText, hash: cachedCssHash };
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

  function pushSnapshot(forceFull) {
    if (typeof window.__oiPushSnapshot !== "function") {
      return;
    }

    var detected = detectFramework(Boolean(forceFull));
    var htmlAttrs = collectHtmlAttrs();
    var bodyClass = document.body ? document.body.className || "" : "";
    var url = window.location.href;
    var viewport = {
      width: window.innerWidth || 1280,
      height: window.innerHeight || 800
    };
    var bodyHtml = cloneAndAnnotateBody();
    var htmlHash = hashFnv1a(bodyHtml);
    var metaKey =
      url +
      "|" +
      bodyClass +
      "|" +
      viewport.width +
      "x" +
      viewport.height +
      "|" +
      JSON.stringify(htmlAttrs);
    var cssResult = collectCssIfNeeded();

    if (
      !forceFull &&
      htmlHash === lastPushedHtmlHash &&
      cssResult.hash === lastPushedCssHash &&
      metaKey === lastPushedMetaKey
    ) {
      return;
    }

    var cssChanged = Boolean(forceFull) || cssResult.hash !== lastPushedCssHash;
    var payload = {
      version: 2,
      url: url,
      capturedAt: Date.now(),
      framework: detected.framework,
      hasHmr: detected.hasHmr,
      viewport: viewport,
      htmlAttrs: htmlAttrs,
      bodyClass: bodyClass,
      bodyHtml: bodyHtml,
      htmlHash: htmlHash,
      cssHash: cssResult.hash,
      cssUnchanged: !cssChanged
    };
    if (cssChanged) {
      payload.css = cssResult.css;
    }

    lastPushedHtmlHash = htmlHash;
    lastPushedCssHash = cssResult.hash;
    lastPushedMetaKey = metaKey;
    try {
      window.__oiPushSnapshot(JSON.stringify(payload));
    } catch (_err) {}
  }

  function flushCapture() {
    if (captureTimer !== null) {
      clearTimeout(captureTimer);
      captureTimer = null;
    }
    if (maxWaitTimer !== null) {
      clearTimeout(maxWaitTimer);
      maxWaitTimer = null;
    }
    pushSnapshot(false);
  }

  function scheduleCapture(delayMs) {
    var wait = typeof delayMs === "number" ? delayMs : 50;
    if (captureTimer !== null) {
      clearTimeout(captureTimer);
    }
    captureTimer = setTimeout(flushCapture, wait);
    // Bound trailing debounce so continuous animations/streaming cannot starve capture.
    if (maxWaitTimer === null) {
      maxWaitTimer = setTimeout(flushCapture, 180);
    }
  }

  window.__oiTriggerCapture = function (forceFull) {
    pushSnapshot(Boolean(forceFull));
  };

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

  function isStyleMutationTarget(node) {
    var cur = node;
    while (cur && cur.nodeType !== 9) {
      if (cur.nodeType === 1) {
        var tag = cur.tagName;
        if (tag === "STYLE" || tag === "LINK" || tag === "HEAD") {
          return true;
        }
      }
      cur = cur.parentNode;
    }
    return false;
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
        if (!cssDirty) {
          if (isStyleMutationTarget(mut.target)) {
            cssDirty = true;
          } else {
            var lists = [mut.addedNodes, mut.removedNodes];
            for (var l = 0; l < lists.length && !cssDirty; l += 1) {
              var list = lists[l];
              if (!list) {
                continue;
              }
              for (var n = 0; n < list.length; n += 1) {
                var item = list[n];
                if (
                  item &&
                  item.nodeType === 1 &&
                  (item.tagName === "STYLE" || item.tagName === "LINK")
                ) {
                  cssDirty = true;
                  break;
                }
              }
            }
          }
        }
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

  window.__oiApplyCursor = function (payload) {
    if (!payload || typeof payload !== "object") {
      return;
    }
    var fileName = String(payload.fileName || "").toLowerCase();
    if (fileName.slice(-4) === ".css" && typeof payload.liveCssOverride === "string") {
      if (payload.liveCssOverride !== lastLiveCssOverride) {
        var liveStyle = document.querySelector('style[data-oi-bridge="live-css"]');
        if (!liveStyle) {
          liveStyle = document.createElement("style");
          liveStyle.setAttribute("data-oi-bridge", "live-css");
          (document.head || document.documentElement).appendChild(liveStyle);
        }
        liveStyle.textContent = payload.liveCssOverride;
        lastLiveCssOverride = payload.liveCssOverride;
      }
    }

    var selectors = Array.isArray(payload.focusSelectors) ? payload.focusSelectors : [];
    if (selectors.length === 0) {
      updateBrowserOverlay(null, "");
      return;
    }

    var target = null;
    for (var i = 0; i < selectors.length && !target; i += 1) {
      var sel = String(selectors[i] || "").trim();
      if (!sel) {
        continue;
      }
      try {
        var matches = document.querySelectorAll(sel);
        for (var j = 0; j < matches.length; j += 1) {
          if (!isBridgeNode(matches[j])) {
            target = matches[j];
            break;
          }
        }
      } catch (_err) {}
    }
    updateBrowserOverlay(target, payload.activeTagSummary || "");
  };

  window.__oiHotReloadCss = function (savedFileName) {
    var liveStyle = document.querySelector('style[data-oi-bridge="live-css"]');
    if (liveStyle && liveStyle.parentNode) {
      liveStyle.parentNode.removeChild(liveStyle);
    }
    lastLiveCssOverride = "";
    cssDirty = true;

    var allLinks = Array.prototype.slice.call(
      document.querySelectorAll('link[rel="stylesheet"]')
    );
    var needle = String(savedFileName || "").trim().toLowerCase();
    var targets = [];
    if (needle) {
      for (var i = 0; i < allLinks.length; i += 1) {
        var rawHref = allLinks[i].getAttribute("href") || "";
        if (!rawHref) {
          continue;
        }
        try {
          var pathname = new URL(rawHref, window.location.href).pathname.toLowerCase();
          if (
            pathname === "/" + needle ||
            pathname.slice(-(needle.length + 1)) === "/" + needle ||
            pathname === needle
          ) {
            targets.push(allLinks[i]);
          }
        } catch (_err) {}
      }
    }
    if (targets.length === 0) {
      targets = allLinks;
    }
    if (targets.length === 0) {
      scheduleCapture(40);
      return;
    }

    var pending = targets.length;
    var finished = false;
    function onDone() {
      if (finished) {
        return;
      }
      pending -= 1;
      if (pending <= 0) {
        finished = true;
        clearTimeout(safetyTimer);
        cssDirty = true;
        scheduleCapture(30);
      }
    }
    var safetyTimer = setTimeout(function () {
      if (!finished) {
        finished = true;
        cssDirty = true;
        scheduleCapture(30);
      }
    }, 800);

    var ts = String(Date.now());
    for (var k = 0; k < targets.length; k += 1) {
      var link = targets[k];
      var href = link.getAttribute("href");
      if (!href) {
        onDone();
        continue;
      }
      try {
        var nextUrl = new URL(href, window.location.href);
        nextUrl.searchParams.set("_oi_ts", ts);
        link.addEventListener("load", onDone, { once: true });
        link.addEventListener("error", onDone, { once: true });
        link.setAttribute("href", nextUrl.toString());
      } catch (_err) {
        onDone();
      }
    }
  };
})();
"""


def _xor_mask(payload: bytes, mask_key: bytes) -> bytes:
    n = len(payload)
    if n == 0:
        return b""
    repeated = (mask_key * ((n + 3) // 4))[:n]
    return (
        int.from_bytes(payload, "big") ^ int.from_bytes(repeated, "big")
    ).to_bytes(n, "big")


def _recv_exact(
    sock: socket.socket, count: int, prefill: bytearray | None = None
) -> bytes | None:
    if count <= 0:
        return b""
    chunks: list[bytes] = []
    remaining = count
    if prefill:
        take = min(remaining, len(prefill))
        chunks.append(bytes(prefill[:take]))
        del prefill[:take]
        remaining -= take
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except OSError:
            return None
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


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
            return bytes(header) + _xor_mask(payload, mask_key)
        return bytes(header) + payload

    @staticmethod
    def read_frame(
        sock: socket.socket, prefill: bytearray | None = None
    ) -> tuple[bool, int, bytes] | None:
        hdr = _recv_exact(sock, 2, prefill)
        if hdr is None:
            return None
        b0, b1 = hdr[0], hdr[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            ext = _recv_exact(sock, 2, prefill)
            if ext is None:
                return None
            length = struct.unpack("!H", ext)[0]
        elif length == 127:
            ext = _recv_exact(sock, 8, prefill)
            if ext is None:
                return None
            length = struct.unpack("!Q", ext)[0]
        if length > MAX_WS_FRAME_BYTES:
            return None
        mask_key = b""
        if masked:
            key = _recv_exact(sock, 4, prefill)
            if key is None:
                return None
            mask_key = key
        payload = _recv_exact(sock, length, prefill)
        if payload is None:
            return None
        if masked:
            payload = _xor_mask(payload, mask_key)
        return (fin, opcode, payload)

    @staticmethod
    def read_message(
        sock: socket.socket, prefill: bytearray | None = None
    ) -> tuple[int, bytes] | None:
        fragments: list[bytes] = []
        initial_opcode: int | None = None
        total_len = 0
        while True:
            frame = Rfc6455Frame.read_frame(sock, prefill)
            if frame is None:
                return None
            fin, opcode, payload = frame
            if opcode >= 0x8:
                return (opcode, payload)
            if initial_opcode is None:
                if opcode not in (0x1, 0x2):
                    continue
                if fin:
                    return (opcode, payload)
                initial_opcode = opcode
                fragments.append(payload)
                total_len = len(payload)
            else:
                if opcode != 0x0:
                    return None
                total_len += len(payload)
                if total_len > MAX_WS_FRAME_BYTES:
                    return None
                fragments.append(payload)
                if fin:
                    return (initial_opcode, b"".join(fragments))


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
        # <~>
        # In-memory telemetry ring buffers and monotonic event counter for AI debug queries.
        # Populated by CdpClient events and ConnectorState lifecycle methods, then read by
        # ControlHandler GET /debug without growing unbounded in memory.
        # <~>
        # store server start monotonic timestamp and wall-clock ISO start time for uptime reporting
        # initialize monotonic telemetry event counter starting at 0
        # allocate bounded deque console_logs with maxlen DEBUG_CONSOLE_MAX
        # allocate bounded deque exceptions with maxlen DEBUG_EXCEPTIONS_MAX
        # allocate bounded deque network_issues with maxlen DEBUG_NETWORK_MAX
        # allocate bounded deque bridge_events with maxlen DEBUG_BRIDGE_EVENTS_MAX
        # allocate dict network_requests_by_id (bounded to 500 entries) to correlate request URL/method with loadingFailed or 4xx/5xx responses

    def record_bridge_event(self, kind: str, detail: dict | None = None) -> None:
        # <~>
        # Appends a timestamped internal connector event (snapshot, WS, CDP, navigation)
        # into bridge_events under state.lock so GET /debug can trace pipeline failures.
        # <~>
        # acquire state.lock
        # increment telemetry event counter and capture current wall-clock timestamp
        # append dict with id, ts, kind, and detail (default empty dict) to bridge_events
        pass

    def record_console_event(self, params: dict) -> None:
        # <~>
        # Normalizes a CDP Runtime.consoleAPICalled event into console_logs with
        # readable argument previews and source file:line:col stack frames.
        # <~>
        # extract level from params.type (default "log") and args list from params.args
        # format each arg using value, unserializableValue, or description (truncate combined text at 1000 chars)
        # extract up to 5 top callFrames from params.stackTrace.callFrames as list of {url, line, col, fn}
        # acquire state.lock, increment telemetry event counter, and append entry to console_logs
        pass

    def record_exception_event(self, params: dict) -> None:
        # <~>
        # Normalizes a CDP Runtime.exceptionThrown event into exceptions with message,
        # source location, and stack frames for source-code cross-referencing.
        # <~>
        # read exceptionDetails dict from params
        # extract text message from exceptionDetails.exception.description or exceptionDetails.text
        # extract url, lineNumber, columnNumber, and up to 8 callFrames from exceptionDetails.stackTrace
        # acquire state.lock, increment telemetry event counter, and append entry to exceptions
        pass

    def record_network_request(self, params: dict) -> None:
        # <~>
        # Caches outgoing request metadata by requestId so later loadingFailed or
        # 4xx/5xx responseReceived events include the URL, HTTP method, and initiator stack.
        # <~>
        # extract requestId, request.url, request.method, and initiator top frame (url, line)
        # if requestId is empty -> return early
        # acquire state.lock
        # if network_requests_by_id holds 500 or more entries, evict oldest key
        # store {url, method, initiator} under requestId
        pass

    def record_network_issue(self, kind: str, params: dict) -> None:
        # <~>
        # Records failed network loads and HTTP 4xx/5xx responses into network_issues
        # so AI tooling can spot broken assets, API errors, or CORS failures agnostically.
        # <~>
        # extract requestId from params and look up cached request metadata under state.lock
        # if kind is "response"
            # extract response.status, response.statusText, and response.url
            # if status is less than 400 -> return early without recording
        # else (kind is "failed")
            # extract errorText, canceled flag, and blockedReason from params
        # acquire state.lock, increment telemetry event counter, and append normalized issue dict to network_issues
        pass

    def get_debug_payload(self, since_id: int = 0, limit: int = 100) -> dict:
        # <~>
        # Builds a compact, website-agnostic JSON telemetry snapshot for GET /debug,
        # filtering ring buffers by since_id and summarizing source-mapped files in the DOM.
        # <~>
        # clamp limit to 1..=200
        # acquire state.lock and copy health fields (appUrl, framework, hasHmr, connected, seq, domSeq, cssSeq, cdpPort, attached, wsClientCount, uptimeSeconds, lastError)
        # filter console_logs, exceptions, network_issues, and bridge_events to entries with id > since_id, taking the most recent limit items of each
        # extract latest_dom_bytes size and latest_css_bytes size for payload telemetry
        # collect distinct data-oi-src file paths from latest_snapshot_dict.bodyHtml (if present) using a regex scan capped at 200 unique paths
        # return dict containing health, latestEventId, payloadBytes, console, exceptions, networkIssues, bridgeEvents, and sourceFiles
        return {}

    def touch_activity(self) -> None:
        with self.lock:
            self.last_activity = time.monotonic()

    def register_ws_client(self, sock: socket.socket) -> threading.Lock:
        client_lock = threading.Lock()
        with self.lock:
            self.ws_clients.append((sock, client_lock))
            self.last_activity = time.monotonic()
        return client_lock

    def unregister_ws_client(self, sock: socket.socket) -> None:
        with self.lock:
            self.ws_clients = [
                entry for entry in self.ws_clients if entry[0] is not sock
            ]

    def send_ws_frame(
        self, sock: socket.socket, client_lock: threading.Lock, frame: bytes
    ) -> bool:
        with client_lock:
            try:
                sock.settimeout(WS_SEND_TIMEOUT_SECONDS)
                sock.sendall(frame)
                sock.settimeout(None)
                return True
            except OSError:
                return False

    def _broadcast_text(self, text: str) -> None:
        frame = Rfc6455Frame.encode_frame(text.encode("utf-8"), opcode=0x1, mask=False)
        with self.lock:
            clients = list(self.ws_clients)
        broken: list[socket.socket] = []
        for client, client_lock in clients:
            if not self.send_ws_frame(client, client_lock, frame):
                broken.append(client)
        if broken:
            broken_set = set(broken)
            with self.lock:
                self.ws_clients = [
                    entry for entry in self.ws_clients if entry[0] not in broken_set
                ]
            for sock in broken:
                try:
                    sock.close()
                except OSError:
                    pass

    def update_snapshot(self, raw_json: str) -> None:
        try:
            data = json.loads(raw_json)
        except (ValueError, TypeError):
            return
        if not isinstance(data, dict) or "bodyHtml" not in data:
            return

        html_hash = str(data.get("htmlHash") or "")
        css_hash = str(data.get("cssHash") or "")
        css_unchanged = bool(data.get("cssUnchanged", False))
        framework = str(data.get("framework") or "")
        has_hmr = bool(data.get("hasHmr", False))
        url = str(data.get("url") or "")
        body_class = str(data.get("bodyClass") or "")
        html_attrs = data.get("htmlAttrs") if isinstance(data.get("htmlAttrs"), list) else []
        viewport = data.get("viewport")
        css_value = data.pop("css", None)
        has_css_field = isinstance(css_value, str)

        meta_key = json.dumps(
            [url, body_class, viewport, html_attrs],
            separators=(",", ":"),
            sort_keys=True,
        )

        with self.lock:
            dom_changed = (
                self.latest_dom_bytes is None
                or html_hash != self.latest_html_hash
                or meta_key != self.latest_meta_key
            )
            css_changed = (
                not css_unchanged
                and has_css_field
                and (css_hash != self.latest_css_hash or self.css_seq == 0)
            ) or (has_css_field and not self.latest_css_bytes and bool(css_value))

            if not dom_changed and not css_changed:
                self.last_activity = time.monotonic()
                return

            if css_changed:
                self.latest_css_bytes = (css_value or "").encode("utf-8")
                self.latest_css_hash = css_hash
                self.css_seq += 1

            if dom_changed:
                self.latest_html_hash = html_hash
                self.latest_meta_key = meta_key
                self.dom_seq += 1

            data["domSeq"] = self.dom_seq
            data["cssSeq"] = self.css_seq
            self.latest_snapshot_dict = data
            self.latest_dom_bytes = json.dumps(data, separators=(",", ":")).encode("utf-8")
            self.latest_snapshot_bytes = None

            self.seq += 1
            if framework:
                self.framework = framework
            self.has_hmr = has_hmr
            if url:
                self.app_url = url
            self.connected = True
            self.last_error = None
            self.last_activity = time.monotonic()

            wakeup = json.dumps(
                {
                    "type": "snapshot",
                    "seq": self.seq,
                    "domSeq": self.dom_seq,
                    "cssSeq": self.css_seq,
                    "framework": self.framework,
                    "hasHmr": self.has_hmr,
                    "url": self.app_url,
                },
                separators=(",", ":"),
            )

        self._broadcast_text(wakeup)

    def get_full_snapshot_bytes(self) -> bytes | None:
        with self.lock:
            if self.latest_snapshot_dict is None:
                return None
            if self.latest_snapshot_bytes is None:
                full_dict = dict(self.latest_snapshot_dict)
                full_dict["css"] = self.latest_css_bytes.decode("utf-8", errors="replace")
                self.latest_snapshot_bytes = json.dumps(
                    full_dict, separators=(",", ":")
                ).encode("utf-8")
            return self.latest_snapshot_bytes

    def broadcast_status(self, event_type: str, message: str = "") -> None:
        with self.lock:
            payload = json.dumps(
                {
                    "type": event_type,
                    "seq": self.seq,
                    "domSeq": self.dom_seq,
                    "cssSeq": self.css_seq,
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
        self._prefill = bytearray()
        self.send_lock = threading.Lock()
        self.next_id = 1
        self._init_check_ids: set[int] = set()
        self._pending_rpc_lock = threading.Lock()
        self._pending_rpc: dict[int, tuple[threading.Event, dict]] = {}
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
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(req.encode("ascii"))

            buf = bytearray()
            header_end = -1
            while header_end == -1:
                chunk = sock.recv(4096)
                if not chunk:
                    raise RuntimeError("CDP WebSocket handshake closed before completion")
                buf.extend(chunk)
                header_end = buf.find(b"\r\n\r\n")
                if header_end == -1 and len(buf) > 16384:
                    raise RuntimeError("CDP WebSocket handshake headers exceeded 16 KiB")

            header_bytes = bytes(buf[:header_end])
            trailing = buf[header_end + 4 :]
            first_line = header_bytes.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
            if " 101 " not in first_line:
                raise RuntimeError(f"CDP WebSocket upgrade failed: {first_line}")

            self._prefill = bytearray(trailing)
            sock.settimeout(None)
            self.sock = sock
        except Exception:
            try:
                sock.close()
            except OSError:
                pass
            raise

        self.reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.reader_thread.start()

        self.send_command("Page.enable")
        self.send_command("Runtime.enable")
        self.send_command("Network.enable")
        self.send_command("Runtime.addBinding", {"name": "__oiPushSnapshot"})
        self.send_command(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": UNIVERSAL_OBSERVER_JS},
        )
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

    def call_command(
        self,
        method: str,
        params: dict | None = None,
        timeout_s: float = DEBUG_CDP_RPC_TIMEOUT_SECONDS,
    ) -> dict | None:
        # <~>
        # Sends a CDP command and blocks until _read_loop delivers its matching response id
        # or timeout_s expires. Used by /debug/nodes and /debug/eval for on-demand live inspection.
        # <~>
        # create a threading.Event and empty response container dict
        # acquire _pending_rpc_lock and allocate/send command via send_command (registering pending entry before socket send or under lock so fast replies are never missed)
        # if command id is 0 (socket closed) -> return None
        # wait on the event for timeout_s seconds
        # remove cmd_id from _pending_rpc under _pending_rpc_lock
        # if event was not set before timeout -> return {"error": {"message": "CDP command timed out"}}
        # return the populated response dict (contains "result" or "error")
        return None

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
            msg_frame = Rfc6455Frame.read_message(sock, self._prefill)
            if msg_frame is None:
                break
            opcode, payload = msg_frame
            if opcode == 0x8:
                break
            if opcode == 0x9:
                pong = Rfc6455Frame.encode_frame(payload, opcode=0xA, mask=True)
                with self.send_lock:
                    if self.sock is not None:
                        try:
                            self.sock.sendall(pong)
                        except OSError:
                            break
                continue
            if opcode != 0x1:
                continue

            try:
                msg = json.loads(payload.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue

            msg_id = msg.get("id")
            # <~>
            # Resolves any synchronous call_command waiter matching msg_id before falling
            # through to the existing _init_check_ids and CDP event handlers.
            # <~>
            # if msg_id is an int
                # look up and pop msg_id from _pending_rpc under _pending_rpc_lock
                # if a waiter entry was found
                    # copy msg into waiter's response container and set its threading.Event
                    # continue read loop

            if isinstance(msg_id, int) and msg_id in self._init_check_ids:
                self._init_check_ids.discard(msg_id)
                result = msg.get("result")
                inner = result.get("result") if isinstance(result, dict) else None
                already_init = bool(inner.get("value")) if isinstance(inner, dict) else False
                if not already_init:
                    self.evaluate_js(UNIVERSAL_OBSERVER_JS)
                else:
                    with self.state.lock:
                        has_any = self.state.seq > 0
                    if not has_any:
                        self.evaluate_js(
                            "window.__oiTriggerCapture && window.__oiTriggerCapture(false)"
                        )
                continue

            method = msg.get("method")
            params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            if method == "Runtime.bindingCalled" and params.get("name") == "__oiPushSnapshot":
                self.state.update_snapshot(str(params.get("payload") or ""))
            elif method == "Page.loadEventFired":
                # Probe init flag before re-sending the 14 KiB observer script.
                cmd_id = self.send_command(
                    "Runtime.evaluate",
                    {
                        "expression": "Boolean(window.__oiDivInspectorObserverInit)",
                        "returnByValue": True,
                        "silent": True,
                    },
                )
                if cmd_id > 0:
                    self._init_check_ids.add(cmd_id)
            # <~>
            # Routes CDP console, exception, and network events into ConnectorState ring buffers
            # so GET /debug captures runtime failures while the target app runs.
            # <~>
            # if method is "Runtime.consoleAPICalled" -> call self.state.record_console_event(params)
            # if method is "Runtime.exceptionThrown" -> call self.state.record_exception_event(params)
            # if method is "Network.requestWillBeSent" -> call self.state.record_network_request(params)
            # if method is "Network.responseReceived" -> call self.state.record_network_issue("response", params)
            # if method is "Network.loadingFailed" -> call self.state.record_network_issue("failed", params)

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
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout_s)
    try:
        conn.request("GET", "/json/list")
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        body = resp.read()
    except (OSError, http.client.HTTPException):
        return None
    finally:
        try:
            conn.close()
        except OSError:
            pass

    try:
        targets = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    if not isinstance(targets, list):
        return None

    normalized_prefix = app_url.rstrip("/").lower()
    fallback_ws: str | None = None
    for target in targets:
        if not isinstance(target, dict) or target.get("type") != "page":
            continue
        ws_url = target.get("webSocketDebuggerUrl")
        if not isinstance(ws_url, str) or not ws_url:
            continue
        if fallback_ws is None:
            fallback_ws = ws_url
        target_url = str(target.get("url") or "").rstrip("/").lower()
        if normalized_prefix and target_url.startswith(normalized_prefix):
            return ws_url
    return fallback_ws


def _attach_win32_kill_job(proc: subprocess.Popen) -> int | None:
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.windll.kernel32

        class _IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        kernel32.SetInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        kernel32.SetInformationJobObject.restype = ctypes.c_int
        kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        kernel32.AssignProcessToJobObject.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000) terminates the browser tree if Python dies.
        info.BasicLimitInformation.LimitFlags = 0x2000
        ok = kernel32.SetInformationJobObject(
            job, 9, ctypes.byref(info), ctypes.sizeof(info)
        )
        if not ok:
            kernel32.CloseHandle(job)
            return None
        proc_handle = getattr(proc, "_handle", None)
        if not proc_handle or not kernel32.AssignProcessToJobObject(
            job, ctypes.c_void_p(int(proc_handle))
        ):
            kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def _close_win32_job(job_handle: int | None) -> None:
    if os.name == "nt" and job_handle:
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int
            kernel32.CloseHandle(ctypes.c_void_p(job_handle))
        except Exception:
            pass


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.argtypes = [
                ctypes.c_uint32,
                ctypes.c_int,
                ctypes.c_uint32,
            ]
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel32.WaitForSingleObject.restype = ctypes.c_uint32
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_int

            handle = kernel32.OpenProcess(0x00100000, 0, pid)
            if not handle:
                return False
            try:
                return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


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
        self.profile_dir: Path | None = None
        self.ephemeral_profile = False
        self.win32_job: int | None = None
        self.cdp: CdpClient | None = None

    def _spawn_headless(self, browser_bin: str, port: int, profile_dir: Path) -> None:
        cmd = [
            browser_bin,
            "--headless=new",
            f"--remote-debugging-port={port}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-gpu",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-component-update",
            "--disable-default-apps",
            "--disable-features=Translate,BackForwardCache,OptimizationHints",
            "--metrics-recording-only",
            "--no-pings",
            f"--window-size={DEFAULT_VIEWPORT_WIDTH},{DEFAULT_VIEWPORT_HEIGHT}",
            f"--user-data-dir={profile_dir}",
            self.app_url,
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.win32_job = _attach_win32_kill_job(self.proc)

    def start(self) -> None:
        ws_url: str | None = None
        if self.cdp_attach_port > 0:
            ws_url = _query_cdp_page_ws_url(self.cdp_attach_port, self.app_url, 2.0)
            if not ws_url:
                raise RuntimeError(
                    f"No Chromium/Edge page target found on CDP port {self.cdp_attach_port}."
                )
            with self.state.lock:
                self.state.attached = True
                self.state.cdp_port = self.cdp_attach_port
                self.state.browser_name = "attached"
        else:
            browser_bin = find_browser_binary()
            if not browser_bin:
                raise RuntimeError(
                    "No Chromium or Microsoft Edge binary found for Live Host mode."
                )
            port = pick_free_port()
            persistent_dir = Path(tempfile.gettempdir()) / PERSISTENT_PROFILE_DIR_NAME
            persistent_dir.mkdir(parents=True, exist_ok=True)
            self.profile_dir = persistent_dir
            self.ephemeral_profile = False

            self._spawn_headless(browser_bin, port, self.profile_dir)
            retried_ephemeral = False
            deadline = time.monotonic() + 6.0
            sleep_s = 0.025

            while time.monotonic() < deadline:
                ws_url = _query_cdp_page_ws_url(port, self.app_url, 0.25)
                if ws_url:
                    break
                if self.proc is not None and self.proc.poll() is not None:
                    if not retried_ephemeral:
                        retried_ephemeral = True
                        _close_win32_job(self.win32_job)
                        self.win32_job = None
                        self.proc = None
                        self.profile_dir = Path(
                            tempfile.mkdtemp(prefix="oi-div-inspector-ephemeral-")
                        )
                        self.ephemeral_profile = True
                        self._spawn_headless(browser_bin, port, self.profile_dir)
                        sleep_s = 0.025
                        continue
                    self.stop()
                    raise RuntimeError(
                        "Headless browser exited before opening its CDP debugging port."
                    )
                time.sleep(sleep_s)
                sleep_s = min(0.075, sleep_s + 0.01)

            if not ws_url:
                self.stop()
                raise RuntimeError(
                    "Timed out waiting for headless browser CDP port to become ready."
                )

            with self.state.lock:
                self.state.attached = False
                self.state.cdp_port = port
                self.state.browser_name = Path(browser_bin).name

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
                        self.proc.wait(timeout=2.0)
            except OSError:
                pass
            self.proc = None
        if self.win32_job is not None:
            _close_win32_job(self.win32_job)
            self.win32_job = None
        if self.ephemeral_profile and self.profile_dir is not None:
            shutil.rmtree(self.profile_dir, ignore_errors=True)
            self.profile_dir = None
            self.ephemeral_profile = False


class ControlHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    state: ConnectorState
    session: BrowserSession

    def setup(self) -> None:
        super().setup()
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    def _is_authorized(self) -> bool:
        provided = self.headers.get("X-OI-Token", "")
        return bool(provided) and secrets.compare_digest(provided, self.state.token)

    def _send_json(
        self, status: int, body: bytes, extra_headers: list[tuple[str, str]] | None = None
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_text(
        self, status: int, text: str, extra_headers: list[tuple[str, str]] | None = None
    ) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_empty(self, status: int, close: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close" if close else "keep-alive")
        self.end_headers()
        if close:
            self.close_connection = True

    def do_GET(self) -> None:
        if not self._is_authorized():
            self._send_text(403, "Forbidden")
            return
        self.state.touch_activity()

        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/health":
            with self.state.lock:
                body = json.dumps(
                    {
                        "ok": True,
                        "appUrl": self.state.app_url,
                        "framework": self.state.framework,
                        "hasHmr": self.state.has_hmr,
                        "connected": self.state.connected,
                        "seq": self.state.seq,
                        "domSeq": self.state.dom_seq,
                        "cssSeq": self.state.css_seq,
                        "cdpPort": self.state.cdp_port,
                        "attached": self.state.attached,
                        "error": self.state.last_error,
                    },
                    separators=(",", ":"),
                ).encode("utf-8")
            self._send_json(200, body)
            return

        if path == "/snapshot":
            exclude_css = query.get("excludeCss", ["0"])[0] in ("1", "true")
            if exclude_css:
                with self.state.lock:
                    dom_bytes = self.state.latest_dom_bytes
                if dom_bytes is None:
                    self._send_empty(204)
                else:
                    self._send_json(200, dom_bytes)
            else:
                full_bytes = self.state.get_full_snapshot_bytes()
                if full_bytes is None:
                    self._send_empty(204)
                else:
                    self._send_json(200, full_bytes)
            return

        if path == "/snapshot/css":
            with self.state.lock:
                css_seq = self.state.css_seq
                css_bytes = self.state.latest_css_bytes
                css_hash = self.state.latest_css_hash
            if css_seq == 0:
                self._send_empty(204)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Content-Length", str(len(css_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-OI-Css-Seq", str(css_seq))
            self.send_header("X-OI-Css-Hash", css_hash)
            self.end_headers()
            if css_bytes:
                self.wfile.write(css_bytes)
            return

        if path == "/ws":
            self._handle_ws_upgrade()
            return

        # <~>
        # Exposes website-agnostic AI debug endpoints on the authenticated loopback control server:
        # GET /debug returns in-memory telemetry ring buffers and source-file index;
        # GET /debug/nodes queries live DOM nodes with layout rects, computed styles, and source hints.
        # <~>
        # if path is "/debug"
            # parse optional integer query params since (default 0) and limit (default 100)
            # call self.state.get_debug_payload(since_id, limit) and send 200 JSON response
            # return

        # if path is "/debug/nodes"
            # call self._handle_debug_nodes(query) and return

        self._send_text(404, "Not found")

    def do_POST(self) -> None:
        if not self._is_authorized():
            self._send_text(403, "Forbidden")
            return
        self.state.touch_activity()

        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        raw_len = self.headers.get("Content-Length", "0")
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_text(400, "Invalid Content-Length")
            return
        if content_length < 0 or content_length > MAX_BODY_BYTES:
            self._send_text(413, "Payload too large")
            return

        body_data: dict = {}
        if content_length > 0:
            content_type = (self.headers.get("Content-Type") or "").lower()
            if not content_type.startswith("application/json"):
                self._send_text(415, "Unsupported Media Type")
                return
            raw_body = self.rfile.read(content_length)
            try:
                decoded = json.loads(raw_body.decode("utf-8"))
            except ValueError:
                self._send_text(400, "Invalid JSON")
                return
            if not isinstance(decoded, dict):
                self._send_text(400, "Expected JSON object")
                return
            body_data = decoded

        if path == "/cursor":
            cdp = self.session.cdp
            if cdp is not None:
                payload_json = json.dumps(body_data, separators=(",", ":"))
                cdp.evaluate_js(
                    f"window.__oiApplyCursor && window.__oiApplyCursor({payload_json});"
                )
            self._send_empty(204)
            return

        if path == "/reload":
            file_path = str(body_data.get("filePath") or "")
            basename = os.path.basename(file_path.replace("\\", "/"))
            with self.state.lock:
                has_hmr = self.state.has_hmr
            cdp = self.session.cdp
            if cdp is not None and not has_hmr:
                if file_path.lower().endswith(".css"):
                    name_json = json.dumps(basename)
                    cdp.evaluate_js(
                        f"window.__oiHotReloadCss && window.__oiHotReloadCss({name_json});"
                    )
                else:
                    cdp.reload_page()
            self._send_empty(204)
            return

        if path == "/navigate":
            target_url = str(body_data.get("url") or "").strip()
            if not _is_loopback_http_url(target_url):
                self._send_text(400, "Only loopback HTTP URLs are allowed")
                return
            with self.state.lock:
                self.state.app_url = target_url
                self.state.latest_html_hash = ""
                self.state.latest_css_hash = ""
                self.state.latest_meta_key = ""
                self.state.latest_dom_bytes = None
                self.state.latest_css_bytes = b""
                self.state.latest_snapshot_dict = None
                self.state.latest_snapshot_bytes = None
            cdp = self.session.cdp
            if cdp is not None:
                cdp.navigate(target_url)
            self._send_empty(204)
            return

        if path == "/shutdown":
            self._send_empty(204, close=True)
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        # <~>
        # Exposes POST /debug/eval so an AI agent can run ad-hoc diagnostic JS expressions
        # against the live page and receive JSON-serialized values or exception details.
        # <~>
        # if path is "/debug/eval"
            # call self._handle_debug_eval(body_data) and return

        self._send_text(404, "Not found")

    def _handle_debug_nodes(self, query: dict[str, list[str]]) -> None:
        # <~>
        # Queries the live Chromium DOM via CdpClient.call_command("Runtime.evaluate") using
        # website-agnostic filters (CSS selector, source-file substring, or text substring)
        # and returns node geometry, computed styles, attributes, and source-code cross-references.
        # <~>
        # check self.session.cdp is active; if not -> send 503 JSON error "Browser CDP session not connected"
        # parse query params: selector (default ""), src (default ""), text (default ""), limit (clamped 1..=DEBUG_NODES_MAX_LIMIT, default DEBUG_NODES_DEFAULT_LIMIT)
        # build an IIFE JS expression that accepts {selector, src, text, limit} as JSON literals:
            # if selector is non-empty -> query document.querySelectorAll(selector) inside try/catch (return syntax error on invalid selector)
            # else -> query document.querySelectorAll("[data-oi-src], body *")
            # iterate candidates until matched count reaches limit:
                # resolve sourceHint from element.getAttribute("data-oi-src") or fallback to React fiber _debugSource/_debugStack if present
                # if src filter is set and sourceHint does not contain src (case-insensitive) -> skip
                # if text filter is set and element innerText/textContent does not contain text (case-insensitive) -> skip
                # compute bounding rect (x, y, width, height) and visible flag (width > 0 && height > 0 && visibility !== "hidden" && display !== "none")
                # read compact computedStyles subset (display, position, opacity, visibility, zIndex, overflow, pointerEvents, color, backgroundColor, fontSize)
                # collect up to 12 non-empty attributes (truncating each value to 160 chars) and build a concise unique CSS selector path
                # append node object {tag, id, classes, selector, textPreview, rect, visible, computedStyles, attributes, sourceHint, childCount}
            # return {totalMatched, truncated, url, title, viewport, nodes}
        # invoke cdp.call_command("Runtime.evaluate", {expression, returnByValue: True, awaitPromise: False, silent: True})
        # if CDP call timed out or returned exceptionDetails -> send 502 JSON error with details
        # serialize result value to UTF-8 JSON and send 200 response
        pass

    def _handle_debug_eval(self, body_data: dict) -> None:
        # <~>
        # Evaluates an arbitrary diagnostic JS expression in the live page via CDP
        # with returnByValue and a 256 KiB response cap so AI agents can inspect runtime state.
        # <~>
        # check self.session.cdp is active; if not -> send 503 JSON error "Browser CDP session not connected"
        # extract expression string from body_data.get("expression"); if empty -> send 400 JSON error
        # extract optional awaitPromise bool (default False)
        # invoke cdp.call_command("Runtime.evaluate", {expression, returnByValue: True, awaitPromise, silent: False})
        # if CDP call timed out or returned error -> send 502 JSON error
        # extract result.exceptionDetails (if any) and result.result.value or description
        # encode JSON response {ok, value, exception}; if byte length exceeds DEBUG_EVAL_MAX_BYTES -> return truncated error JSON with byte count
        # send 200 JSON response
        pass

    def _handle_ws_upgrade(self) -> None:
        ws_key = (self.headers.get("Sec-WebSocket-Key") or "").strip()
        if not ws_key:
            self._send_text(400, "Missing Sec-WebSocket-Key")
            return
        accept = base64.b64encode(
            hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        self.wfile.write(resp.encode("ascii"))
        self.wfile.flush()
        self.close_connection = True

        # Drain any already-buffered bytes from rfile without blocking on an empty socket.
        prefill = bytearray()
        if hasattr(self.rfile, "peek"):
            try:
                self.connection.setblocking(False)
                buffered = self.rfile.peek(1)
                if buffered:
                    prefill.extend(self.rfile.read(len(buffered)))
            except (BlockingIOError, OSError):
                pass
            finally:
                try:
                    self.connection.setblocking(True)
                except OSError:
                    pass

        client_lock = self.state.register_ws_client(self.connection)
        try:
            initial_wakeup: str | None = None
            with self.state.lock:
                if self.state.latest_dom_bytes is not None:
                    initial_wakeup = json.dumps(
                        {
                            "type": "snapshot",
                            "seq": self.state.seq,
                            "domSeq": self.state.dom_seq,
                            "cssSeq": self.state.css_seq,
                            "framework": self.state.framework,
                            "hasHmr": self.state.has_hmr,
                            "url": self.state.app_url,
                        },
                        separators=(",", ":"),
                    )
            if initial_wakeup is not None:
                frame = Rfc6455Frame.encode_frame(
                    initial_wakeup.encode("utf-8"), opcode=0x1, mask=False
                )
                self.state.send_ws_frame(self.connection, client_lock, frame)

            while True:
                msg = Rfc6455Frame.read_message(self.connection, prefill)
                if msg is None:
                    break
                opcode, payload = msg
                self.state.touch_activity()
                if opcode == 0x8:
                    close_frame = Rfc6455Frame.encode_frame(b"", opcode=0x8, mask=False)
                    self.state.send_ws_frame(self.connection, client_lock, close_frame)
                    break
                if opcode == 0x9:
                    pong_frame = Rfc6455Frame.encode_frame(payload, opcode=0xA, mask=False)
                    self.state.send_ws_frame(self.connection, client_lock, pong_frame)
        finally:
            self.state.unregister_ws_client(self.connection)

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


def start_lifecycle_watchdog(
    server: http.server.HTTPServer,
    state: ConnectorState,
    parent_pid: int,
    stop_event: threading.Event,
) -> None:
    def _watch() -> None:
        while not stop_event.wait(5.0):
            if parent_pid > 0 and not _is_pid_alive(parent_pid):
                server.shutdown()
                return
            with state.lock:
                no_clients = len(state.ws_clients) == 0
                idle_for = time.monotonic() - state.last_activity
            if no_clients and idle_for >= IDLE_SHUTDOWN_SECONDS:
                server.shutdown()
                return

    threading.Thread(target=_watch, daemon=True).start()


def write_session_discovery_file(handshake: dict, app_url: str, framework: str) -> Path:
    # <~>
    # Writes the live bridge's ephemeral controlPort and X-OI-Token to a known temp file
    # so bridge/debug_cli.py and external AI agents can discover and query the active session.
    # <~>
    # build target path under tempfile.gettempdir() / SESSION_DISCOVERY_FILENAME
    # assemble JSON payload with pid, controlPort, cdpPort, token, appUrl, framework, startedAt
    # write payload to a sibling temp file in the same directory then atomically replace target path (os.replace)
    # return target path
    return Path(tempfile.gettempdir()) / SESSION_DISCOVERY_FILENAME


def cleanup_session_discovery_file(discovery_path: Path) -> None:
    # <~>
    # Removes the discovery file on shutdown only if it still belongs to this process PID,
    # avoiding races when a newer connector instance has already replaced it.
    # <~>
    # if discovery_path exists
        # read JSON and verify stored pid equals os.getpid()
        # if pid matches -> unlink discovery_path (ignoring OSError)
    pass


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

    # <~>
    # Publishes session discovery metadata so AI tooling (debug_cli.py) can attach without
    # scraping stdout, and cleans it up in finally on connector exit.
    # <~>
    # call write_session_discovery_file(handshake, args.app_url, args.framework) and store discovery_path

    install_shutdown_signals(server)
    watchdog_stop = threading.Event()
    start_lifecycle_watchdog(server, state, os.getppid(), watchdog_stop)
    try:
        server.serve_forever()
    finally:
        # call cleanup_session_discovery_file(discovery_path)
        watchdog_stop.set()
        session.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
