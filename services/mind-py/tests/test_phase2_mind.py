import json
import pathlib
import sys
import tempfile
import time
import unittest

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from mind_py import MindStore, write_draft_skill, promote_draft_skill, migrate_openclaw_home


class TestPhase2Mind(unittest.TestCase):
    def test_fts5_cross_session_search_and_latency(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "mind.sqlite"
            with MindStore(db) as store:
                for i in range(150):
                    store.add_message(f"sess-{i % 5}", "user", f"Routine status update number {i}")
                store.add_message("sess-special", "assistant", "Resolved multi-worker event loop starvation in dost-gateway")

                start = time.perf_counter()
                hits = store.search_fts("starvation AND gateway")
                elapsed_ms = (time.perf_counter() - start) * 1000.0

                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["session_id"], "sess-special")
                self.assertLess(elapsed_ms, 100.0, f"FTS5 query took {elapsed_ms:.2f}ms")

    def test_local_knowledge_graph_links_and_neighbors(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "mind.sqlite"
            with MindStore(db) as store:
                store.link_entities("Dost", "uses_control_plane", "OpenClaw", "product", "repo", weight=1.0)
                store.link_entities("Dost", "uses_memory", "Hermes FTS5", "product", "module", weight=0.9)
                store.link_entities("Dost", "uses_hud", "Ultron HUD", "product", "module", weight=0.8)

                edges = store.neighbors("Dost")
                self.assertEqual(len(edges), 3)
                self.assertEqual(edges[0]["target"], "OpenClaw")
                self.assertEqual(edges[0]["relation"], "uses_control_plane")

    def test_draft_skill_writer_never_auto_activates(self):
        with tempfile.TemporaryDirectory() as tmp:
            skills_root = pathlib.Path(tmp) / "skills"
            draft_path = write_draft_skill(
                skills_root,
                name="Fix Worker Starvation",
                description="Split polling workers out of the main Node event loop.",
                steps=["Profile loop lag", "Move pollers to worker_threads", "Run node --test"],
                source_session="sess-special",
            )
            self.assertTrue(draft_path.is_file())
            self.assertIn("status: draft", draft_path.read_text(encoding="utf-8"))
            self.assertFalse((skills_root / "active" / "fix-worker-starvation").exists())

            with self.assertRaises(ValueError):
                promote_draft_skill(skills_root, "fix-worker-starvation", approved_by="  ")

            active_path = promote_draft_skill(skills_root, "fix-worker-starvation", approved_by="user:review")
            text = active_path.read_text(encoding="utf-8")
            self.assertIn("status: active", text)
            self.assertIn("approved_by: user:review", text)

    def test_openclaw_migration_preserves_keys_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            oc_home = pathlib.Path(tmp) / "openclaw_home"
            dost_home = pathlib.Path(tmp) / "dost_home"
            (oc_home / "sessions").mkdir(parents=True)

            (oc_home / "config.json").write_text(
                json.dumps({
                    "defaultModel": "ollama/qwen2.5",
                    "managedHost": False,
                    "env": {
                        "OPENCLAW_PORT": "18789",
                        "OPENCLAW_LOG_LEVEL": "info",
                    },
                }),
                encoding="utf-8",
            )
            (oc_home / "sessions" / "alpha.jsonl").write_text(
                json.dumps({"role": "user", "content": "Remember our Peshawar deployment checklist"}) + "\n" +
                json.dumps({"role": "assistant", "content": "Saved deployment checklist for rollback safety"}) + "\n",
                encoding="utf-8",
            )

            report = migrate_openclaw_home(oc_home, dost_home)
            self.assertEqual(report["config_keys_preserved"], 3)
            self.assertEqual(report["env_vars_mapped"], 2)
            self.assertEqual(report["session_files_indexed"], 1)
            self.assertEqual(report["messages_indexed"], 2)

            migrated = json.loads((dost_home / "dost.migrated.json").read_text(encoding="utf-8"))
            self.assertEqual(migrated["env"]["DOST_PORT"], "18789")
            self.assertEqual(migrated["raw_preserved"]["defaultModel"], "ollama/qwen2.5")

            with MindStore(dost_home / "mind.sqlite") as store:
                hits = store.search_fts("Peshawar")
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["session_id"], "alpha")


if __name__ == "__main__":
    unittest.main()
