#!/usr/bin/env python3

import argparse
import ctypes
import http.client
import json
import os
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

SESSION_DISCOVERY_FILENAME = "oi-div-inspector-session.json"
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_WATCH_EXTENSIONS = (".html", ".css", ".js", ".jsx", ".ts", ".tsx", ".svelte", ".vue")
DEFAULT_SKIP_DIRS = frozenset({
    ".git",
    "node_modules",
    "target",
    "dist",
    "__pycache__",
    ".venv",
    ".design-index",
})


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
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

            # SYNCHRONIZE (0x00100000) lets WaitForSingleObject(0) probe liveness without full access.
            handle = kernel32.OpenProcess(0x00100000, False, pid)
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


def load_session(port_override: int, token_override: str) -> tuple[int, str, dict]:
    if port_override > 0 and token_override:
        return (port_override, token_override, {})
    discovery_path = Path(tempfile.gettempdir()) / SESSION_DISCOVERY_FILENAME
    if not discovery_path.is_file():
        raise RuntimeError(
            f"No live bridge session found ({discovery_path} does not exist)."
        )
    try:
        data = json.loads(discovery_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Failed to read session discovery file: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Session discovery file is malformed.")
    raw_pid = data.get("pid")
    if (
        port_override == 0
        and isinstance(raw_pid, int)
        and not isinstance(raw_pid, bool)
        and raw_pid > 0
        and not _is_pid_alive(raw_pid)
    ):
        raise RuntimeError(
            f"Bridge session PID {raw_pid} is no longer running (stale {discovery_path})."
        )
    port = port_override if port_override > 0 else int(data.get("controlPort") or 0)
    token = token_override or str(data.get("token") or "")
    if port <= 0 or not token:
        raise RuntimeError("Session discovery file is missing controlPort or token.")
    return (port, token, data)


def request_bridge(
    port: int,
    token: str,
    method: str,
    path: str,
    body: dict | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[int, dict | str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout_s)
    headers = {"X-OI-Token": token, "Connection": "close"}
    payload: bytes | None = None
    if body is not None:
        payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        status = resp.status
        raw = resp.read()
    finally:
        try:
            conn.close()
        except OSError:
            pass
    text = raw.decode("utf-8", errors="replace")
    try:
        return (status, json.loads(text))
    except ValueError:
        return (status, text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Query a running OpenIDEA Div Inspector host_connector.py bridge."
    )
    parser.add_argument(
        "--port", type=int, default=0, help="Override bridge loopback control port"
    )
    parser.add_argument(
        "--token", default="", help="Override bridge X-OI-Token header"
    )
    sub = parser.add_subparsers(required=True, dest="command")

    sub.add_parser(
        "summary",
        help="Print health, error counts, recent issues, and sourceFiles",
    )

    events_p = sub.add_parser("events", help="Query telemetry ring buffers via GET /debug")
    events_p.add_argument("--since", type=int, default=0, help="Return events after this ID")
    events_p.add_argument("--limit", type=int, default=100, help="Max items per ring buffer")

    nodes_p = sub.add_parser("nodes", help="Inspect live DOM nodes via GET /debug/nodes")
    nodes_p.add_argument("--selector", default="", help="CSS selector filter")
    nodes_p.add_argument("--src", default="", help="Source file substring filter")
    nodes_p.add_argument("--text", default="", help="Visible text substring filter")
    nodes_p.add_argument("--limit", type=int, default=40, help="Max nodes to return")

    eval_p = sub.add_parser("eval", help="Evaluate JS expression via POST /debug/eval")
    eval_p.add_argument("expression", help="JavaScript expression to evaluate")
    eval_p.add_argument(
        "--await-promise",
        action="store_true",
        help="Await returned Promise before serializing value",
    )

    trace_p = sub.add_parser(
        "trace",
        help="Watch project files and cross-reference disk save -> site update -> Div Inspector fetch latency",
    )
    trace_p.add_argument(
        "--root",
        default=".",
        help="Project root directory to watch for file changes (default: .)",
    )
    trace_p.add_argument(
        "--duration",
        type=float,
        default=30.0,
        help="Seconds to record before printing the report (0 = until Ctrl+C)",
    )
    trace_p.add_argument(
        "--interval-ms",
        type=int,
        default=25,
        help="File-watch polling interval in milliseconds (default: 25)",
    )
    trace_p.add_argument(
        "--extensions",
        default=",".join(DEFAULT_WATCH_EXTENSIONS),
        help="Comma-separated file extensions to watch",
    )
    return parser


def _scan_watch_files(root: Path, extensions: tuple[str, ...]) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    root_str = str(root)
    for dirpath, dirnames, filenames in os.walk(root_str):
        dirnames[:] = [d for d in dirnames if d not in DEFAULT_SKIP_DIRS]
        for fname in filenames:
            if not fname.lower().endswith(extensions):
                continue
            full = os.path.join(dirpath, fname)
            try:
                st = os.stat(full)
                snapshot[full] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
    return snapshot


def _correlate_trace(
    fs_events: list[dict], bridge_events: list[dict]
) -> dict:
    cycles: list[dict] = []
    for idx, fs_ev in enumerate(fs_events):
        t0 = fs_ev["tsMs"]
        next_t0 = fs_events[idx + 1]["tsMs"] if idx + 1 < len(fs_events) else t0 + 10000
        window_end = min(next_t0, t0 + 10000)

        window = [
            ev
            for ev in bridge_events
            if isinstance(ev.get("tsMs"), int) and t0 - 50 <= ev["tsMs"] < window_end
        ]
        reloads = [ev for ev in window if ev.get("kind") == "reload"]
        snaps = [ev for ev in window if ev.get("kind") == "snapshot_updated"]
        fetches = [ev for ev in window if ev.get("kind") == "plugin_snapshot_fetch"]

        first_reload = reloads[0] if reloads else None
        last_snap = snaps[-1] if snaps else None
        matching_fetch = None
        if last_snap is not None:
            for f in fetches:
                if f["tsMs"] >= last_snap["tsMs"] - 10:
                    matching_fetch = f
                    break
        elif fetches:
            matching_fetch = fetches[0]

        fs_to_reload = (
            first_reload["tsMs"] - t0 if first_reload is not None else None
        )
        reload_to_site = (
            last_snap["tsMs"] - first_reload["tsMs"]
            if (first_reload is not None and last_snap is not None)
            else None
        )
        site_to_inspector = (
            matching_fetch["tsMs"] - last_snap["tsMs"]
            if (last_snap is not None and matching_fetch is not None)
            else None
        )
        total_e2e = (
            matching_fetch["tsMs"] - t0 if matching_fetch is not None else None
        )

        cycles.append(
            {
                "path": fs_ev["path"],
                "fsTsMs": t0,
                "reloadTsMs": first_reload["tsMs"] if first_reload else None,
                "siteUpdateCount": len(snaps),
                "lastSiteUpdateTsMs": last_snap["tsMs"] if last_snap else None,
                "inspectorFetchTsMs": matching_fetch["tsMs"] if matching_fetch else None,
                "inspectorFetchReason": (
                    matching_fetch.get("detail", {}).get("reason")
                    if matching_fetch
                    else None
                ),
                "missedInspectorFetch": last_snap is not None and matching_fetch is None,
                "fsToReloadMs": fs_to_reload,
                "reloadToSiteMs": reload_to_site,
                "siteToInspectorMs": site_to_inspector,
                "totalE2eMs": total_e2e,
            }
        )

    def _stats(key: str) -> dict | None:
        vals = sorted(c[key] for c in cycles if isinstance(c[key], int))
        if not vals:
            return None
        return {
            "count": len(vals),
            "minMs": vals[0],
            "medianMs": vals[len(vals) // 2],
            "maxMs": vals[-1],
        }

    return {
        "fsEventCount": len(fs_events),
        "bridgeEventCount": len(bridge_events),
        "summary": {
            "fsToReload": _stats("fsToReloadMs"),
            "reloadToSite": _stats("reloadToSiteMs"),
            "siteToInspector": _stats("siteToInspectorMs"),
            "totalE2e": _stats("totalE2eMs"),
            "missedInspectorFetches": sum(
                1 for c in cycles if c["missedInspectorFetch"]
            ),
        },
        "cycles": cycles,
        "rawBridgeEvents": bridge_events,
    }


def run_trace(
    port: int,
    token: str,
    root: Path,
    duration_s: float,
    interval_ms: int,
    extensions: tuple[str, ...],
) -> int:
    status, init_resp = request_bridge(port, token, "GET", "/debug?limit=1")
    if status != 200 or not isinstance(init_resp, dict):
        print(json.dumps({"ok": False, "status": status, "error": init_resp}, indent=2))
        return 1

    last_event_id = int(init_resp.get("latestEventId") or 0)
    prev_files = _scan_watch_files(root, extensions)
    fs_events: list[dict] = []
    bridge_events: list[dict] = []
    poll_s = max(0.01, interval_ms / 1000.0)
    start_mono = time.monotonic()
    last_bridge_poll = 0.0

    sys.stderr.write(
        f"Tracing {root.resolve()} ({len(prev_files)} files) + bridge :{port} "
        f"for {duration_s if duration_s > 0 else '∞'}s... Edit & save files now (Ctrl+C to stop).\n"
    )
    sys.stderr.flush()

    try:
        while duration_s <= 0 or (time.monotonic() - start_mono) < duration_s:
            now_mono = time.monotonic()
            curr_files = _scan_watch_files(root, extensions)
            now_ms = int(time.time() * 1000)
            for path_str, meta in curr_files.items():
                old = prev_files.get(path_str)
                if old is not None and old != meta:
                    rel = os.path.relpath(path_str, str(root)).replace("\\", "/")
                    fs_events.append(
                        {"tsMs": now_ms, "path": rel, "size": meta[1]}
                    )
                    sys.stderr.write(f"  [fs] {rel} @ {now_ms}\n")
                    sys.stderr.flush()
            prev_files = curr_files

            if now_mono - last_bridge_poll >= 0.1:
                last_bridge_poll = now_mono
                qs = urllib.parse.urlencode({"since": last_event_id, "limit": 200})
                b_status, b_resp = request_bridge(port, token, "GET", f"/debug?{qs}")
                if b_status == 200 and isinstance(b_resp, dict):
                    last_event_id = max(
                        last_event_id, int(b_resp.get("latestEventId") or 0)
                    )
                    for ev in b_resp.get("bridgeEvents") or []:
                        bridge_events.append(ev)
                        kind = ev.get("kind")
                        detail = ev.get("detail") or {}
                        sys.stderr.write(
                            f"  [bridge] {kind} {json.dumps(detail, separators=(',', ':'))}\n"
                        )
                        sys.stderr.flush()

            time.sleep(poll_s)
    except KeyboardInterrupt:
        pass

    # Final drain so events triggered right before stopping are included.
    qs = urllib.parse.urlencode({"since": last_event_id, "limit": 200})
    try:
        b_status, b_resp = request_bridge(port, token, "GET", f"/debug?{qs}")
        if b_status == 200 and isinstance(b_resp, dict):
            bridge_events.extend(b_resp.get("bridgeEvents") or [])
    except (OSError, http.client.HTTPException):
        pass

    report = _correlate_trace(fs_events, bridge_events)
    print(json.dumps(report, indent=2))
    return 0


def main() -> int:
    args = build_parser().parse_args()
    try:
        port, token, _meta = load_session(args.port, args.token)
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    try:
        if args.command == "summary":
            status, resp = request_bridge(port, token, "GET", "/debug?limit=25")
            if status == 200 and isinstance(resp, dict):
                console = resp.get("console") or []
                exceptions = resp.get("exceptions") or []
                net_issues = resp.get("networkIssues") or []
                bridge_events = resp.get("bridgeEvents") or []
                summary = {
                    "health": resp.get("health"),
                    "counts": {
                        "console": len(console),
                        "exceptions": len(exceptions),
                        "networkIssues": len(net_issues),
                        "bridgeEvents": len(bridge_events),
                    },
                    "recentExceptions": exceptions[-5:],
                    "recentNetworkIssues": net_issues[-5:],
                    "sourceFiles": resp.get("sourceFiles") or [],
                }
                print(json.dumps(summary, indent=2))
                return 0
        elif args.command == "events":
            qs = urllib.parse.urlencode({"since": args.since, "limit": args.limit})
            status, resp = request_bridge(port, token, "GET", f"/debug?{qs}")
            if status == 200:
                print(json.dumps(resp, indent=2))
                return 0
        elif args.command == "nodes":
            params: dict[str, str | int] = {"limit": args.limit}
            if args.selector:
                params["selector"] = args.selector
            if args.src:
                params["src"] = args.src
            if args.text:
                params["text"] = args.text
            qs = urllib.parse.urlencode(params)
            status, resp = request_bridge(port, token, "GET", f"/debug/nodes?{qs}")
            if status == 200:
                print(json.dumps(resp, indent=2))
                return 0
        elif args.command == "eval":
            status, resp = request_bridge(
                port,
                token,
                "POST",
                "/debug/eval",
                body={"expression": args.expression, "awaitPromise": args.await_promise},
            )
            if status == 200:
                print(json.dumps(resp, indent=2))
                return 0
        elif args.command == "trace":
            exts = tuple(
                e.strip().lower()
                for e in args.extensions.split(",")
                if e.strip()
            ) or DEFAULT_WATCH_EXTENSIONS
            return run_trace(
                port,
                token,
                Path(args.root),
                args.duration,
                args.interval_ms,
                exts,
            )
        else:
            status, resp = (0, f"Unknown command: {args.command}")
    except (OSError, http.client.HTTPException) as exc:
        print(json.dumps({"ok": False, "status": 0, "error": str(exc)}, indent=2))
        return 1

    print(json.dumps({"ok": False, "status": status, "error": resp}, indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
