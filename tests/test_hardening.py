"""Regression tests for production-hardening fixes across Python services."""
from __future__ import annotations

import importlib.util
import pathlib
import sys
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "mind-py"))
sys.path.insert(0, str(ROOT / "services" / "os-bridge-py"))

from mind_py.store import MindStore
from mind_py.skill_writer import promote_draft_skill, write_draft_skill
from os_bridge.bridge import OsToolBridge, SecurityDeniedError

_wizard_spec = importlib.util.spec_from_file_location("dost_wizard", ROOT / "apps" / "tray-wizard" / "wizard.py")
wizard = importlib.util.module_from_spec(_wizard_spec)
_wizard_spec.loader.exec_module(wizard)


class TestHardeningFixes(unittest.TestCase):
    def test_fts5_search_sanitizes_special_chars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with MindStore(pathlib.Path(tmp) / "mind.sqlite") as store:
                store.add_message("s1", "user", "Check error-code 404 on gateway:dev")
                # None of these should raise sqlite3.OperationalError
                self.assertEqual(store.search_fts('error-code "unclosed OR NOT : *'), [])
                self.assertEqual(store.search_fts("   "), [])
                hits = store.search_fts("error-code")
                self.assertEqual(len(hits), 1)

    def test_skill_writer_escapes_yaml_and_scopes_promotion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            draft_path = write_draft_skill(
                tmp,
                name="Safe Skill",
                description='Contains "quotes"\nstatus: active',
                steps=["Do step one", "Note: example line status: draft stays intact"],
                source_session='sess:"1"\ninjected: true',
            )
            draft_text = draft_path.read_text(encoding="utf-8")
            self.assertIn('description: "Contains \\"quotes\\"\\nstatus: active"', draft_text)
            self.assertIn('source_session: "sess:\\"1\\"\\ninjected: true"', draft_text)

            active_path = promote_draft_skill(tmp, "safe-skill", approved_by='admin "qa"')
            active_text = active_path.read_text(encoding="utf-8")
            self.assertIn("status: active", active_text.split("---")[1])
            self.assertIn('approved_by: "admin \\"qa\\""', active_text.split("---")[1])
            # Body text must remain untouched
            self.assertIn("status: draft stays intact", active_text)

    def test_wizard_escapes_yaml_and_blocks_file_scheme(self) -> None:
        yaml_text = wizard.render_dost_yaml(
            provider='ollama"\nmalicious: true',
            endpoint="http://127.0.0.1:11434",
            mic_device='mic "1"',
            wake_word='dost\nfoo: bar',
        )
        self.assertIn('default_local_provider: "ollama\\"\\nmalicious: true"', yaml_text)
        self.assertIn('wake_word: "dost\\nfoo: bar"', yaml_text)
        self.assertFalse(wizard._default_probe("file:///etc/passwd"))

    def test_os_bridge_handlers_and_thread_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bridge = OsToolBridge(pathlib.Path(tmp) / "audit.jsonl")

            # Banned / unknown handler registration rejected
            with self.assertRaises(SecurityDeniedError):
                bridge.register_handler("hot_load_self_modifying_python", lambda p: p)
            with self.assertRaises(SecurityDeniedError):
                bridge.register_handler("does.not_exist", lambda p: p)

            # Default remains dryRun=True when unregistered
            dry = bridge.invoke("time.local")
            self.assertTrue(dry["dryRun"])

            # Registered handler executes cleanly
            bridge.register_handler("time.local", lambda p: {"tz": p.get("tz", "UTC")})
            live = bridge.invoke("time.local", {"tz": "PKT"})
            self.assertFalse(live["dryRun"])
            self.assertEqual(live["output"], {"tz": "PKT"})

            # One-time token consumed exactly once under concurrent threads
            bridge.register_approval("tok-race", "window.focus")
            outcomes: list[bool] = []
            lock = threading.Lock()

            def worker() -> None:
                try:
                    bridge.invoke("window.focus", approval_token="tok-race")
                    ok = True
                except SecurityDeniedError:
                    ok = False
                with lock:
                    outcomes.append(ok)

            threads = [threading.Thread(target=worker) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(outcomes.count(True), 1)
            self.assertEqual(outcomes.count(False), 7)


if __name__ == "__main__":
    unittest.main()
