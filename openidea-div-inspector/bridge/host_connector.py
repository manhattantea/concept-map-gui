#!/usr/bin/env python3

import argparse
import base64
import collections
import ctypes
import datetime
import hashlib
import http.client
import http.server
import json
import os
import re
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
    var wait = typeof delayMs === "number" ? delayMs : 20;
    if (captureTimer !== null) {
      clearTimeout(captureTimer);
    }
    captureTimer = setTimeout(flushCapture, wait);
    // Bound trailing debounce so continuous animations/streaming cannot starve capture.
    if (maxWaitTimer === null) {
      maxWaitTimer = setTimeout(flushCapture, 80);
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

  var domObserverAttached = false;
  function attachMutationObserver() {
    if (domObserverAttached || typeof MutationObserver !== "function") {
      return;
    }
    var target = document.documentElement || document;
    if (!target) {
      return;
    }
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
    observer.observe(target, {
      childList: true,
      subtree: true,
      attributes: true,
      characterData: true
    });
    domObserverAttached = true;
  }

  attachMutationObserver();
  hookReactDevtools();
  window.addEventListener("load", function () {
    cachedFramework = null;
    cssDirty = true;
    attachMutationObserver();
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
      attachMutationObserver();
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
        self.started_monotonic = time.monotonic()
        self.started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._event_id = 0
        self.console_logs: collections.deque[dict] = collections.deque(
            maxlen=DEBUG_CONSOLE_MAX
        )
        self.exceptions: collections.deque[dict] = collections.deque(
            maxlen=DEBUG_EXCEPTIONS_MAX
        )
        self.network_issues: collections.deque[dict] = collections.deque(
            maxlen=DEBUG_NETWORK_MAX
        )
        self.bridge_events: collections.deque[dict] = collections.deque(
            maxlen=DEBUG_BRIDGE_EVENTS_MAX
        )
        self.network_requests_by_id: dict[str, dict] = {}
        self.last_reload_path = ""
        self.last_reload_monotonic = 0.0

    def record_bridge_event(self, kind: str, detail: dict | None = None) -> None:
        now = time.time()
        ts = datetime.datetime.fromtimestamp(now, tz=datetime.timezone.utc).isoformat()
        ts_ms = int(now * 1000)
        with self.lock:
            self._event_id += 1
            self.bridge_events.append(
                {
                    "id": self._event_id,
                    "ts": ts,
                    "tsMs": ts_ms,
                    "kind": kind,
                    "detail": detail if isinstance(detail, dict) else {},
                }
            )

    def record_console_event(self, params: dict) -> None:
        level = str(params.get("type") or "log")
        raw_args = params.get("args")
        parts: list[str] = []
        if isinstance(raw_args, list):
            for arg in raw_args:
                if not isinstance(arg, dict):
                    parts.append(str(arg))
                    continue
                if "value" in arg:
                    val = arg["value"]
                    if isinstance(val, str):
                        parts.append(val)
                    else:
                        try:
                            parts.append(json.dumps(val, separators=(",", ":")))
                        except (TypeError, ValueError):
                            parts.append(str(val))
                elif "unserializableValue" in arg:
                    parts.append(str(arg["unserializableValue"]))
                elif "description" in arg:
                    parts.append(str(arg["description"]))
                else:
                    parts.append(str(arg.get("type") or "unknown"))
        text = " ".join(parts)
        if len(text) > 1000:
            text = text[:1000] + "..."

        frames: list[dict] = []
        stack = params.get("stackTrace")
        if isinstance(stack, dict) and isinstance(stack.get("callFrames"), list):
            for frame in stack["callFrames"][:5]:
                if not isinstance(frame, dict):
                    continue
                frames.append(
                    {
                        "url": str(frame.get("url") or ""),
                        "line": int(frame.get("lineNumber", 0)) + 1,
                        "col": int(frame.get("columnNumber", 0)) + 1,
                        "fn": str(frame.get("functionName") or ""),
                    }
                )

        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.lock:
            self._event_id += 1
            self.console_logs.append(
                {
                    "id": self._event_id,
                    "ts": ts,
                    "level": level,
                    "text": text,
                    "frames": frames,
                }
            )

    def record_exception_event(self, params: dict) -> None:
        details = params.get("exceptionDetails")
        if not isinstance(details, dict):
            return
        exc_obj = details.get("exception")
        message = ""
        if isinstance(exc_obj, dict) and exc_obj.get("description"):
            message = str(exc_obj["description"])
        else:
            message = str(details.get("text") or "Uncaught exception")
        if len(message) > 2000:
            message = message[:2000] + "..."

        frames: list[dict] = []
        stack = details.get("stackTrace")
        if isinstance(stack, dict) and isinstance(stack.get("callFrames"), list):
            for frame in stack["callFrames"][:8]:
                if not isinstance(frame, dict):
                    continue
                frames.append(
                    {
                        "url": str(frame.get("url") or ""),
                        "line": int(frame.get("lineNumber", 0)) + 1,
                        "col": int(frame.get("columnNumber", 0)) + 1,
                        "fn": str(frame.get("functionName") or ""),
                    }
                )

        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.lock:
            self._event_id += 1
            self.exceptions.append(
                {
                    "id": self._event_id,
                    "ts": ts,
                    "message": message,
                    "url": str(details.get("url") or ""),
                    "line": int(details.get("lineNumber", 0)) + 1,
                    "col": int(details.get("columnNumber", 0)) + 1,
                    "frames": frames,
                }
            )

    def record_network_request(self, params: dict) -> None:
        request_id = str(params.get("requestId") or "")
        if not request_id:
            return
        req = params.get("request") if isinstance(params.get("request"), dict) else {}
        url = str(req.get("url") or "")
        method = str(req.get("method") or "GET")

        initiator_info: dict | None = None
        initiator = params.get("initiator")
        if isinstance(initiator, dict):
            stack = initiator.get("stack")
            if isinstance(stack, dict) and isinstance(stack.get("callFrames"), list):
                for frame in stack["callFrames"]:
                    if isinstance(frame, dict) and frame.get("url"):
                        initiator_info = {
                            "url": str(frame.get("url") or ""),
                            "line": int(frame.get("lineNumber", 0)) + 1,
                        }
                        break
            elif initiator.get("url"):
                initiator_info = {
                    "url": str(initiator.get("url") or ""),
                    "line": int(initiator.get("lineNumber", 0)) + 1,
                }

        with self.lock:
            if len(self.network_requests_by_id) >= 500:
                oldest_key = next(iter(self.network_requests_by_id))
                self.network_requests_by_id.pop(oldest_key, None)
            self.network_requests_by_id[request_id] = {
                "url": url,
                "method": method,
                "initiator": initiator_info,
            }

    def record_network_issue(self, kind: str, params: dict) -> None:
        request_id = str(params.get("requestId") or "")
        with self.lock:
            cached = self.network_requests_by_id.get(request_id)

        if kind == "response":
            resp = (
                params.get("response")
                if isinstance(params.get("response"), dict)
                else {}
            )
            status = int(resp.get("status") or 0)
            if status < 400:
                return
            entry_body = {
                "kind": "http_error",
                "requestId": request_id,
                "url": str(resp.get("url") or (cached["url"] if cached else "")),
                "method": cached["method"] if cached else "",
                "status": status,
                "statusText": str(resp.get("statusText") or ""),
                "initiator": cached["initiator"] if cached else None,
            }
        else:
            entry_body = {
                "kind": "failed",
                "requestId": request_id,
                "url": cached["url"] if cached else "",
                "method": cached["method"] if cached else "",
                "errorText": str(params.get("errorText") or ""),
                "canceled": bool(params.get("canceled", False)),
                "blockedReason": str(params.get("blockedReason") or ""),
                "initiator": cached["initiator"] if cached else None,
            }

        ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.lock:
            self._event_id += 1
            entry_body["id"] = self._event_id
            entry_body["ts"] = ts
            self.network_issues.append(entry_body)

    def get_debug_payload(self, since_id: int = 0, limit: int = 100) -> dict:
        clamped_limit = max(1, min(200, int(limit)))
        with self.lock:
            health = {
                "appUrl": self.app_url,
                "framework": self.framework,
                "hasHmr": self.has_hmr,
                "connected": self.connected,
                "seq": self.seq,
                "domSeq": self.dom_seq,
                "cssSeq": self.css_seq,
                "cdpPort": self.cdp_port,
                "attached": self.attached,
                "wsClientCount": len(self.ws_clients),
                "uptimeSeconds": round(time.monotonic() - self.started_monotonic, 2),
                "startedAt": self.started_at,
                "lastError": self.last_error,
            }
            latest_event_id = self._event_id
            console = [e for e in self.console_logs if e["id"] > since_id][
                -clamped_limit:
            ]
            exceptions = [e for e in self.exceptions if e["id"] > since_id][
                -clamped_limit:
            ]
            network_issues = [e for e in self.network_issues if e["id"] > since_id][
                -clamped_limit:
            ]
            bridge_events = [e for e in self.bridge_events if e["id"] > since_id][
                -clamped_limit:
            ]
            dom_bytes = len(self.latest_dom_bytes) if self.latest_dom_bytes else 0
            css_bytes = len(self.latest_css_bytes)
            body_html = (
                str(self.latest_snapshot_dict.get("bodyHtml") or "")
                if isinstance(self.latest_snapshot_dict, dict)
                else ""
            )

        source_files: list[str] = []
        if body_html:
            seen: set[str] = set()
            for match in re.finditer(r'data-oi-src="([^"]+)"', body_html):
                raw_src = match.group(1)
                file_only = re.sub(r":\d+$", "", raw_src)
                if file_only and file_only not in seen:
                    seen.add(file_only)
                    source_files.append(file_only)
                    if len(source_files) >= 200:
                        break

        return {
            "health": health,
            "latestEventId": latest_event_id,
            "payloadBytes": {"dom": dom_bytes, "css": css_bytes},
            "console": console,
            "exceptions": exceptions,
            "networkIssues": network_issues,
            "bridgeEvents": bridge_events,
            "sourceFiles": source_files,
        }

    def touch_activity(self) -> None:
        with self.lock:
            self.last_activity = time.monotonic()

    def register_ws_client(self, sock: socket.socket) -> threading.Lock:
        client_lock = threading.Lock()
        with self.lock:
            self.ws_clients.append((sock, client_lock))
            self.last_activity = time.monotonic()
            ws_count = len(self.ws_clients)
        self.record_bridge_event("ws_connected", {"wsClientCount": ws_count})
        return client_lock

    def unregister_ws_client(self, sock: socket.socket) -> None:
        with self.lock:
            self.ws_clients = [
                entry for entry in self.ws_clients if entry[0] is not sock
            ]
            ws_count = len(self.ws_clients)
        self.record_bridge_event("ws_disconnected", {"wsClientCount": ws_count})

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
        if url.strip().lower() == "about:blank":
            with self.lock:
                current_app_url = self.app_url
            if _is_loopback_http_url(current_app_url):
                return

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

            snap_seq = self.seq
            snap_dom_seq = self.dom_seq
            snap_css_seq = self.css_seq
            snap_url = self.app_url
            snap_ws_count = len(self.ws_clients)
            wakeup = json.dumps(
                {
                    "type": "snapshot",
                    "seq": snap_seq,
                    "domSeq": snap_dom_seq,
                    "cssSeq": snap_css_seq,
                    "framework": self.framework,
                    "hasHmr": self.has_hmr,
                    "url": snap_url,
                },
                separators=(",", ":"),
            )

        self._broadcast_text(wakeup)
        self.record_bridge_event(
            "snapshot_updated",
            {
                "seq": snap_seq,
                "domSeq": snap_dom_seq,
                "cssSeq": snap_css_seq,
                "url": snap_url,
                "wsClientCount": snap_ws_count,
            },
        )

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
        evt = threading.Event()
        resp: dict = {}
        with self.send_lock:
            if self.sock is None:
                return None
            cmd_id = self.next_id
            self.next_id += 1
            # Register waiter before sending so fast replies on _read_loop are never missed.
            with self._pending_rpc_lock:
                self._pending_rpc[cmd_id] = (evt, resp)
            body = json.dumps(
                {"id": cmd_id, "method": method, "params": params or {}},
                separators=(",", ":"),
            ).encode("utf-8")
            frame = Rfc6455Frame.encode_frame(body, opcode=0x1, mask=True)
            try:
                self.sock.sendall(frame)
            except OSError:
                with self._pending_rpc_lock:
                    self._pending_rpc.pop(cmd_id, None)
                return None

        signaled = evt.wait(timeout_s)
        with self._pending_rpc_lock:
            self._pending_rpc.pop(cmd_id, None)
        if not signaled:
            return {"error": {"message": "CDP command timed out"}}
        return resp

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
            if isinstance(msg_id, int):
                with self._pending_rpc_lock:
                    waiter = self._pending_rpc.pop(msg_id, None)
                if waiter is not None:
                    evt, resp = waiter
                    resp.update(msg)
                    evt.set()
                    continue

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
            elif method == "Runtime.consoleAPICalled":
                self.state.record_console_event(params)
            elif method == "Runtime.exceptionThrown":
                self.state.record_exception_event(params)
            elif method == "Network.requestWillBeSent":
                self.state.record_network_request(params)
            elif method == "Network.responseReceived":
                self.state.record_network_issue("response", params)
            elif method == "Network.loadingFailed":
                self.state.record_network_issue("failed", params)

        with self.state.lock:
            self.state.connected = False
            self.state.last_error = "Browser CDP session closed"
        self.state.record_bridge_event(
            "cdp_disconnected", {"reason": "Browser CDP session closed"}
        )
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


def _query_cdp_page_ws_url(
    port: int, app_url: str, timeout_s: float
) -> tuple[str | None, str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout_s)
    try:
        conn.request("GET", "/json/list")
        resp = conn.getresponse()
        if resp.status != 200:
            return (None, "")
        body = resp.read()
    except (OSError, http.client.HTTPException):
        return (None, "")
    finally:
        try:
            conn.close()
        except OSError:
            pass

    try:
        targets = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return (None, "")
    if not isinstance(targets, list):
        return (None, "")

    normalized_prefix = app_url.rstrip("/").lower()
    fallback_ws: str | None = None
    fallback_url = ""
    for target in targets:
        if not isinstance(target, dict) or target.get("type") != "page":
            continue
        ws_url = target.get("webSocketDebuggerUrl")
        if not isinstance(ws_url, str) or not ws_url:
            continue
        raw_target_url = str(target.get("url") or "")
        if fallback_ws is None:
            fallback_ws = ws_url
            fallback_url = raw_target_url
        normalized_target = raw_target_url.rstrip("/").lower()
        if normalized_prefix and normalized_target.startswith(normalized_prefix):
            return (ws_url, raw_target_url)
    return (fallback_ws, fallback_url)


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
            # Boot on about:blank so CDP telemetry and observer hooks arm before Page.navigate.
            "about:blank",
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
        target_url = ""
        if self.cdp_attach_port > 0:
            ws_url, target_url = _query_cdp_page_ws_url(
                self.cdp_attach_port, self.app_url, 2.0
            )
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
            # Keep below Rust's 15s handshake budget so busy I/O or ephemeral fallback completes.
            deadline = time.monotonic() + 12.0
            sleep_s = 0.025

            while time.monotonic() < deadline:
                ws_url, target_url = _query_cdp_page_ws_url(port, self.app_url, 0.5)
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
        self.state.record_bridge_event(
            "cdp_connected",
            {
                "appUrl": self.app_url,
                "attached": self.cdp_attach_port > 0,
                "targetUrl": target_url,
            },
        )
        normalized_app = self.app_url.rstrip("/").lower()
        normalized_target = target_url.rstrip("/").lower()
        if self.cdp_attach_port == 0 and (
            not normalized_app or not normalized_target.startswith(normalized_app)
        ):
            self.cdp.navigate(self.app_url)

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

    def _wants_close(self) -> bool:
        conn_header = self.headers.get("Connection", "")
        return any(tok.strip().lower() == "close" for tok in conn_header.split(","))

    def _send_json(
        self, status: int, body: bytes, extra_headers: list[tuple[str, str]] | None = None
    ) -> None:
        wants_close = self._wants_close()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close" if wants_close else "keep-alive")
        if wants_close:
            self.close_connection = True
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_text(
        self, status: int, text: str, extra_headers: list[tuple[str, str]] | None = None
    ) -> None:
        wants_close = self._wants_close()
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close" if wants_close else "keep-alive")
        if wants_close:
            self.close_connection = True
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
            reason = (self.headers.get("X-OI-Reason") or "").strip()
            if exclude_css:
                with self.state.lock:
                    dom_bytes = self.state.latest_dom_bytes
                    snap_seq = self.state.seq
                    snap_dom_seq = self.state.dom_seq
                    snap_css_seq = self.state.css_seq
                status_code = 204 if dom_bytes is None else 200
                if dom_bytes is None:
                    self._send_empty(204)
                else:
                    self._send_json(200, dom_bytes)
            else:
                full_bytes = self.state.get_full_snapshot_bytes()
                with self.state.lock:
                    snap_seq = self.state.seq
                    snap_dom_seq = self.state.dom_seq
                    snap_css_seq = self.state.css_seq
                status_code = 204 if full_bytes is None else 200
                if full_bytes is None:
                    self._send_empty(204)
                else:
                    self._send_json(200, full_bytes)
            self.state.record_bridge_event(
                "plugin_snapshot_fetch",
                {
                    "reason": reason,
                    "excludeCss": exclude_css,
                    "status": status_code,
                    "seq": snap_seq,
                    "domSeq": snap_dom_seq,
                    "cssSeq": snap_css_seq,
                },
            )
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

        if path == "/debug":
            try:
                since_id = int(query.get("since", ["0"])[0])
            except ValueError:
                since_id = 0
            try:
                limit = int(query.get("limit", ["100"])[0])
            except ValueError:
                limit = 100
            payload = self.state.get_debug_payload(since_id=since_id, limit=limit)
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self._send_json(200, body)
            return

        if path == "/debug/nodes":
            self._handle_debug_nodes(query)
            return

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
            norm_path = file_path.replace("\\", "/")
            if os.name == "nt":
                norm_path = norm_path.lower()
            now_mono = time.monotonic()
            with self.state.lock:
                if (
                    norm_path
                    and norm_path == self.state.last_reload_path
                    and (now_mono - self.state.last_reload_monotonic) < 1.5
                ):
                    self._send_empty(204)
                    return
                self.state.last_reload_path = norm_path
                self.state.last_reload_monotonic = now_mono
                has_hmr = self.state.has_hmr
            cdp = self.session.cdp
            if cdp is not None and not has_hmr:
                css_only = file_path.lower().endswith(".css")
                if css_only:
                    name_json = json.dumps(basename)
                    cdp.evaluate_js(
                        f"window.__oiHotReloadCss && window.__oiHotReloadCss({name_json});"
                    )
                else:
                    cdp.reload_page()
                self.state.record_bridge_event(
                    "reload", {"filePath": file_path, "cssOnly": css_only, "source": "ide"}
                )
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
            self.state.record_bridge_event("navigate", {"url": target_url})
            self._send_empty(204)
            return

        if path == "/shutdown":
            self._send_empty(204, close=True)
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        if path == "/debug/eval":
            self._handle_debug_eval(body_data)
            return

        self._send_text(404, "Not found")

    def _handle_debug_nodes(self, query: dict[str, list[str]]) -> None:
        cdp = self.session.cdp
        if cdp is None:
            body = json.dumps(
                {"ok": False, "error": "Browser CDP session not connected"},
                separators=(",", ":"),
            ).encode("utf-8")
            self._send_json(503, body)
            return

        selector = (query.get("selector", [""])[0] or "").strip()
        src_filter = (query.get("src", [""])[0] or "").strip()
        text_filter = (query.get("text", [""])[0] or "").strip()
        try:
            raw_limit = int(query.get("limit", [str(DEBUG_NODES_DEFAULT_LIMIT)])[0])
        except ValueError:
            raw_limit = DEBUG_NODES_DEFAULT_LIMIT
        limit = max(1, min(DEBUG_NODES_MAX_LIMIT, raw_limit))

        opts_json = json.dumps(
            {
                "selector": selector,
                "src": src_filter,
                "text": text_filter,
                "limit": limit,
            },
            separators=(",", ":"),
        )
        expression = (
            "(function(opts) {"
            "var candidates;"
            "if (opts.selector) {"
            "  try { candidates = document.querySelectorAll(opts.selector); }"
            "  catch (err) { return { error: 'Invalid CSS selector: ' + String(err && err.message || err) }; }"
            "} else {"
            "  candidates = document.querySelectorAll('[data-oi-src], body *');"
            "}"
            "var srcNeedle = opts.src ? opts.src.toLowerCase() : '';"
            "var textNeedle = opts.text ? opts.text.toLowerCase() : '';"
            "var nodes = [];"
            "var totalMatched = 0;"
            "function getSourceHint(el) {"
            "  var attr = el.getAttribute && el.getAttribute('data-oi-src');"
            "  if (attr) return attr;"
            "  try {"
            "    var keys = Object.keys(el);"
            "    for (var k = 0; k < keys.length; k += 1) {"
            "      if (keys[k].indexOf('__reactFiber$') === 0 || keys[k].indexOf('__reactInternalInstance$') === 0) {"
            "        var fiber = el[keys[k]];"
            "        for (var hops = 0; fiber && hops < 8; hops += 1) {"
            "          if (fiber._debugSource && fiber._debugSource.fileName) {"
            "            var fn = String(fiber._debugSource.fileName).replace(/\\\\/g, '/');"
            "            var ln = fiber._debugSource.lineNumber;"
            "            return typeof ln === 'number' && ln > 0 ? fn + ':' + ln : fn;"
            "          }"
            "          if (fiber._debugStack && typeof fiber._debugStack.stack === 'string') {"
            "            var lines = fiber._debugStack.stack.split('\\n');"
            "            for (var s = 0; s < lines.length; s += 1) {"
            "              if (!lines[s] || lines[s].indexOf('node_modules') !== -1) continue;"
            "              var m = lines[s].match(/(?:\\(|at\\s+|@)([^\\s()@]+?):(\\d+)(?::\\d+)?\\)?\\s*$/);"
            "              if (m && m[1]) {"
            "                var p = m[1].split('?')[0].split('#')[0].replace(/^https?:\\/\\/[^/]+/i, '').replace(/^\\/@fs\\//, '');"
            "                if (p && p.indexOf('node_modules') === -1) return p + ':' + m[2];"
            "              }"
            "            }"
            "          }"
            "          fiber = fiber.return;"
            "        }"
            "        break;"
            "      }"
            "    }"
            "  } catch (_e) {}"
            "  return null;"
            "}"
            "function buildSelector(el) {"
            "  var parts = [];"
            "  var cur = el;"
            "  for (var depth = 0; cur && cur.nodeType === 1 && depth < 5; depth += 1) {"
            "    var seg = cur.tagName.toLowerCase();"
            "    if (cur.id) { seg += '#' + cur.id; parts.unshift(seg); break; }"
            "    if (cur.classList && cur.classList.length > 0) {"
            "      var cls = [];"
            "      for (var c = 0; c < cur.classList.length && c < 2; c += 1) cls.push(cur.classList[c]);"
            "      seg += '.' + cls.join('.');"
            "    }"
            "    parts.unshift(seg);"
            "    cur = cur.parentElement;"
            "  }"
            "  return parts.join(' > ');"
            "}"
            "for (var i = 0; i < candidates.length; i += 1) {"
            "  var el = candidates[i];"
            "  if (!el || el.nodeType !== 1) continue;"
            "  if (el.hasAttribute && el.hasAttribute('data-oi-bridge')) continue;"
            "  var sourceHint = getSourceHint(el);"
            "  if (srcNeedle && (!sourceHint || sourceHint.toLowerCase().indexOf(srcNeedle) === -1)) continue;"
            "  var rawText = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();"
            "  if (textNeedle && rawText.toLowerCase().indexOf(textNeedle) === -1) continue;"
            "  totalMatched += 1;"
            "  if (nodes.length >= opts.limit) continue;"
            "  var r = el.getBoundingClientRect();"
            "  var cs = window.getComputedStyle(el);"
            "  var visible = r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';"
            "  var attrs = {};"
            "  var attrCount = 0;"
            "  if (el.attributes) {"
            "    for (var a = 0; a < el.attributes.length && attrCount < 12; a += 1) {"
            "      var av = el.attributes[a].value;"
            "      if (!av) continue;"
            "      attrs[el.attributes[a].name] = av.length > 160 ? av.slice(0, 160) + '...' : av;"
            "      attrCount += 1;"
            "    }"
            "  }"
            "  nodes.push({"
            "    tag: el.tagName.toLowerCase(),"
            "    id: el.id || '',"
            "    classes: el.classList ? Array.prototype.slice.call(el.classList, 0, 12) : [],"
            "    selector: buildSelector(el),"
            "    textPreview: rawText.length > 160 ? rawText.slice(0, 160) + '...' : rawText,"
            "    rect: { x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) },"
            "    visible: visible,"
            "    computedStyles: {"
            "      display: cs.display,"
            "      position: cs.position,"
            "      opacity: cs.opacity,"
            "      visibility: cs.visibility,"
            "      zIndex: cs.zIndex,"
            "      overflow: cs.overflow,"
            "      pointerEvents: cs.pointerEvents,"
            "      color: cs.color,"
            "      backgroundColor: cs.backgroundColor,"
            "      fontSize: cs.fontSize"
            "    },"
            "    attributes: attrs,"
            "    sourceHint: sourceHint,"
            "    childCount: el.children ? el.children.length : 0"
            "  });"
            "}"
            "return {"
            "  totalMatched: totalMatched,"
            "  truncated: totalMatched > nodes.length,"
            "  url: window.location.href,"
            "  title: document.title || '',"
            "  viewport: { width: window.innerWidth || 0, height: window.innerHeight || 0 },"
            "  nodes: nodes"
            "};"
            f"}})({opts_json})"
        )

        rpc = cdp.call_command(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": False,
                "silent": True,
            },
        )
        if rpc is None or "error" in rpc:
            err_msg = (
                rpc["error"].get("message", "CDP evaluation failed")
                if isinstance(rpc, dict) and isinstance(rpc.get("error"), dict)
                else "CDP evaluation failed"
            )
            body = json.dumps(
                {"ok": False, "error": err_msg}, separators=(",", ":")
            ).encode("utf-8")
            self._send_json(502, body)
            return

        result = rpc.get("result") if isinstance(rpc.get("result"), dict) else {}
        if "exceptionDetails" in result:
            body = json.dumps(
                {
                    "ok": False,
                    "error": "Exception while querying DOM nodes",
                    "exception": result["exceptionDetails"],
                },
                separators=(",", ":"),
            ).encode("utf-8")
            self._send_json(502, body)
            return

        inner = result.get("result") if isinstance(result.get("result"), dict) else {}
        value = inner.get("value")
        if isinstance(value, dict) and "error" in value:
            body = json.dumps(
                {"ok": False, "error": value["error"]}, separators=(",", ":")
            ).encode("utf-8")
            self._send_json(400, body)
            return

        body = json.dumps(value if value is not None else {}, separators=(",", ":")).encode("utf-8")
        self._send_json(200, body)

    def _handle_debug_eval(self, body_data: dict) -> None:
        cdp = self.session.cdp
        if cdp is None:
            body = json.dumps(
                {"ok": False, "error": "Browser CDP session not connected"},
                separators=(",", ":"),
            ).encode("utf-8")
            self._send_json(503, body)
            return

        expression = str(body_data.get("expression") or "").strip()
        if not expression:
            body = json.dumps(
                {"ok": False, "error": "Missing non-empty 'expression' field"},
                separators=(",", ":"),
            ).encode("utf-8")
            self._send_json(400, body)
            return

        await_promise = bool(body_data.get("awaitPromise", False))
        rpc = cdp.call_command(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
                "silent": False,
            },
        )
        if rpc is None or "error" in rpc:
            err_msg = (
                rpc["error"].get("message", "CDP evaluation failed")
                if isinstance(rpc, dict) and isinstance(rpc.get("error"), dict)
                else "CDP evaluation failed"
            )
            body = json.dumps(
                {"ok": False, "error": err_msg}, separators=(",", ":")
            ).encode("utf-8")
            self._send_json(502, body)
            return

        result = rpc.get("result") if isinstance(rpc.get("result"), dict) else {}
        exc_details = result.get("exceptionDetails")
        inner = result.get("result") if isinstance(result.get("result"), dict) else {}
        if "value" in inner:
            value = inner["value"]
        elif "unserializableValue" in inner:
            value = inner["unserializableValue"]
        else:
            value = inner.get("description")

        payload = {
            "ok": exc_details is None,
            "value": value,
            "exception": exc_details,
        }
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(encoded) > DEBUG_EVAL_MAX_BYTES:
            encoded = json.dumps(
                {
                    "ok": False,
                    "error": f"Evaluation result exceeded {DEBUG_EVAL_MAX_BYTES} byte limit ({len(encoded)} bytes)",
                },
                separators=(",", ":"),
            ).encode("utf-8")
        self._send_json(200, encoded)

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
    parser.add_argument("--watch-dir", default="", help="Optional workspace root to watch for fast non-HMR reloads")
    return parser.parse_args()


def start_workspace_watcher(
    watch_dir: str,
    state: ConnectorState,
    session: BrowserSession,
    stop_event: threading.Event,
) -> None:
    if not watch_dir or not os.path.isdir(watch_dir):
        return

    watched_exts = (
        ".html",
        ".htm",
        ".css",
        ".js",
        ".mjs",
        ".jsx",
        ".ts",
        ".tsx",
        ".vue",
        ".svelte",
    )
    skip_dirs = {
        ".git",
        "node_modules",
        "target",
        "dist",
        "__pycache__",
        ".venv",
        ".design-index",
    }

    def _scan() -> dict[str, tuple[int, int]]:
        snapshot: dict[str, tuple[int, int]] = {}
        for root, dirs, files in os.walk(watch_dir):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for name in files:
                if not name.lower().endswith(watched_exts):
                    continue
                full_path = os.path.join(root, name)
                try:
                    st = os.stat(full_path)
                except OSError:
                    continue
                snapshot[full_path] = (st.st_mtime_ns, st.st_size)
                if len(snapshot) >= 2000:
                    return snapshot
        return snapshot

    def _watch() -> None:
        prev = _scan()
        while not stop_event.wait(0.03):
            with state.lock:
                has_hmr = state.has_hmr
            cdp = session.cdp
            if has_hmr or cdp is None:
                continue
            curr = _scan()
            changed = [
                path for path, sig in curr.items() if path in prev and prev[path] != sig
            ]
            prev = curr
            if not changed:
                continue
            changed_path = changed[0]
            norm_path = changed_path.replace("\\", "/")
            if os.name == "nt":
                norm_path = norm_path.lower()
            with state.lock:
                state.last_reload_path = norm_path
                state.last_reload_monotonic = time.monotonic()
            css_only = all(p.lower().endswith(".css") for p in changed)
            if css_only:
                basename = os.path.basename(changed_path.replace("\\", "/"))
                name_json = json.dumps(basename)
                cdp.evaluate_js(
                    f"window.__oiHotReloadCss && window.__oiHotReloadCss({name_json});"
                )
            else:
                cdp.reload_page()
            state.record_bridge_event(
                "reload",
                {"filePath": changed_path, "cssOnly": css_only, "source": "fs-watch"},
            )

    threading.Thread(target=_watch, daemon=True).start()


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
    target = Path(tempfile.gettempdir()) / SESSION_DISCOVERY_FILENAME
    payload = {
        "pid": os.getpid(),
        "controlPort": handshake.get("controlPort", 0),
        "cdpPort": handshake.get("cdpPort", 0),
        "token": handshake.get("token", ""),
        "appUrl": app_url,
        "framework": framework,
        "startedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    tmp_path = target.with_name(f"{SESSION_DISCOVERY_FILENAME}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp_path, target)
    return target


def cleanup_session_discovery_file(discovery_path: Path) -> None:
    if not discovery_path.exists():
        return
    try:
        data = json.loads(discovery_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") == os.getpid():
            discovery_path.unlink(missing_ok=True)
    except (OSError, ValueError):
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

    discovery_path = write_session_discovery_file(handshake, args.app_url, args.framework)

    install_shutdown_signals(server)
    watchdog_stop = threading.Event()
    start_lifecycle_watchdog(server, state, os.getppid(), watchdog_stop)
    if args.watch_dir:
        start_workspace_watcher(args.watch_dir, state, session, watchdog_stop)
    try:
        server.serve_forever()
    finally:
        cleanup_session_discovery_file(discovery_path)
        watchdog_stop.set()
        session.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
