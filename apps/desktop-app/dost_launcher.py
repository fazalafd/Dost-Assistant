#!/usr/bin/env python3
"""Standalone desktop launcher for Dost Assistant v1.0.0.

Works both from source and as a PyInstaller-frozen Windows executable (.exe).
Starts a strictly loopback-only HTTP server serving the Holographic HUD and
wiring the local Python sidecars (mind-py, voice-py, os-bridge-py, tray-wizard).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _resource_root() -> pathlib.Path:
    """Resolves bundled resources inside PyInstaller (_MEIPASS) or source checkout."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return pathlib.Path(meipass)
    return pathlib.Path(__file__).resolve().parent.parent.parent


ROOT = _resource_root()
for _rel in (
    ("services", "mind-py"),
    ("services", "voice-py"),
    ("services", "os-bridge-py"),
):
    _p = str(ROOT.joinpath(*_rel))
    if _p not in sys.path:
        sys.path.insert(0, _p)

from mind_py.store import MindStore  # noqa: E402
from os_bridge.bridge import OsToolBridge, PanicAbortError, SecurityDeniedError  # noqa: E402
from os_bridge.policy import BANNED_CAPABILITIES, classify_tool  # noqa: E402
from os_bridge.registry import TOOL_CATALOG  # noqa: E402
from voice_py.router import route_utterance  # noqa: E402

_WIZARD_PATH = ROOT / "apps" / "tray-wizard" / "wizard.py"
_wizard_spec = importlib.util.spec_from_file_location("dost_wizard", _WIZARD_PATH)
if _wizard_spec is None or _wizard_spec.loader is None:
    raise RuntimeError(f"Could not load tray wizard from {_WIZARD_PATH}")
wizard = importlib.util.module_from_spec(_wizard_spec)
_wizard_spec.loader.exec_module(wizard)

PROTOCOL_VERSION = "1.0"
APP_VERSION = "1.0.0"
HUD_HTML_PATH = ROOT / "apps" / "desktop-hud" / "index.html"
DEFAULT_PORT = 18789


def _dost_home() -> pathlib.Path:
    env_home = os.environ.get("DOST_HOME") or os.environ.get("OPENCLAW_HOME")
    return pathlib.Path(env_home) if env_home else pathlib.Path.home() / ".dost"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def route_frame(frame: Any, bridge: OsToolBridge) -> tuple[int, dict[str, Any]]:
    now = _now_iso()
    if (
        not isinstance(frame, dict)
        or frame.get("v") != PROTOCOL_VERSION
        or not isinstance(frame.get("id"), str)
        or not frame.get("id")
    ):
        fid = frame.get("id") if isinstance(frame, dict) and isinstance(frame.get("id"), str) and frame.get("id") else "unknown"
        return (
            HTTPStatus.BAD_REQUEST,
            {
                "v": PROTOCOL_VERSION,
                "id": fid,
                "ts": now,
                "type": "res",
                "ok": False,
                "error": {
                    "code": "INVALID_FRAME",
                    "message": f"Expected Dost protocol v{PROTOCOL_VERSION} frame with id and type.",
                    "retryable": False,
                },
            },
        )

    fid = frame["id"]
    ftype = frame.get("type")

    if ftype == "handshake":
        return (
            HTTPStatus.OK,
            {
                "v": PROTOCOL_VERSION,
                "id": fid,
                "ts": now,
                "type": "res",
                "ok": True,
                "result": {
                    "gateway": "dost-desktop-launcher",
                    "version": APP_VERSION,
                    "roleAccepted": frame.get("role", "desktop-hud"),
                    "homeDir": str(_dost_home()),
                },
            },
        )

    if ftype == "req" and frame.get("method") == "tool.invoke":
        params = frame.get("params") if isinstance(frame.get("params"), dict) else {}
        capability = str(params.get("capability") or "")
        tier = classify_tool(capability, TOOL_CATALOG)

        if tier == "banned":
            return (
                HTTPStatus.OK,
                {
                    "v": PROTOCOL_VERSION,
                    "id": fid,
                    "ts": now,
                    "type": "res",
                    "ok": False,
                    "error": {
                        "code": "SECURITY_BLOCKED",
                        "message": f"Capability '{capability}' is banned by Dost policy.",
                        "retryable": False,
                    },
                },
            )

        if tier in ("user_confirm", "biometric_lock"):
            return (
                HTTPStatus.OK,
                {
                    "v": PROTOCOL_VERSION,
                    "id": fid,
                    "ts": now,
                    "type": "approval.ask",
                    "approvalId": f"apr_{fid}",
                    "capability": capability,
                    "riskTier": tier,
                    "summary": f"{capability}: requires {tier.replace('_', ' ')}",
                    "timeoutSeconds": 15,
                    "defaultAction": "deny",
                },
            )

        try:
            result = bridge.invoke(capability, params.get("args") if isinstance(params.get("args"), dict) else {})
            return (
                HTTPStatus.OK,
                {
                    "v": PROTOCOL_VERSION,
                    "id": fid,
                    "ts": now,
                    "type": "res",
                    "ok": True,
                    "result": result,
                },
            )
        except (SecurityDeniedError, PanicAbortError) as exc:
            return (
                HTTPStatus.OK,
                {
                    "v": PROTOCOL_VERSION,
                    "id": fid,
                    "ts": now,
                    "type": "res",
                    "ok": False,
                    "error": {
                        "code": "PANIC_ABORT" if isinstance(exc, PanicAbortError) else "SECURITY_DENIED",
                        "message": str(exc),
                        "retryable": False,
                    },
                },
            )

    return (
        HTTPStatus.OK,
        {
            "v": PROTOCOL_VERSION,
            "id": fid,
            "ts": now,
            "type": "res",
            "ok": True,
            "result": {"ack": ftype},
        },
    )


def create_server(host: str = "127.0.0.1", port: int = DEFAULT_PORT, state_dir: pathlib.Path | None = None) -> ThreadingHTTPServer:
    home = state_dir or _dost_home()
    home.mkdir(parents=True, exist_ok=True)
    bridge = OsToolBridge(home / "audit.jsonl")
    db_path = home / "mind.sqlite"
    db_lock = threading.Lock()
    hud_bytes = HUD_HTML_PATH.read_bytes()

    class DostHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep launcher console clean

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self, max_bytes: int = 1024 * 1024) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length > max_bytes:
                raise ValueError("Payload too large")
            body = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object")
            return data

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(hud_bytes)))
                self.end_headers()
                self.wfile.write(hud_bytes)
                return

            if path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "product": "Dost Assistant",
                        "version": APP_VERSION,
                        "protocol": PROTOCOL_VERSION,
                        "platform": sys.platform,
                        "toolCount": len(TOOL_CATALOG),
                        "bannedCount": len(BANNED_CAPABILITIES),
                        "panicked": bridge.is_aborted,
                        "homeDir": str(home),
                    },
                )
                return

            if path == "/api/tools":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "count": len(TOOL_CATALOG),
                        "tools": sorted(TOOL_CATALOG.values(), key=lambda t: t["name"]),
                        "banned": sorted(BANNED_CAPABILITIES),
                    },
                )
                return

            if path == "/api/providers":
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "providers": wizard.probe_local_providers()},
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            try:
                body = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return

            if path == "/frame":
                status, reply = route_frame(body, bridge)
                self._send_json(status, reply)
                return

            if path == "/api/voice/route":
                transcript = str(body.get("transcript", ""))
                mode = str(body.get("mode", "auto"))
                wake_word = str(body.get("wake_word", "dost"))
                self._send_json(HTTPStatus.OK, {"ok": True, **route_utterance(transcript, mode=mode, wake_word=wake_word)})
                return

            if path == "/api/memory/add":
                content = str(body.get("content", "")).strip()
                if not content:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "content is required"})
                    return
                session_id = str(body.get("session_id", "desktop"))
                role = str(body.get("role", "user"))
                with db_lock, MindStore(db_path) as store:
                    row_id = store.add_message(session_id, role, content)
                self._send_json(HTTPStatus.OK, {"ok": True, "id": row_id})
                return

            if path == "/api/memory/search":
                query = str(body.get("query", ""))
                limit = int(body.get("limit", 10))
                with db_lock, MindStore(db_path) as store:
                    hits = store.search_fts(query, limit=limit)
                self._send_json(HTTPStatus.OK, {"ok": True, "hits": hits})
                return

            if path == "/api/panic":
                reason = str(body.get("reason", "UI Panic Button"))
                bridge.trigger_panic_abort(reason)
                self._send_json(HTTPStatus.OK, {"ok": True, "panicked": True, "reason": reason})
                return

            if path == "/api/panic/reset":
                bridge.reset_panic()
                self._send_json(HTTPStatus.OK, {"ok": True, "panicked": False})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    try:
        return ThreadingHTTPServer((host, port), DostHandler)
    except OSError:
        # Fall back to an available ephemeral port if default port is already in use
        return ThreadingHTTPServer((host, 0), DostHandler)


def _open_app_window(url: str) -> None:
    """Prefers Edge/Chrome app-mode for a native desktop window; falls back to browser."""
    if sys.platform == "win32":
        for candidate in ("msedge", "chrome"):
            exe = shutil.which(candidate)
            if exe:
                try:
                    subprocess.Popen([exe, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                except OSError:
                    pass
    webbrowser.open(url)


def _run_self_test() -> int:
    import tempfile
    import urllib.request

    with tempfile.TemporaryDirectory() as tmp:
        server = create_server(port=0, state_dir=pathlib.Path(tmp))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                assert data["ok"] is True and data["toolCount"] == 51
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                html = resp.read().decode("utf-8")
                assert "Dost" in html
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/frame",
                data=json.dumps({
                    "v": "1.0",
                    "id": "self-1",
                    "ts": _now_iso(),
                    "type": "req",
                    "method": "tool.invoke",
                    "params": {"capability": "hot_load_self_modifying_python"},
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                reply = json.loads(resp.read().decode("utf-8"))
                assert reply["ok"] is False and reply["error"]["code"] == "SECURITY_BLOCKED"
        finally:
            server.shutdown()
            server.server_close()

    print("PASS — DostAssistant desktop launcher self-test succeeded.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Dost Assistant v1.0.0 Desktop Launcher")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Loopback port (default: 18789)")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the HUD window")
    parser.add_argument("--self-test", action="store_true", help="Run smoke test and exit")
    args = parser.parse_args()

    if args.self_test:
        return _run_self_test()

    server = create_server(port=args.port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}"

    print("=" * 56)
    print(f"  Dost Assistant v{APP_VERSION}  (Loopback Desktop Launcher)")
    print(f"  HUD URL : {url}")
    print(f"  Health  : {url}/health")
    print(f"  Tools   : {url}/api/tools  ({len(TOOL_CATALOG)} tools loaded)")
    print(f"  State   : {_dost_home()}")
    print("  Press Ctrl+C to stop.")
    print("=" * 56)

    if not args.no_browser:
        threading.Timer(0.4, _open_app_window, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Dost Assistant...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
