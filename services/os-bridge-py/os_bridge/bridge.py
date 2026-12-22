"""Quarantined execution harness enforcing approval gates, audit logs, and panic abort."""
from __future__ import annotations

import json
import pathlib
import threading
from datetime import datetime, timezone
from typing import Any

from .policy import BANNED_CAPABILITIES, classify_tool
from .registry import TOOL_CATALOG


class SecurityDeniedError(PermissionError):
    """Raised when a tool invocation violates Dost's 3-tier risk policy."""


class PanicAbortError(RuntimeError):
    """Raised when the global hardware panic hotkey (Ctrl+Alt+Esc) is engaged."""


class OsToolBridge:
    """
    Isolated OS tool adapter with zero direct access to the LLM runtime.
    All 51 tools must pass policy checks and write to an append-only audit log.
    """

    def __init__(self, audit_log_path: str | pathlib.Path) -> None:
        self.audit_log_path = pathlib.Path(audit_log_path)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._panic_event = threading.Event()
        self._panic_reason: str | None = None
        self._valid_tokens: dict[str, tuple[str, bool]] = {}  # token -> (tool_name, biometric_verified)

    def register_approval(
        self,
        token: str,
        tool_name: str,
        biometric_verified: bool = False,
    ) -> None:
        """Records a Gateway-issued one-time approval token."""
        if not token:
            raise ValueError("Approval token cannot be empty")
        self._valid_tokens[token] = (tool_name, bool(biometric_verified))

    def trigger_panic_abort(self, reason: str = "Ctrl+Alt+Esc") -> None:
        """Engages global kill switch, revoking all approval tokens immediately."""
        self._panic_reason = reason
        self._panic_event.set()
        self._valid_tokens.clear()
        self._audit("panic_abort", "system", "security_event", f"aborted:{reason}")

    def reset_panic(self) -> None:
        self._panic_event.clear()
        self._panic_reason = None
        self._audit("panic_reset", "system", "security_event", "reset")

    @property
    def is_aborted(self) -> bool:
        return self._panic_event.is_set()

    def _audit(self, event: str, tool: str, tier: str, outcome: str) -> None:
        rec = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "tool": tool,
            "tier": tier,
            "outcome": outcome,
        }
        with self.audit_log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec) + "\n")

    def invoke(
        self,
        tool_name: str,
        params: dict[str, Any] | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        if self._panic_event.is_set():
            self._audit("invoke", tool_name, "locked", "denied:panic_abort")
            raise PanicAbortError(f"os-bridge-py halted by panic abort ({self._panic_reason})")

        # Hard-block permanently banned capabilities regardless of token or biometrics
        if tool_name in BANNED_CAPABILITIES:
            self._audit("invoke", tool_name, "banned", "denied:banned")
            raise SecurityDeniedError(f"Capability '{tool_name}' is permanently banned by Dost policy.")

        tier = classify_tool(tool_name, TOOL_CATALOG)

        if tool_name not in TOOL_CATALOG:
            self._audit("invoke", tool_name, tier, "denied:unknown_tool")
            raise SecurityDeniedError(f"Unknown tool '{tool_name}' rejected (fail-closed).")

        if tier == "auto_safe":
            self._audit("invoke", tool_name, tier, "allowed:auto_safe")
            return {
                "ok": True,
                "tool": tool_name,
                "tier": tier,
                "dryRun": True,
                "params": params or {},
            }

        # Tier 2 and Tier 3 require a valid one-time approval token bound to this exact tool
        if not approval_token or approval_token not in self._valid_tokens:
            self._audit("invoke", tool_name, tier, "denied:missing_approval")
            raise SecurityDeniedError(f"Tool '{tool_name}' ({tier}) requires an explicit approval token.")

        approved_tool, bio_ok = self._valid_tokens[approval_token]
        if approved_tool != tool_name:
            self._audit("invoke", tool_name, tier, "denied:token_tool_mismatch")
            raise SecurityDeniedError(f"Approval token not valid for tool '{tool_name}'.")

        if tier == "biometric_lock" and not bio_ok:
            self._audit("invoke", tool_name, tier, "denied:biometric_required")
            raise SecurityDeniedError(f"Tool '{tool_name}' requires Face ID / biometric verification.")

        # Consume one-time token on successful authorization
        self._valid_tokens.pop(approval_token, None)
        self._audit("invoke", tool_name, tier, "allowed:approved")
        return {
            "ok": True,
            "tool": tool_name,
            "tier": tier,
            "dryRun": True,
            "params": params or {},
        }
