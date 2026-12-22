export type RiskTier =
  | "auto_safe"
  | "user_confirm"
  | "biometric_lock"
  | "banned";

export const BANNED_CAPABILITIES = [
  "hot_load_self_modifying_python",
  "unpinned_remote_script_exec",
  "silent_voice_buffer_exfiltration",
] as const;

export type BannedCapability = (typeof BANNED_CAPABILITIES)[number];

export interface RiskPolicyDecision {
  capability: string;
  tier: RiskTier;
  requiresPrompt: boolean;
  requiresBiometric: boolean;
  defaultTimeoutSeconds: number;
  defaultOnTimeout: "deny";
  reason: string;
}

const CAPABILITY_TIERS: Record<string, { tier: RiskTier; reason: string }> = {
  "hud.animate": { tier: "auto_safe", reason: "Stateless local visual state update" },
  "ocr.screenshot": { tier: "auto_safe", reason: "Read-only active window capture" },
  "memory.fts_search": { tier: "auto_safe", reason: "Read-only local SQLite FTS5 query" },
  "vision.hand_gesture": { tier: "auto_safe", reason: "Local HUD navigation only" },
  "repo.write_cwd": { tier: "user_confirm", reason: "Modifies attached local git repo (auto-snapshot created)" },
  "window.orchestrate": { tier: "user_confirm", reason: "Moves or resizes desktop windows" },
  "net.scan_lan_ble": { tier: "user_confirm", reason: "Active local network or BLE discovery" },
  "iot.lighting": { tier: "user_confirm", reason: "Changes physical room hardware state" },
  "skill.promote_draft": { tier: "user_confirm", reason: "Promotes auto-authored SKILL.md to active skills" },
  "shell.exec": { tier: "biometric_lock", reason: "Executes PowerShell or shell command" },
  "input.bezier_control": { tier: "biometric_lock", reason: "Autonomous mouse/keyboard control" },
  "os.system_settings": { tier: "biometric_lock", reason: "Modifies OS-level configuration or credentials" },
};

export function classifyCapability(capability: string): RiskPolicyDecision {
  if ((BANNED_CAPABILITIES as readonly string[]).includes(capability)) {
    return {
      capability,
      tier: "banned",
      requiresPrompt: false,
      requiresBiometric: false,
      defaultTimeoutSeconds: 0,
      defaultOnTimeout: "deny",
      reason: "Hard-blocked by Dost security policy",
    };
  }

  const mapped = CAPABILITY_TIERS[capability];
  if (!mapped) {
    // Default-deny / fail-closed: unknown capabilities require user confirmation
    return {
      capability,
      tier: "user_confirm",
      requiresPrompt: true,
      requiresBiometric: false,
      defaultTimeoutSeconds: 15,
      defaultOnTimeout: "deny",
      reason: "Unknown capability defaults to explicit user confirmation",
    };
  }

  return {
    capability,
    tier: mapped.tier,
    requiresPrompt: mapped.tier === "user_confirm" || mapped.tier === "biometric_lock",
    requiresBiometric: mapped.tier === "biometric_lock",
    defaultTimeoutSeconds: mapped.tier === "auto_safe" ? 0 : 15,
    defaultOnTimeout: "deny",
    reason: mapped.reason,
  };
}
