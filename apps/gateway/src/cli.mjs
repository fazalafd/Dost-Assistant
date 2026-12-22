#!/usr/bin/env node
import { attachRepo, undoMount, listMounts, detachMount } from "./workspace-mount.mjs";
import { DostWorkerPool } from "./worker-pool.mjs";

const [cmd, arg] = process.argv.slice(2);

async function main() {
  if (cmd === "attach") {
    if (!arg) throw new Error("Usage: dost attach <git-repo-path>");
    const rec = attachRepo(arg);
    console.log(JSON.stringify(rec, null, 2));
    return;
  }

  if (cmd === "undo") {
    if (!arg) throw new Error("Usage: dost undo <mount-id>");
    const res = undoMount(arg);
    console.log(JSON.stringify(res, null, 2));
    return;
  }

  if (cmd === "list") {
    console.log(JSON.stringify(listMounts(), null, 2));
    return;
  }

  if (cmd === "detach") {
    if (!arg) throw new Error("Usage: dost detach <mount-id>");
    console.log(JSON.stringify(detachMount(arg), null, 2));
    return;
  }

  if (cmd === "health") {
    const pool = new DostWorkerPool({ channelPool: 2, agentRunners: 2, scheduler: true }).start();
    const status = await pool.health();
    await pool.shutdown();
    console.log(JSON.stringify({ gateway: "dost-gateway", workers: status }, null, 2));
    return;
  }

  console.log("Dost CLI — Commands: attach <path> | undo <mountId> | list | detach <mountId> | health");
}

main().catch((err) => {
  console.error("ERROR:", err.message);
  process.exit(1);
});
