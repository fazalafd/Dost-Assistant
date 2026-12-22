import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
VOICE_ROOT = REPO_ROOT / "services" / "voice-py"
if str(VOICE_ROOT) not in sys.path:
    sys.path.insert(0, str(VOICE_ROOT))

from voice_py import route_utterance, build_voice_request_frame

# Load wizard.py cleanly from apps/tray-wizard/
_wizard_spec = importlib.util.spec_from_file_location(
    "dost_wizard", REPO_ROOT / "apps" / "tray-wizard" / "wizard.py"
)
wizard = importlib.util.module_from_spec(_wizard_spec)
_wizard_spec.loader.exec_module(wizard)


class TestPhase3VoiceAndWizard(unittest.TestCase):
    def test_probe_local_providers_detects_available_and_handles_offline(self):
        mock_up = {"http://127.0.0.1:11434/api/tags", "http://127.0.0.1:8080/v1/models"}
        res = wizard.probe_local_providers(probe_fn=lambda url: url in mock_up)
        self.assertTrue(res["ollama"]["available"])
        self.assertFalse(res["lm_studio"]["available"])
        self.assertTrue(res["llama_cpp"]["available"])

    def test_download_progress_and_zero_json_yaml_generation(self):
        prog = wizard.format_download_progress(
            transferred_bytes=50 * 1024 * 1024,
            total_bytes=100 * 1024 * 1024,
            speed_bps=10 * 1024 * 1024,
        )
        self.assertEqual(prog["percent"], 50.0)
        self.assertEqual(prog["eta_seconds"], 5.0)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = pathlib.Path(tmp) / "default.dost.yaml"
            wizard.save_wizard_config(
                cfg_path,
                provider="ollama",
                endpoint="http://127.0.0.1:11434",
                mic_device="USB Condenser Mic",
                wake_word="Dost",
                low_power_on_battery=True,
            )
            text = cfg_path.read_text(encoding="utf-8")
            self.assertIn('default_local_provider: "ollama"', text)
            self.assertIn('mic_device: "USB Condenser Mic"', text)
            self.assertIn('wake_word: "dost"', text)
            self.assertIn("low_power_on_battery: true", text)

    def test_wake_word_and_ptt_dictation_routing(self):
        r1 = route_utterance("Dost, check the test suite")
        self.assertEqual(r1["route"], "gateway_request")
        self.assertEqual(r1["command"], "check the test suite")

        r2 = route_utterance("Hey can you help me Dost inspect this error", mode="auto")
        self.assertEqual(r2["route"], "gateway_request")
        self.assertEqual(r2["command"], "Hey can you help me inspect this error")

        r3 = route_utterance("Send this paragraph straight to my editor.", mode="ptt")
        self.assertEqual(r3["route"], "cursor_dictation")
        self.assertFalse(r3["wake_word_detected"])

        r4 = route_utterance("just background chatter", mode="auto")
        self.assertEqual(r4["route"], "ignore")

    def test_voice_ocr_frame_matches_phase0_protocol_schema(self):
        schema_path = REPO_ROOT / "packages" / "protocol" / "schemas" / "dost-frame.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        frame = build_voice_request_frame(
            transcript="Explain this stack trace",
            ocr_text="TypeError: undefined is not a function",
            active_window="VS Code",
            session_id="sess-voice-1",
        )
        for req in schema["required"]:
            self.assertIn(req, frame)
        self.assertEqual(frame["v"], "1.0")
        self.assertEqual(frame["type"], "req")
        self.assertEqual(frame["method"], "voice.command")
        self.assertEqual(frame["source"], "voice-py")
        self.assertTrue(frame["params"]["offline"])


if __name__ == "__main__":
    unittest.main()
