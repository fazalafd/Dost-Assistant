"""Quarantined 51-tool OS & hardware catalog (Ultron surface, Dost-gated)."""
from __future__ import annotations

from typing import Any

# Batch A: 20 Tier 1 (Auto-Safe) read-only / HUD / telemetry tools
_TIER_1_TOOLS = [
    "ocr.screenshot", "hud.animate", "hud.notify", "vision.hand_gesture",
    "telemetry.cpu", "telemetry.ram", "telemetry.gpu", "telemetry.battery",
    "telemetry.disk", "telemetry.thermal", "display.list_monitors",
    "audio.list_devices", "audio.volume_read", "clipboard.read_optin",
    "time.local", "power.status", "network.ip_local", "network.ping_gateway",
    "camera.frame_hash", "system.uptime",
]

# Batch B: 19 Tier 2 (User Confirm) workspace / LAN / BLE / IoT tools
_TIER_2_TOOLS = [
    "window.orchestrate", "window.move", "window.tile", "window.focus",
    "window.minimize_all", "net.scan_lan", "net.scan_ports", "net.scan_ble",
    "net.rf_probe", "iot.lighting_set", "iot.lighting_scene", "iot.plug_toggle",
    "iot.thermostat_set", "media.play_pause", "audio.volume_set",
    "audio.mute_toggle", "display.brightness_set", "bluetooth.pair",
    "repo.write_cwd",
]

# Batch C: 12 Tier 3 (Biometric Lock) privileged OS / shell / automation tools
_TIER_3_TOOLS = [
    "shell.exec", "shell.powershell", "input.bezier_mouse",
    "input.keyboard_type", "input.hotkey_send", "os.system_settings",
    "os.registry_write", "os.service_restart", "os.firewall_rule",
    "credentials.keychain_read", "process.kill", "power.shutdown_reboot",
]

TOOL_CATALOG: dict[str, dict[str, Any]] = {}

for _name in _TIER_1_TOOLS:
    TOOL_CATALOG[_name] = {"name": _name, "tier": "auto_safe", "batch": "A"}
for _name in _TIER_2_TOOLS:
    TOOL_CATALOG[_name] = {"name": _name, "tier": "user_confirm", "batch": "B"}
for _name in _TIER_3_TOOLS:
    TOOL_CATALOG[_name] = {"name": _name, "tier": "biometric_lock", "batch": "C"}

assert len(TOOL_CATALOG) == 51, f"Expected 51 tools, got {len(TOOL_CATALOG)}"


def get_tool_spec(tool_name: str) -> dict[str, Any] | None:
    return TOOL_CATALOG.get(tool_name)
