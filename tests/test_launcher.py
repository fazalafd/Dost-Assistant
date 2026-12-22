"""Unit tests for the standalone Dost Assistant desktop launcher."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("dost_launcher", ROOT / "apps" / "desktop-app" / "dost_launcher.py")
launcher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launcher)


def _post_json(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


class TestDesktopLauncher(unittest.TestCase):
    def test_launcher_endpoints_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = launcher.create_server(port=0, state_dir=pathlib.Path(tmp))
            port = server.server_address[1]
            base = f"http://127.0.0.1:{port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. HUD HTML
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("Dost", resp.read().decode("utf-8"))

                # 2. Health
                with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:
                    health = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(health["ok"])
                    self.assertEqual(health["toolCount"], 51)
                    self.assertFalse(health["panicked"])

                # 3. Tools catalog
                with urllib.request.urlopen(f"{base}/api/tools", timeout=5) as resp:
                    tools = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(tools["count"], 51)
                    self.assertGreaterEqual(len(tools["banned"]), 3)

                # 4. Frame routing: banned, approval_ask, auto_safe, invalid
                status, banned = _post_json(f"{base}/frame", {
                    "v": "1.0",
                    "id": "f1",
                    "type": "req",
                    "method": "tool.invoke",
                    "params": {"capability": "hot_load_self_modifying_python"},
                })
                self.assertEqual(status, 200)
                self.assertFalse(banned["ok"])
                self.assertEqual(banned["error"]["code"], "SECURITY_BLOCKED")

                _, ask = _post_json(f"{base}/frame", {
                    "v": "1.0",
                    "id": "f2",
                    "type": "req",
                    "method": "tool.invoke",
                    "params": {"capability": "shell.exec"},
                })
                self.assertEqual(ask["type"], "approval.ask")
                self.assertEqual(ask["riskTier"], "biometric_lock")
                self.assertEqual(ask["defaultAction"], "deny")

                _, safe = _post_json(f"{base}/frame", {
                    "v": "1.0",
                    "id": "f3",
                    "type": "req",
                    "method": "tool.invoke",
                    "params": {"capability": "time.local"},
                })
                self.assertTrue(safe["ok"])
                self.assertEqual(safe["result"]["tool"], "time.local")

                bad_status, _ = _post_json(f"{base}/frame", {"v": "0.9"})
                self.assertEqual(bad_status, 400)

                # 5. Voice routing
                _, voice = _post_json(f"{base}/api/voice/route", {"transcript": "Dost open notes"})
                self.assertEqual(voice["route"], "gateway_request")
                self.assertTrue(voice["wake_word_detected"])

                # 6. Memory add & search (including special FTS5 chars)
                _, added = _post_json(f"{base}/api/memory/add", {"content": "Laptop EXE test ready"})
                self.assertTrue(added["ok"])
                _, found = _post_json(f"{base}/api/memory/search", {"query": "Laptop EXE"})
                self.assertEqual(len(found["hits"]), 1)

                # 7. Panic abort & reset
                _, panic = _post_json(f"{base}/api/panic", {"reason": "test"})
                self.assertTrue(panic["panicked"])
                _, blocked = _post_json(f"{base}/frame", {
                    "v": "1.0",
                    "id": "f4",
                    "type": "req",
                    "method": "tool.invoke",
                    "params": {"capability": "time.local"},
                })
                self.assertFalse(blocked["ok"])
                self.assertEqual(blocked["error"]["code"], "PANIC_ABORT")
                _, reset = _post_json(f"{base}/api/panic/reset", {})
                self.assertFalse(reset["panicked"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
