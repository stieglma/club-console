import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { mkdir } from "node:fs/promises";
import { createServer } from "node:net";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { chromium, expect } from "@playwright/test";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backend = resolve(frontend, "../backend");
// Deliberately override inherited application/database settings with PUBLIC,
// disposable fixtures. Never point this smoke at an existing real database.
const env = {
  ...process.env,
  APP_ENV: "test",
  DJANGO_SETTINGS_MODULE: "club_console_backend.settings",
  DJANGO_SECRET_KEY: "test-only-not-for-production-000000000000000000000000000000",
  DJANGO_DEBUG: "false",
  DJANGO_ALLOWED_HOSTS: "localhost,127.0.0.1",
  POSTGRES_DB: "club_console",
  POSTGRES_USER: "club_console",
  POSTGRES_PASSWORD: "local-only-password",
  POSTGRES_HOST: "127.0.0.1",
  POSTGRES_PORT: "5432",
  FRONTEND_ENABLED: "true",
};
delete env.__VARLOCK_ENV;

function run(args) {
  const result = spawnSync("uv", ["run", "--locked", ...args], {
    cwd: backend,
    env,
    stdio: "inherit",
    timeout: 180_000,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error("Smoke prerequisite command failed");
}

run(["poe", "assemble"]);
run(["varlock", "run", "--", "python", "manage.py", "migrate", "--noinput"]);

const socket = createServer();
socket.listen(0, "127.0.0.1");
await once(socket, "listening");
const port = socket.address().port;
await new Promise((resolveClose, reject) =>
  socket.close((error) => (error ? reject(error) : resolveClose())),
);
const origin = `http://127.0.0.1:${port}`;
const results = resolve(frontend, "test-results/issue-9-smoke");
await mkdir(results, { recursive: true });
const server = spawn(
  "uv",
  [
    "run",
    "--locked",
    "varlock",
    "run",
    "--",
    "uvicorn",
    "club_console_backend.asgi:application",
    "--host",
    "127.0.0.1",
    "--port",
    String(port),
    "--no-access-log",
  ],
  {
    cwd: backend,
    env,
    stdio: "inherit",
    detached: true,
  },
);
let spawnError;
server.on("error", (error) => {
  spawnError = error;
});
let browser;
let context;
let page;

async function stop() {
  if (!server.pid) return;
  const exited = once(server, "exit");
  try {
    process.kill(-server.pid, "SIGTERM");
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
  await Promise.race([exited, delay(5000)]);
  // Also kill any descendant that survived its parent.
  try {
    process.kill(-server.pid, "SIGKILL");
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
}
function interrupted() {
  void stop().finally(() => process.exit(130));
}
process.once("SIGINT", interrupted);
process.once("SIGTERM", interrupted);
try {
  const deadline = Date.now() + 30_000;
  while (true) {
    if (spawnError) throw spawnError;
    if (server.exitCode !== null) throw new Error("Uvicorn exited before readiness");
    try {
      const response = await fetch(origin, {
        headers: { Accept: "text/html" },
        signal: AbortSignal.timeout(1000),
      });
      if (response.status === 200) break;
    } catch {
      /* Startup is bounded by the deadline, not silently skipped. */
    }
    if (Date.now() >= deadline) throw new Error("Uvicorn readiness timed out");
    await delay(100);
  }
  browser = await chromium.launch();
  context = await browser.newContext();
  await context.tracing.start({ screenshots: true, snapshots: true });
  page = await context.newPage();
  await page.goto(origin);
  await expect(page.getByRole("heading", { name: "Club Console" })).toBeVisible();
  await page.goto(`${origin}/preview/nested`);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Club Console" })).toBeVisible();
  await page.getByLabel("Message", { exact: true }).fill("Browser smoke");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status")).toHaveText("Echo: Browser smoke (healthy: yes)");
  expect((await context.cookies()).some((cookie) => cookie.name === "csrftoken")).toBe(true);
  const notices = await context.request.get(
    new URL(
      await page.getByRole("link", { name: "Third-party notices" }).getAttribute("href"),
      origin,
    ).href,
  );
  expect(notices.status()).toBe(200);
  expect((await notices.text()).includes("Club Console — third-party notices")).toBe(true);
  const index = await context.request.head(origin, { headers: { Accept: "text/html" } });
  expect(index.headers()["cache-control"]).toBe("no-cache");
  for (const path of [
    "/api/missing",
    "/api",
    "/assets/missing.js",
    "/third-party/missing.txt",
    "/_allauth/browser/v1/auth/session",
  ]) {
    expect((await context.request.get(`${origin}${path}`)).status()).toBe(404);
  }
  const asset = await page.locator("script[src]").getAttribute("src");
  const assetResponse = await context.request.get(new URL(asset, origin).href);
  expect(assetResponse.headers()["cache-control"]).toContain("immutable");
  console.log(
    "Production browser smoke passed: nested refresh, real CSRF/echo, notices and routing/cache checks.",
  );
} catch (error) {
  if (page) await page.screenshot({ path: resolve(results, "failure.png") }).catch(() => {});
  throw error;
} finally {
  try {
    if (context) await context.tracing.stop({ path: resolve(results, "trace.zip") });
  } finally {
    try {
      if (browser) await browser.close();
    } finally {
      await stop();
    }
  }
  process.removeListener("SIGINT", interrupted);
  process.removeListener("SIGTERM", interrupted);
}
