#!/usr/bin/env python3
"""Cross-platform release manifest generator for Dost v1.0.0."""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "os-bridge-py"))
from os_bridge import TOOL_CATALOG

WINDOWS_ONLY_TOOLS = {"shell.powershell", "os.registry_write"}


def build_platform_manifest(platform: str) -> dict:
    enabled = []
    disabled = []
    for name in sorted(TOOL_CATALOG):
        if platform != "windows" and name in WINDOWS_ONLY_TOOLS:
            disabled.append(name)
        else:
            enabled.append(name)
    return {
        "product": "Dost",
        "version": "1.0.0",
        "platform": platform,
        "enabledToolCount": len(enabled),
        "disabledWindowsOnlyTools": disabled,
        "zeroJsonOnboarding": True,
        "gatewayProtocol": "1.0",
    }


def main() -> int:
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(exist_ok=True)
    for plat in ("windows-x64", "macos-arm64", "linux-x64"):
        key = "windows" if plat.startswith("windows") else plat.split("-")[0]
        manifest = build_platform_manifest(key)
        manifest["target"] = plat
        (dist_dir / f"dost-1.0.0-{plat}.manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )
    print("Generated 3 platform release manifests in dist/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
