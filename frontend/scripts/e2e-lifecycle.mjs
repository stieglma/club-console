import { spawn } from "node:child_process";
import { setTimeout as delay } from "node:timers/promises";

// POSIX process groups include Varlock/uv descendants, even if a wrapper exits first.
export function startProcess(command, args, options) {
  const child = spawn(command, args, { ...options, detached: true });
  const exited = new Promise((resolve) => {
    child.once("error", (error) => resolve({ error }));
    child.once("exit", (code, signal) => resolve({ code, signal }));
  });
  return { child, exited };
}

export async function stopProcess({ child, exited }, graceMs = 5000) {
  if (!child.pid) return;
  function kill(signal) {
    try {
      process.kill(-child.pid, signal);
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  }
  kill("SIGTERM");
  await Promise.race([exited, delay(graceMs, undefined, { ref: false })]);
  kill("SIGKILL");
}

export async function runProcess(command, args, options, signal, graceMs = 5000) {
  signal.throwIfAborted();
  const task = startProcess(command, args, options);
  const abort = () => void stopProcess(task, graceMs);
  signal.addEventListener("abort", abort, { once: true });
  try {
    const result = await task.exited;
    signal.throwIfAborted();
    if (result.error) throw result.error;
    if (result.code !== 0) throw new Error(`${command} failed (${result.code ?? result.signal})`);
  } finally {
    signal.removeEventListener("abort", abort);
    await stopProcess(task, graceMs);
  }
}

export async function waitForApp(origin, task, signal, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    signal.throwIfAborted();
    if (task.child.exitCode !== null || task.child.signalCode !== null || !task.child.pid) {
      throw new Error("Uvicorn exited before readiness; see test-results/server.log");
    }
    try {
      const response = await fetch(origin, {
        headers: { Accept: "text/html" },
        signal: AbortSignal.any([signal, AbortSignal.timeout(1000)]),
      });
      if (response.status === 200) return;
    } catch {
      signal.throwIfAborted();
    }
    await delay(100, undefined, { signal });
  }
  throw new Error("Uvicorn readiness timed out; see test-results/server.log");
}
