import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";

import { DostWorkerPool } from "../apps/gateway/src/worker-pool.mjs";
import {
  attachRepo,
  undoMount,
  assertWithinMount,
  listMounts,
  detachMount,
} from "../apps/gateway/src/workspace-mount.mjs";
import { resolveEnv, normalizePluginManifest } from "../packages/clawhub-shim/src/index.mjs";

test("Multi-worker Gateway pool executes 4 channel/agent tasks concurrently across distinct threads", async () => {
  const pool = new DostWorkerPool({ channelPool: 2, agentRunners: 2, scheduler: true }).start();
  try {
    await pool.health(); // warm up worker_threads before timing parallel dispatch
    const start = Date.now();
    const results = await Promise.all([
      pool.dispatch("channel", "channel.poll", { channel: "telegram", workMs: 80 }),
      pool.dispatch("channel", "channel.poll", { channel: "discord", workMs: 80 }),
      pool.dispatch("agent", "agent.run", { channel: "whatsapp", workMs: 80 }),
      pool.dispatch("agent", "agent.run", { channel: "cli", workMs: 80 }),
    ]);
    const elapsed = Date.now() - start;

    assert.equal(results.length, 4);
    const threadIds = new Set(results.map((r) => r.threadId));
    assert.ok(threadIds.size >= 4, `Expected 4 distinct worker threads, got ${threadIds.size}`);
    assert.ok(elapsed < 280, `Expected parallel execution (<280ms), took ${elapsed}ms`);

    const health = await pool.health();
    assert.equal(health.length, 5); // 2 channel + 2 agent + 1 scheduler
    assert.ok(health.every((h) => h.ok));
  } finally {
    await pool.shutdown();
  }
});

test("Multi-worker Gateway pool respawns crashed worker automatically with backoff", async () => {
  const pool = new DostWorkerPool({
    channelPool: 1,
    agentRunners: 0,
    scheduler: false,
    maxRestarts: 2,
    baseBackoffMs: 30,
  }).start();

  try {
    const before = await pool.dispatch("channel", "ping");
    await assert.rejects(() => pool.dispatch("channel", "simulate.crash"), /exited unexpectedly/);

    // Wait for automatic respawn
    await new Promise((r) => setTimeout(r, 180));
    const after = await pool.dispatch("channel", "ping");
    assert.notEqual(after.threadId, before.threadId);
    assert.equal(pool.respawnEvents.length, 1);
    assert.equal(pool.respawnEvents[0].attempt, 1);
  } finally {
    await pool.shutdown();
  }
});

test("ClawHub shim loads 10 legacy plugin manifests unmodified and enforces DOST_* precedence", () => {
  assert.equal(
    resolveEnv("HOME", { OPENCLAW_HOME: "/legacy/path" }),
    "/legacy/path"
  );
  assert.equal(
    resolveEnv("HOME", { DOST_HOME: "/dost/path", OPENCLAW_HOME: "/legacy/path" }),
    "/dost/path"
  );

  const plugins = [
    { id: "claw-git", name: "Git Tools", version: "1.2.0", main: "dist/git.js" },
    { id: "claw-web", name: "Web Fetch", version: "2.0.1", entry: "index.mjs" },
    { id: "claw-slack", name: "Slack Bridge", version: "0.9.4", main: "slack.js" },
    { id: "claw-telegram", name: "Telegram Poller", version: "1.5.0", main: "bot.js" },
    { id: "claw-discord", name: "Discord Adapter", version: "1.1.2", main: "discord.js" },
    { id: "claw-cron", name: "Cron Runner", version: "3.0.0", entry: "cron.js" },
    { id: "claw-pdf", name: "PDF Reader", version: "0.8.0", main: "pdf.js" },
    { id: "claw-calendar", name: "Calendar Sync", version: "1.4.0", main: "cal.js" },
    { id: "claw-sqlite", name: "SQLite Query", version: "2.1.0", main: "db.js" },
    { name: "legacy-unnamed-id", version: "0.3.0", main: "legacy.js" },
  ];

  const normalized = plugins.map((p) => normalizePluginManifest(p, "openclaw.plugin.json"));
  assert.equal(normalized.length, 10);
  assert.ok(normalized.every((n) => n.source === "clawhub-legacy" && n.id.length > 0));
});

test("dost attach / dost undo restores a real git repo byte-for-byte and blocks path traversal", () => {
  const tmpBase = fs.mkdtempSync(path.join(os.tmpdir(), "dost-p1-"));
  const repoDir = path.join(tmpBase, "sample-repo");
  const fakeHome = path.join(tmpBase, "dost-home");
  fs.mkdirSync(repoDir, { recursive: true });

  execFileSync("git", ["init", "-q"], { cwd: repoDir });
  fs.writeFileSync(path.join(repoDir, "app.js"), "export const answer = 42;\n", "utf8");
  fs.writeFileSync(path.join(repoDir, "keep.txt"), "unchanged-bytes\n", "utf8");
  fs.mkdirSync(path.join(repoDir, "src"), { recursive: true });
  fs.writeFileSync(path.join(repoDir, "src", "util.js"), "export const ok = true;\n", "utf8");

  const env = { ...process.env, DOST_HOME: fakeHome };
  const mount = attachRepo(repoDir, { env, rwGlobs: ["src/**/*", "*.js"] });
  assert.ok(mount.mountId.startsWith("mnt_"));
  assert.equal(listMounts(env).length, 1);

  // Path traversal must fail closed
  assert.throws(() => assertWithinMount(repoDir, "../../etc/passwd"), /Path traversal blocked/);

  // Simulate destructive agent edits: modify, delete, and create
  fs.writeFileSync(path.join(repoDir, "app.js"), "BROKEN CONTENT\n", "utf8");
  fs.rmSync(path.join(repoDir, "src", "util.js"));
  fs.writeFileSync(path.join(repoDir, "rogue.txt"), "should be deleted on undo\n", "utf8");

  // Restore byte-for-byte
  const restored = undoMount(mount.mountId, { env });
  assert.equal(restored.fileCount, 3);
  assert.equal(fs.readFileSync(path.join(repoDir, "app.js"), "utf8"), "export const answer = 42;\n");
  assert.equal(fs.readFileSync(path.join(repoDir, "keep.txt"), "utf8"), "unchanged-bytes\n");
  assert.equal(fs.readFileSync(path.join(repoDir, "src", "util.js"), "utf8"), "export const ok = true;\n");
  assert.equal(fs.existsSync(path.join(repoDir, "rogue.txt")), false);

  detachMount(mount.mountId, env);
  assert.equal(listMounts(env).length, 0);
  fs.rmSync(tmpBase, { recursive: true, force: true });
});
