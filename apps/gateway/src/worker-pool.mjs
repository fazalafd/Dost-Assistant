import { Worker } from "node:worker_threads";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WORKER_ENTRY = path.join(__dirname, "worker-entry.mjs");

/**
 * Multi-worker Gateway pool eliminating OpenClaw's single-threaded event-loop bottleneck.
 * Splits channel polling, cron scheduling, and isolated agent runners across worker_threads
 * with automatic crash respawn and exponential backoff.
 */
export class DostWorkerPool {
  constructor(options = {}) {
    this.channelCount = options.channelPool ?? 2;
    this.agentCount = options.agentRunners ?? 2;
    this.enableScheduler = options.scheduler ?? true;
    this.maxRestarts = options.maxRestarts ?? 3;
    this.baseBackoffMs = options.baseBackoffMs ?? 50;

    this.workers = [];
    this.pending = new Map();
    this.roundRobin = new Map();
    this.shuttingDown = false;
    this.respawnEvents = [];
    this._respawnTimers = new Set();
  }

  start() {
    for (let i = 0; i < this.channelCount; i++) {
      this._spawn("channel", i);
    }
    for (let i = 0; i < this.agentCount; i++) {
      this._spawn("agent", i);
    }
    if (this.enableScheduler) {
      this._spawn("scheduler", 0);
    }
    return this;
  }

  _spawn(role, slot, restarts = 0) {
    const worker = new Worker(WORKER_ENTRY, {
      workerData: { role, slot },
    });

    const record = { role, slot, worker, restarts, threadId: worker.threadId, alive: true };
    const existingIdx = this.workers.findIndex((w) => w.role === role && w.slot === slot);
    if (existingIdx >= 0) {
      this.workers[existingIdx] = record;
    } else {
      this.workers.push(record);
    }

    worker.on("message", (msg) => {
      const pending = this.pending.get(msg?.taskId);
      if (!pending) return;
      this.pending.delete(msg.taskId);
      if (msg.ok) {
        pending.resolve(msg.result);
      } else {
        pending.reject(new Error(msg.error || "Worker task failed"));
      }
    });

    worker.on("exit", (code) => {
      record.alive = false;
      // Fail any in-flight tasks assigned to this crashed worker
      for (const [taskId, entry] of this.pending.entries()) {
        if (entry.workerRef === worker) {
          this.pending.delete(taskId);
          entry.reject(new Error(`Worker ${role}[${slot}] exited unexpectedly with code ${code}`));
        }
      }

      if (this.shuttingDown || code === 0) return;

      if (record.restarts < this.maxRestarts) {
        const nextRestarts = record.restarts + 1;
        const delay = this.baseBackoffMs * Math.pow(2, record.restarts);
        this.respawnEvents.push({ role, slot, exitCode: code, attempt: nextRestarts, delayMs: delay });
        const timer = setTimeout(() => {
          this._respawnTimers.delete(timer);
          if (!this.shuttingDown) {
            this._spawn(role, slot, nextRestarts);
          }
        }, delay);
        this._respawnTimers.add(timer);
      }
    });

    return record;
  }

  _pickWorker(role) {
    const pool = this.workers.filter((w) => w.role === role && w.alive);
    if (pool.length === 0) {
      throw new Error(`No alive worker available for role '${role}'`);
    }
    const idx = (this.roundRobin.get(role) ?? 0) % pool.length;
    this.roundRobin.set(role, idx + 1);
    return pool[idx];
  }

  dispatch(role, type, payload = {}, timeoutMs = 5000) {
    if (this.shuttingDown) {
      return Promise.reject(new Error("Worker pool is shutting down"));
    }
    const target = this._pickWorker(role);
    const taskId = randomUUID();

    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.pending.has(taskId)) {
          this.pending.delete(taskId);
          reject(new Error(`Worker task '${type}' timed out after ${timeoutMs}ms`));
        }
      }, timeoutMs);

      this.pending.set(taskId, {
        workerRef: target.worker,
        resolve: (val) => {
          clearTimeout(timer);
          resolve(val);
        },
        reject: (err) => {
          clearTimeout(timer);
          reject(err);
        },
      });

      target.worker.postMessage({ taskId, type, payload });
    });
  }

  async health() {
    const checks = this.workers
      .filter((w) => w.alive)
      .map((w) => {
        const taskId = randomUUID();
        return new Promise((resolve) => {
          const timer = setTimeout(() => {
            this.pending.delete(taskId);
            resolve({ role: w.role, slot: w.slot, threadId: w.threadId, ok: false });
          }, 1500);
          this.pending.set(taskId, {
            workerRef: w.worker,
            resolve: (res) => {
              clearTimeout(timer);
              resolve({ ...res, slot: w.slot, ok: true });
            },
            reject: () => {
              clearTimeout(timer);
              resolve({ role: w.role, slot: w.slot, threadId: w.threadId, ok: false });
            },
          });
          w.worker.postMessage({ taskId, type: "ping" });
        });
      });
    return Promise.all(checks);
  }

  async shutdown() {
    this.shuttingDown = true;
    for (const timer of this._respawnTimers) {
      clearTimeout(timer);
    }
    this._respawnTimers.clear();
    for (const [taskId, entry] of this.pending.entries()) {
      this.pending.delete(taskId);
      entry.reject(new Error("Worker pool shut down"));
    }
    await Promise.all(this.workers.map((w) => w.worker.terminate()));
  }
}
