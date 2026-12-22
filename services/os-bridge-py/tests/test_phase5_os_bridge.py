import json
import pathlib
import sys
import tempfile
import time
import unittest

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from os_bridge import (
    BANNED_CAPABILITIES,
    TOOL_CATALOG,
    OsToolBridge,
    SecurityDeniedError,
    PanicAbortError,
)


class TestPhase5OsBridge(unittest.TestCase):
    def test_catalog_contains_51_classified_tools(self):
        self.assertEqual(len(TOOL_CATALOG), 51)
        counts = {"auto_safe": 0, "user_confirm": 0, "biometric_lock": 0}
        for spec in TOOL_CATALOG.values():
            counts[spec["tier"]] += 1
        self.assertEqual(counts["auto_safe"], 20)
        self.assertEqual(counts["user_confirm"], 19)
        self.assertEqual(counts["biometric_lock"], 12)

    def test_banned_capabilities_blocked_even_with_biometric_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = OsToolBridge(pathlib.Path(tmp) / "audit.log")
            for cap in BANNED_CAPABILITIES:
                bridge.register_approval("tok-override", cap, biometric_verified=True)
                with self.assertRaises(SecurityDeniedError):
                    bridge.invoke(cap, approval_token="tok-override")

    def test_tier2_and_tier3_enforce_one_time_tokens_and_biometrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = OsToolBridge(pathlib.Path(tmp) / "audit.log")

            # Tier 1 runs without prompt
            res = bridge.invoke("ocr.screenshot")
            self.assertTrue(res["ok"])
            self.assertEqual(res["tier"], "auto_safe")

            # Tier 2 blocked without token
            with self.assertRaises(SecurityDeniedError):
                bridge.invoke("iot.lighting_set", {"scene": "focus"})

            # Tier 2 allowed once with token, then replay rejected
            bridge.register_approval("tok-t2", "iot.lighting_set", biometric_verified=False)
            self.assertTrue(bridge.invoke("iot.lighting_set", approval_token="tok-t2")["ok"])
            with self.assertRaises(SecurityDeniedError):
                bridge.invoke("iot.lighting_set", approval_token="tok-t2")

            # Tier 3 blocked if biometric_verified=False
            bridge.register_approval("tok-nobio", "shell.powershell", biometric_verified=False)
            with self.assertRaises(SecurityDeniedError):
                bridge.invoke("shell.powershell", approval_token="tok-nobio")

            # Tier 3 allowed with biometric_verified=True
            bridge.register_approval("tok-bio", "input.bezier_mouse", biometric_verified=True)
            self.assertTrue(bridge.invoke("input.bezier_mouse", approval_token="tok-bio")["ok"])

            # Token bound to one tool cannot be reused for another
            bridge.register_approval("tok-mismatch", "iot.lighting_set", biometric_verified=True)
            with self.assertRaises(SecurityDeniedError):
                bridge.invoke("shell.exec", approval_token="tok-mismatch")

    def test_unknown_tool_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = OsToolBridge(pathlib.Path(tmp) / "audit.log")
            with self.assertRaises(SecurityDeniedError):
                bridge.invoke("rogue.arbitrary_exec")

    def test_panic_abort_halts_bridge_under_250ms_and_audits(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_path = pathlib.Path(tmp) / "audit.log"
            bridge = OsToolBridge(audit_path)
            bridge.register_approval("tok-live", "shell.exec", biometric_verified=True)

            t0 = time.perf_counter()
            bridge.trigger_panic_abort("Ctrl+Alt+Esc")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 250.0)
            self.assertTrue(bridge.is_aborted)

            with self.assertRaises(PanicAbortError):
                bridge.invoke("shell.exec", approval_token="tok-live")

            lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(any(l["event"] == "panic_abort" for l in lines))
            self.assertTrue(any(l["outcome"] == "denied:panic_abort" for l in lines))


if __name__ == "__main__":
    unittest.main()
