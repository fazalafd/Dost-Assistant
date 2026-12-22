import http from "node:http";
import { resolveEnv } from "../../../packages/clawhub-shim/src/index.mjs";
import { DostWorkerPool } from "./worker-pool.mjs";

const PROTOCOL_VERSION = "1.0";
const BANNED_CAPABILITIES = new Set([
  "hot_load_self_modifying_python",
  "unpinned_remote_script_exec",
  "silent_voice_buffer_exfiltration",
]);

const CAPABILITY_TIERS = {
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

export function classifyCapability(capability) {
  if (BANNED_CAPABILITIES.has(capability)) {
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

export function routeFrame(frame) {
  const now = new Date().toISOString();

  if (!frame || typeof frame !== "object" || frame.v !== PROTOCOL_VERSION || typeof frame.id !== "string" || !frame.id) {
    return {
      v: PROTOCOL_VERSION,
      id: typeof frame?.id === "string" && frame.id ? frame.id : "unknown",
      ts: now,
      type: "res",
      ok: false,
      error: {
        code: "INVALID_FRAME",
        message: `Expected Dost protocol v${PROTOCOL_VERSION} frame with id and type.`,
        retryable: false,
      },
    };
  }

  if (frame.type === "handshake") {
    return {
      v: PROTOCOL_VERSION,
      id: frame.id,
      ts: now,
      type: "res",
      ok: true,
      result: {
        gateway: "dost-gateway",
        version: "1.0.0",
        roleAccepted: frame.role ?? "cli",
        homeDir: resolveEnv("HOME") ?? "~/.dost",
      },
    };
  }

  if (frame.type === "req" && frame.method === "tool.invoke") {
    const capability = String(frame.params?.capability ?? "");
    const decision = classifyCapability(capability);

    if (decision.tier === "banned") {
      return {
        v: PROTOCOL_VERSION,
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
        v: PROTOCOL_VERSION,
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
      v: PROTOCOL_VERSION,
      id: frame.id,
      ts: now,
      type: "res",
      ok: true,
      result: { capability, status: "auto_safe_permitted" },
    };
  }

  return {
    v: PROTOCOL_VERSION,
    id: frame.id,
    ts: now,
    type: "res",
    ok: true,
    result: { ack: frame.type },
  };
}

function sendJson(res, status, body) {
  res.writeHead(status, { "content-type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(body) + "\n");
}

function readJsonBody(req, maxBytes = 1024 * 1024) {
  return new Promise((resolve, reject) => {
    let total = 0;
    const chunks = [];
    req.on("data", (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        reject(Object.assign(new Error("Payload too large"), { statusCode: 413 }));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}"));
      } catch {
        reject(Object.assign(new Error("Invalid JSON body"), { statusCode: 400 }));
      }
    });
    req.on("error", reject);
  });
}

export function createGatewayServer({ workerPool = null } = {}) {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url ?? "/", "http://127.0.0.1");

    if (req.method === "GET" && url.pathname === "/health") {
      const workers = workerPool ? await workerPool.health() : [];
      sendJson(res, 200, {
        ok: true,
        gateway: "dost-gateway",
        version: "1.0.0",
        protocol: PROTOCOL_VERSION,
        workers,
      });
      return;
    }

    if (req.method === "POST" && url.pathname === "/frame") {
      try {
        const frame = await readJsonBody(req);
        const reply = routeFrame(frame);
        const status = reply.type === "res" && reply.ok === false && reply.error?.code === "INVALID_FRAME" ? 400 : 200;
        sendJson(res, status, reply);
      } catch (err) {
        sendJson(res, err?.statusCode ?? 500, {
          ok: false,
          error: { code: "BAD_REQUEST", message: err instanceof Error ? err.message : String(err) },
        });
      }
      return;
    }

    sendJson(res, 404, { ok: false, error: { code: "NOT_FOUND", message: "Route not found" } });
  });
}

const isMain = import.meta.url === `file://${process.argv[1]}`;
if (isMain) {
  const port = Number(process.env.DOST_GATEWAY_PORT ?? process.env.PORT ?? 18789);
  const host = "127.0.0.1"; // Strictly loopback-only by default
  const pool = new DostWorkerPool({ channelPool: 2, agentRunners: 2, scheduler: true }).start();
  const server = createGatewayServer({ workerPool: pool });

  server.listen(port, host, () => {
    console.log(`dost-gateway v1.0.0 listening on http://${host}:${port}`);
  });

  const shutdown = async () => {
    server.close();
    await pool.shutdown();
    process.exit(0);
  };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
}
