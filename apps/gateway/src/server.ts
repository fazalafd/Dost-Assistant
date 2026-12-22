import {
  DOST_PROTOCOL_VERSION,
  classifyCapability,
  type ApprovalAskFrame,
  type DostFrame,
  type ResponseFrame,
} from "../../../packages/protocol/src/index.js";
import { resolveEnv } from "../../../packages/clawhub-shim/src/index.js";

/**
 * Phase 0 stub router demonstrating the Dost Gateway control-plane contract.
 * Phase 1 replaces this with the forked OpenClaw WebSocket server + Worker Threads.
 */
export function handleFrame(frame: DostFrame): ResponseFrame | ApprovalAskFrame {
  const now = new Date().toISOString();

  if (frame.type === "handshake") {
    return {
      v: DOST_PROTOCOL_VERSION,
      id: frame.id,
      ts: now,
      type: "res",
      ok: true,
      result: {
        gateway: "dost-gateway",
        version: "0.1.0",
        roleAccepted: frame.role,
        homeDir: resolveEnv("HOME") ?? "~/.dost",
      },
    };
  }

  if (frame.type === "req" && frame.method === "tool.invoke") {
    const capability = String(frame.params.capability ?? "");
    const decision = classifyCapability(capability);

    if (decision.tier === "banned") {
      return {
        v: DOST_PROTOCOL_VERSION,
        id: frame.id,
        ts: now,
        type: "res",
        ok: false,
        error: {
          code: "SECURITY_BLOCKED",
          message: `Capability '${capability}' is banned by Dost policy.`,
          retryable: false,
        },
      };
    }

    if (decision.requiresPrompt) {
      return {
        v: DOST_PROTOCOL_VERSION,
        id: frame.id,
        ts: now,
        type: "approval.ask",
        approvalId: `apr_${frame.id}`,
        capability,
        riskTier: decision.requiresBiometric ? "biometric_lock" : "user_confirm",
        summary: `${capability}: ${decision.reason}`,
        timeoutSeconds: decision.defaultTimeoutSeconds,
        defaultAction: "deny",
      };
    }

    return {
      v: DOST_PROTOCOL_VERSION,
      id: frame.id,
      ts: now,
      type: "res",
      ok: true,
      result: { capability, status: "auto_safe_permitted" },
    };
  }

  return {
    v: DOST_PROTOCOL_VERSION,
    id: frame.id,
    ts: now,
    type: "res",
    ok: true,
    result: { ack: frame.type },
  };
}
