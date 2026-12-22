import {
  DOST_PROTOCOL_VERSION,
  classifyCapability,
  type ApprovalAskFrame,
  type DostFrame,
  type ResponseFrame,
} from "../../../packages/protocol/src/index.js";
import { resolveEnv } from "../../../packages/clawhub-shim/src/index.js";

/**
 * Canonical Dost v1.0 Gateway frame router implementing handshake,
 * request validation, and fail-closed 3-tier risk approval dispatch.
 */
export function handleFrame(frame: DostFrame): ResponseFrame | ApprovalAskFrame {
  const now = new Date().toISOString();

  if (!frame || typeof frame !== "object" || frame.v !== DOST_PROTOCOL_VERSION || !frame.id) {
    return {
      v: DOST_PROTOCOL_VERSION,
      id: typeof (frame as { id?: unknown })?.id === "string" ? (frame as { id: string }).id : "unknown",
      ts: now,
      type: "res",
      ok: false,
      error: {
        code: "INVALID_FRAME",
        message: `Expected Dost protocol v${DOST_PROTOCOL_VERSION} frame with id and type.`,
        retryable: false,
      },
    };
  }

  if (frame.type === "handshake") {
    return {
      v: DOST_PROTOCOL_VERSION,
      id: frame.id,
      ts: now,
      type: "res",
      ok: true,
      result: {
        gateway: "dost-gateway",
        version: "1.0.0",
        roleAccepted: frame.role,
        homeDir: resolveEnv("HOME") ?? "~/.dost",
      },
    };
  }

  if (frame.type === "req" && frame.method === "tool.invoke") {
    const capability = String(frame.params?.capability ?? "");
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
