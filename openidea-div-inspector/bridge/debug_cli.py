#!/usr/bin/env python3

import argparse
import ctypes
import http.client
import json
import os
import sys
import tempfile
import urllib.parse
from pathlib import Path

SESSION_DISCOVERY_FILENAME = "oi-div-inspector-session.json"
DEFAULT_TIMEOUT_SECONDS = 5.0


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
    return parser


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
        else:
            status, resp = (0, f"Unknown command: {args.command}")
    except (OSError, http.client.HTTPException) as exc:
        print(json.dumps({"ok": False, "status": 0, "error": str(exc)}, indent=2))
        return 1

    print(json.dumps({"ok": False, "status": status, "error": resp}, indent=2))
    return 1


if __name__ == "__main__":
    sys.exit(main())
