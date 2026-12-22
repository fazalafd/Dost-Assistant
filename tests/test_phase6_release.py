import importlib.util
import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "services" / "mind-py"))
from mind_py.eval_gate import paired_permutation_gate

_cat_spec = importlib.util.spec_from_file_location(
    "verify_catalog", REPO_ROOT / "packages" / "plugin-catalog" / "verify_catalog.py"
)
verify_catalog = importlib.util.module_from_spec(_cat_spec)
_cat_spec.loader.exec_module(verify_catalog)

_pkg_spec = importlib.util.spec_from_file_location(
    "package_release", REPO_ROOT / "scripts" / "package_release.py"
)
package_release = importlib.util.module_from_spec(_pkg_spec)
_pkg_spec.loader.exec_module(package_release)


class TestPhase6Release(unittest.TestCase):
    def test_plugin_catalog_accepts_pinned_shas_and_rejects_floating_refs(self):
        cfg_path = REPO_ROOT / "configs" / "plugin-catalog.json"
        self.assertEqual(verify_catalog.validate_catalog_file(cfg_path), [])

        bad = {
            "entries": [
                {
                    "id": "bad-plugin",
                    "tier": "community",
                    "commit": "main",
                    "platforms": ["linux"],
                }
            ]
        }
        errs = verify_catalog.validate_catalog(bad)
        self.assertEqual(len(errs), 1)
        self.assertIn("40-char", errs[0])

    def test_skill_evolution_holdout_gate_paired_permutation(self):
        # 6 clean wins -> exact p = 1/64 = 0.0156 < 0.05
        good = paired_permutation_gate([0.5, 0.4, 0.6, 0.3, 0.5, 0.4], [0.9, 0.8, 0.9, 0.7, 0.8, 0.9])
        self.assertTrue(good["improved"])
        self.assertLess(good["p_value"], 0.05)

        # Mixed / noisy -> rejected
        noisy = paired_permutation_gate([0.6, 0.7, 0.5, 0.6], [0.6, 0.6, 0.6, 0.6])
        self.assertFalse(noisy["improved"])

        # Negative gain -> rejected
        worse = paired_permutation_gate([0.8, 0.9], [0.5, 0.6])
        self.assertFalse(worse["improved"])

    def test_cross_platform_manifests_disable_windows_only_tools_on_unix(self):
        win = package_release.build_platform_manifest("windows")
        self.assertEqual(win["enabledToolCount"], 51)
        self.assertEqual(win["disabledWindowsOnlyTools"], [])

        mac = package_release.build_platform_manifest("macos")
        self.assertEqual(mac["enabledToolCount"], 49)
        self.assertIn("shell.powershell", mac["disabledWindowsOnlyTools"])
        self.assertIn("os.registry_write", mac["disabledWindowsOnlyTools"])


if __name__ == "__main__":
    unittest.main()
