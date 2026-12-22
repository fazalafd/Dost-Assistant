/**
 * Stateless WebSocket event reducer for Dost's 60 FPS Holographic HUD.
 * Consumes canonical Dost v1.0 frames (`hud.state`, `approval.ask`, `approval.reply`,
 * `sidecar.fault`) without holding filesystem, shell, or tool-execution privileges.
 */
export const VALID_HUD_MODES = [
  "idle",
  "listening",
  "thinking",
  "approval",
  "speaking",
  "locked",
];

export function createInitialHudState() {
  return {
    mode: "idle",
    lowPower: false,
    targetFps: 60,
    caption: "Standby — say 'Dost' or press Push-to-Talk",
    pendingApproval: null,
    faults: [],
    lastFrameId: null,
  };
}

export function reduceHudFrame(state, frame) {
  if (!frame || typeof frame !== "object") return state;
  const next = {
    ...state,
    faults: [...state.faults],
    lastFrameId: frame.id ?? state.lastFrameId,
  };

  if (frame.type === "event" && frame.event === "hud.state") {
    const mode = String(frame.data?.mode ?? "idle");
    if (VALID_HUD_MODES.includes(mode)) {
      next.mode = mode;
      if (typeof frame.data?.caption === "string") {
        next.caption = frame.data.caption;
      }
      if (mode !== "approval") {
        next.pendingApproval = null;
      }
    }
    return next;
  }

  if (frame.type === "approval.ask") {
    next.mode = "approval";
    next.pendingApproval = {
      approvalId: frame.approvalId,
      capability: frame.capability,
      riskTier: frame.riskTier,
      summary: frame.summary,
      timeoutSeconds: frame.timeoutSeconds ?? 15,
      defaultAction: "deny",
    };
    next.caption = `Approval required: ${frame.capability}`;
    return next;
  }

  if (frame.type === "approval.reply") {
    if (state.pendingApproval && frame.approvalId === state.pendingApproval.approvalId) {
      next.pendingApproval = null;
      next.mode = frame.decision === "deny" ? "idle" : "thinking";
      next.caption =
        frame.decision === "deny"
          ? `Action denied (${frame.responder})`
          : `Approved via ${frame.responder}`;
    }
    return next;
  }

  if (frame.type === "event" && frame.event === "sidecar.fault") {
    const service = String(frame.data?.service ?? "unknown");
    const reason = String(frame.data?.reason ?? "restarting");
    const filtered = next.faults.filter((f) => f.service !== service);
    if (frame.data?.resolved) {
      next.faults = filtered;
    } else {
      filtered.push({ service, reason });
      next.faults = filtered;
    }
    // Fault isolation: never drop out of active voice/HUD mode
    return next;
  }

  return next;
}

export function setLowPowerMode(state, enabled) {
  return {
    ...state,
    lowPower: Boolean(enabled),
    targetFps: enabled ? 10 : 60,
  };
}
