import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import { test } from "node:test";
import { runProcess, startProcess, stopProcess, waitForApp } from "./e2e-lifecycle.mjs";

test("runProcess reports failed prerequisites and missing executables", async () => {
  const signal = new AbortController().signal;
  await assert.rejects(
    runProcess(process.execPath, ["-e", "process.exit(7)"], {}, signal),
    /failed \(7\)/,
  );
  await assert.rejects(runProcess("/missing-e2e-executable", [], {}, signal), /ENOENT/);
});

test("runProcess terminates a stubborn command on cancellation", async () => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new Error("cancelled")), 100);
  try {
    await assert.rejects(
      runProcess(
        process.execPath,
        ["-e", "process.on('SIGTERM', () => {}); setInterval(() => {}, 1000)"],
        {},
        controller.signal,
        50,
      ),
      /cancelled/,
    );
  } finally {
    clearTimeout(timer);
  }
});

test("stopProcess terminates descendants as well as a wrapper", async () => {
  const task = startProcess(
    process.execPath,
    [
      "-e",
      "const child = require('node:child_process').spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)']); process.on('SIGTERM', () => {}); child.on('exit', () => process.exit(0)); console.log(child.pid); setInterval(() => {}, 1000)",
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  try {
    const [data] = await once(task.child.stdout, "data");
    const descendant = Number(data.toString().trim());
    assert.ok(descendant > 0);
    await stopProcess(task, 500);
    await task.exited;
    assert.throws(() => process.kill(descendant, 0), { code: "ESRCH" });
    assert.throws(() => process.kill(-task.child.pid, 0), { code: "ESRCH" });
  } finally {
    await stopProcess(task, 50);
  }
});

test("readiness is bounded and fails if the application exited", async () => {
  const task = startProcess(process.execPath, ["-e", "process.exit(1)"], {});
  await task.exited;
  await assert.rejects(
    waitForApp("http://127.0.0.1:1", task, new AbortController().signal, 50),
    /exited/,
  );
});

test("readiness accepts HTTP 200 and times out on an unready application", async () => {
  let status = 200;
  const http = createServer((_, response) => {
    response.writeHead(status);
    response.end();
  });
  http.listen(0, "127.0.0.1");
  await once(http, "listening");
  const task = startProcess(process.execPath, ["-e", "setInterval(() => {}, 1000)"], {});
  try {
    const origin = `http://127.0.0.1:${http.address().port}`;
    await waitForApp(origin, task, new AbortController().signal, 200);
    status = 503;
    await assert.rejects(waitForApp(origin, task, new AbortController().signal, 50), /timed out/);
  } finally {
    await stopProcess(task, 50);
    await new Promise((resolve) => http.close(resolve));
  }
});
