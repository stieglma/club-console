import { once } from "node:events";
import { mkdir, open, rm } from "node:fs/promises";
import { createServer } from "node:net";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { GenericContainer, Wait } from "testcontainers";
import { runProcess, startProcess, stopProcess, waitForApp } from "./e2e-lifecycle.mjs";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backend = resolve(frontend, "../backend");
const results = resolve(frontend, "test-results");
const controller = new AbortController();
const interrupt = () => controller.abort(new Error("E2E interrupted"));
process.once("SIGINT", interrupt);
process.once("SIGTERM", interrupt);
const deadline = setTimeout(() => controller.abort(new Error("E2E exceeded 10 minutes")), 600_000);
const started = Date.now();
let database;
let server;
let log;
try {
  await rm(results, { recursive: true, force: true });
  await rm(resolve(frontend, "playwright-report"), { recursive: true, force: true });
  await mkdir(results, { recursive: true });
  // Public synthetic fixtures only. Dynamic published port never touches local 5432.
  database = await new GenericContainer(
    "postgres:19.0@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e",
  )
    .withEnvironment({
      POSTGRES_DB: "club_console_e2e",
      POSTGRES_USER: "club_console_e2e",
      POSTGRES_PASSWORD: "public-e2e-only-password",
    })
    .withExposedPorts(5432)
    .withWaitStrategy(Wait.forLogMessage("database system is ready to accept connections", 2))
    .withStartupTimeout(60_000)
    .start();
  controller.signal.throwIfAborted();
  const env = {
    ...process.env,
    APP_ENV: "test",
    DJANGO_SETTINGS_MODULE: "club_console_backend.settings",
    DJANGO_SECRET_KEY: "test-only-not-for-production-000000000000000000000000000000",
    DJANGO_DEBUG: "false",
    DJANGO_ALLOWED_HOSTS: "localhost,127.0.0.1",
    DJANGO_TIME_ZONE: "Europe/Berlin",
    POSTGRES_DB: "club_console_e2e",
    POSTGRES_USER: "club_console_e2e",
    POSTGRES_PASSWORD: "public-e2e-only-password",
    POSTGRES_HOST: database.getHost(),
    POSTGRES_PORT: String(database.getMappedPort(5432)),
    FRONTEND_ENABLED: "true",
  };
  delete env.__VARLOCK_ENV;
  const run = (args, cwd = backend) =>
    runProcess(
      "uv",
      ["run", "--locked", ...args],
      { cwd, env, stdio: "inherit" },
      controller.signal,
    );
  await run(["poe", "assemble"]);
  await run(["varlock", "run", "--", "python", "manage.py", "migrate", "--noinput"]);

  const socket = createServer();
  socket.listen(0, "127.0.0.1");
  await once(socket, "listening");
  const port = socket.address().port;
  await new Promise((resolveClose, reject) =>
    socket.close((error) => (error ? reject(error) : resolveClose())),
  );
  const origin = `http://127.0.0.1:${port}`;
  log = await open(resolve(results, "server.log"), "w");
  server = startProcess(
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
    { cwd: backend, env, stdio: ["ignore", log.fd, log.fd] },
  );
  await waitForApp(origin, server, controller.signal);
  await runProcess(
    "pnpm",
    ["exec", "playwright", "test"],
    { cwd: frontend, env: { ...env, E2E_BASE_URL: origin }, stdio: "inherit" },
    controller.signal,
  );
} finally {
  try {
    if (server) await stopProcess(server);
  } finally {
    try {
      if (log) await log.close();
    } finally {
      try {
        if (database) await database.stop({ timeout: 10_000, remove: true, removeVolumes: true });
      } finally {
        clearTimeout(deadline);
        process.removeListener("SIGINT", interrupt);
        process.removeListener("SIGTERM", interrupt);
        console.log(`E2E elapsed: ${((Date.now() - started) / 1000).toFixed(1)}s`);
      }
    }
  }
}
