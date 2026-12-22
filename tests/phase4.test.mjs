import test from "node:test";
import assert from "node:assert/strict";
import {
  createInitialHudState,
  reduceHudFrame,
  setLowPowerMode,
} from "../apps/desktop-hud/hud-client.mjs";

test("Stateless HUD transitions cleanly across listening, thinking, speaking, and locked", () => {
  let s = createInitialHudState();
  assert.equal(s.mode, "idle");

  for (const mode of ["listening", "thinking", "speaking", "locked", "idle"]) {
    s = reduceHudFrame(s, {
      v: "1.0",
      id: `evt-${mode}`,
      ts: "2026-12-20T01:00:00Z",
      type: "event",
      event: "hud.state",
      data: { mode },
    });
    assert.equal(s.mode, mode);
  }
});

test("HUD handles approval.ask and deny-default approval.reply safely", () => {
  let s = createInitialHudState();
  s = reduceHudFrame(s, {
    v: "1.0",
    id: "apr-1",
    ts: "2026-12-20T01:00:01Z",
    type: "approval.ask",
    approvalId: "apr_001",
    capability: "shell.exec",
    riskTier: "biometric_lock",
    summary: "Run git status",
    timeoutSeconds: 15,
    defaultAction: "deny",
  });
  assert.equal(s.mode, "approval");
  assert.equal(s.pendingApproval?.approvalId, "apr_001");
  assert.equal(s.pendingApproval?.defaultAction, "deny");

  s = reduceHudFrame(s, {
    v: "1.0",
    id: "rep-1",
    ts: "2026-12-20T01:00:16Z",
    type: "approval.reply",
    approvalId: "apr_001",
    decision: "deny",
    responder: "timeout",
  });
  assert.equal(s.mode, "idle");
  assert.equal(s.pendingApproval, null);
});

test("sidecar.fault displays fault badge without crashing active HUD state", () => {
  let s = createInitialHudState();
  s = reduceHudFrame(s, {
    v: "1.0",
    id: "evt-listen",
    ts: "2026-12-20T01:00:02Z",
    type: "event",
    event: "hud.state",
    data: { mode: "listening" },
  });

  s = reduceHudFrame(s, {
    v: "1.0",
    id: "flt-1",
    ts: "2026-12-20T01:00:03Z",
    type: "event",
    event: "sidecar.fault",
    data: { service: "os-bridge-py", reason: "restarting" },
  });
  assert.equal(s.mode, "listening"); // active audio/HUD never interrupted
  assert.equal(s.faults.length, 1);
  assert.equal(s.faults[0].service, "os-bridge-py");

  s = reduceHudFrame(s, {
    v: "1.0",
    id: "flt-2",
    ts: "2026-12-20T01:00:05Z",
    type: "event",
    event: "sidecar.fault",
    data: { service: "os-bridge-py", resolved: true },
  });
  assert.equal(s.faults.length, 0);
});

test("Low-power toggle drops target FPS from 60 to 10", () => {
  const s = createInitialHudState();
  assert.equal(s.targetFps, 60);
  const lp = setLowPowerMode(s, true);
  assert.equal(lp.lowPower, true);
  assert.equal(lp.targetFps, 10);
});
