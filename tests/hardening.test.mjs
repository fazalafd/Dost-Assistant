import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

import {
  assertWithinMount,
  assertWriteAllowed,
  attachRepo,
  undoMount,
} from "../apps/gateway/src/workspace-mount.mjs";
import { createGatewayServer } from "../apps/gateway/src/gateway-server.mjs";
import { DostWorkerPool } from "../apps/gateway/src/worker-pool.mjs";

function initTempRepo() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "dost-hardening-"));
  execFileSync("git", ["init", dir], { stdio: "ignore" });
  fs.writeFileSync(path.join(dir, "README.md"), "hello\n", "utf8");
  return dir;
}

test("assertWithinMount blocks symlink escapes outside mount root", () => {
  const repo = initTempRepo();
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), "dost-outside-"));
  const linkPath = path.join(repo, "escape");
  fs.symlinkSync(outside, linkPath, "dir");

  assert.throws(() => assertWithinMount(repo, "escape/secret.txt"), /Symlink escape blocked/);

  fs.rmSync(repo, { recursive: true, force: true });
  fs.rmSync(outside, { recursive: true, force: true });
});

test("assertWriteAllowed enforces readWriteGlobs", () => {
  const repo = initTempRepo();
  const env = { DOST_HOME: fs.mkdtempSync(path.join(os.tmpdir(), "dost-home-")) };
  const mount = attachRepo(repo, { env, rwGlobs: ["src/**/*.js"] });

  assert.doesNotThrow(() => assertWriteAllowed(mount, "src/app/index.js"));
  assert.throws(() => assertWriteAllowed(mount, ".env"), /outside allowed readWriteGlobs/);

  fs.rmSync(repo, { recursive: true, force: true });
  fs.rmSync(env.DOST_HOME, { recursive: true, force: true });
});

test("undoMount removes newly created empty directories", () => {
  const repo = initTempRepo();
  const env = { DOST_HOME: fs.mkdtempSync(path.join(os.tmpdir(), "dost-home-")) };
  const mount = attachRepo(repo, { env });

  const nestedDir = path.join(repo, "new-dir", "sub");
  fs.mkdirSync(nestedDir, { recursive: true });
  fs.writeFileSync(path.join(nestedDir, "temp.txt"), "junk\n", "utf8");

  undoMount(mount.mountId, { env });
  assert.equal(fs.existsSync(path.join(repo, "new-dir")), false);

  fs.rmSync(repo, { recursive: true, force: true });
  fs.rmSync(env.DOST_HOME, { recursive: true, force: true });
});

test("DostWorkerPool shutdown rejects pending tasks and clears timers cleanly", async () => {
  const pool = new DostWorkerPool({ channelPool: 1, agentRunners: 0, scheduler: false }).start();
  const pending = pool.dispatch("channel", "channel.poll", { workMs: 5000 }, 10000);
  const assertion = assert.rejects(() => pending, /shut down/i);
  await pool.shutdown();
  await assertion;
});

test("Gateway HTTP server serves /health and enforces policy on /frame", async () => {
  const server = createGatewayServer();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const base = `http://127.0.0.1:${port}`;

  try {
    const healthRes = await fetch(`${base}/health`);
    assert.equal(healthRes.status, 200);
    const health = await healthRes.json();
    assert.equal(health.ok, true);
    assert.equal(health.version, "1.0.0");

    const badRes = await fetch(`${base}/frame`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ v: "0.9" }),
    });
    assert.equal(badRes.status, 400);

    const bannedRes = await fetch(`${base}/frame`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        v: "1.0",
        id: "r1",
        ts: new Date().toISOString(),
        type: "req",
        method: "tool.invoke",
        params: { capability: "hot_load_self_modifying_python" },
      }),
    });
    const banned = await bannedRes.json();
    assert.equal(banned.ok, false);
    assert.equal(banned.error.code, "SECURITY_BLOCKED");

    const askRes = await fetch(`${base}/frame`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        v: "1.0",
        id: "r2",
        ts: new Date().toISOString(),
        type: "req",
        method: "tool.invoke",
        params: { capability: "shell.exec" },
      }),
    });
    const ask = await askRes.json();
    assert.equal(ask.type, "approval.ask");
    assert.equal(ask.riskTier, "biometric_lock");
    assert.equal(ask.defaultAction, "deny");
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
