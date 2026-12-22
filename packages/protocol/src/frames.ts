import type { RiskTier } from "./risk.js";

export const DOST_PROTOCOL_VERSION = "1.0" as const;

export type DostClientRole =
  | "gateway"
  | "desktop-hud"
  | "tray-wizard"
  | "mind-py"
  | "voice-py"
  | "os-bridge-py"
  | "channel-worker"
  | "cli";

export interface DostBaseFrame {
  v: typeof DOST_PROTOCOL_VERSION;
  id: string;
  ts: string; // ISO-8601 UTC timestamp
}

export interface HandshakeFrame extends DostBaseFrame {
  type: "handshake";
  role: DostClientRole;
  clientVersion: string;
  capabilities: string[];
  token?: string;
}

export interface RequestFrame<P = Record<string, unknown>> extends DostBaseFrame {
  type: "req";
  method: string;
  params: P;
  sessionId?: string;
  source?: DostClientRole;
}

export interface ResponseFrame<R = Record<string, unknown>> extends DostBaseFrame {
  type: "res";
  ok: boolean;
  result?: R;
  error?: {
    code: string;
    message: string;
    retryable?: boolean;
  };
}

export interface EventFrame<D = Record<string, unknown>> extends DostBaseFrame {
  type: "event";
  event:
    | "hud.state"
    | "voice.transcript"
    | "agent.thinking"
    | "tool.started"
    | "tool.completed"
    | "sidecar.fault"
    | "security.blocked";
  data: D;
}

export interface ApprovalAskFrame extends DostBaseFrame {
  type: "approval.ask";
  approvalId: string;
  capability: string;
  riskTier: Exclude<RiskTier, "auto_safe" | "banned">;
  summary: string;
  previewDiff?: string;
  timeoutSeconds: number;
  defaultAction: "deny";
}

export interface ApprovalReplyFrame extends DostBaseFrame {
  type: "approval.reply";
  approvalId: string;
  decision: "approve_once" | "approve_session" | "deny";
  biometricVerified?: boolean;
  responder: "hud" | "tray" | "voice" | "timeout";
}

export type DostFrame =
  | HandshakeFrame
  | RequestFrame
  | ResponseFrame
  | EventFrame
  | ApprovalAskFrame
  | ApprovalReplyFrame;
