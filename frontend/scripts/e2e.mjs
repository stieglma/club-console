import { fileURLToPath } from "node:url";
import { runProcess } from "./e2e-lifecycle.mjs";

// A separate watchdog bounds even a stalled Docker pull/start. Ryuk is left enabled
// to reclaim partially created containers if graceful teardown cannot finish.
const controller = new AbortController();
const interrupt = () => controller.abort(new Error("E2E interrupted"));
process.once("SIGINT", interrupt);
process.once("SIGTERM", interrupt);
const deadline = setTimeout(() => controller.abort(new Error("E2E exceeded 10 minutes")), 600_000);
try {
  await runProcess(
    process.execPath,
    [fileURLToPath(new URL("./e2e-runner.mjs", import.meta.url))],
    { stdio: "inherit" },
    controller.signal,
    20_000,
  );
} finally {
  clearTimeout(deadline);
  process.removeListener("SIGINT", interrupt);
  process.removeListener("SIGTERM", interrupt);
}
