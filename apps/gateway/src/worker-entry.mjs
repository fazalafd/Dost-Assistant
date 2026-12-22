import { parentPort, workerData, threadId } from "node:worker_threads";

const role = workerData?.role ?? "agent";

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

parentPort.on("message", async (msg) => {
  if (!msg || typeof msg !== "object") return;

  const { taskId, type, payload } = msg;

  try {
    if (type === "ping") {
      parentPort.postMessage({
        taskId,
        ok: true,
        result: { role, threadId, status: "alive" },
      });
      return;
    }

    if (type === "simulate.crash") {
      process.exit(42);
    }

    if (type === "channel.poll" || type === "agent.run" || type === "scheduler.tick") {
      const workMs = Number(payload?.workMs ?? 60);
      await sleep(workMs);
      parentPort.postMessage({
        taskId,
        ok: true,
        result: {
          role,
          threadId,
          type,
          channel: payload?.channel ?? null,
          handledAt: new Date().toISOString(),
        },
      });
      return;
    }

    parentPort.postMessage({
      taskId,
      ok: false,
      error: `Unknown worker task type: ${type}`,
    });
  } catch (err) {
    parentPort.postMessage({
      taskId,
      ok: false,
      error: err instanceof Error ? err.message : String(err),
    });
  }
});
