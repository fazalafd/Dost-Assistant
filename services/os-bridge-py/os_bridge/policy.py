"""Centralized fail-closed 3-tier security policy engine for os-bridge-py."""
from __future__ import annotations

BANNED_CAPABILITIES: frozenset[str] = frozenset({
    "hot_load_self_modifying_python",
    "unpinned_remote_script_exec",
    "silent_voice_buffer_exfiltration",
})

TIER_ORDER = {
    "auto_safe": 1,
    "user_confirm": 2,
    "biometric_lock": 3,
    "banned": 99,
}


def classify_tool(tool_name: str, catalog: dict[str, dict]) -> str:
    """Returns risk tier for a tool; unknown tools fail closed to user_confirm."""
    if tool_name in BANNED_CAPABILITIES:
        return "banned"
    spec = catalog.get(tool_name)
    if not spec:
        return "user_confirm"
    return str(spec["tier"])
