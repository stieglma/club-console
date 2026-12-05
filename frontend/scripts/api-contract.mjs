import { spawnSync } from "node:child_process";
import { rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");

function run(command, args, cwd) {
  const result = spawnSync(command, args, { cwd, stdio: "inherit" });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`${command} failed with status ${result.status ?? 1}`);
  }
}

export function generate(directory = frontend, execute = run) {
  const root = resolve(directory, "..");
  // Invalidate both outputs first: a failed export must not leave a stale client
  // available for a later check. Only these reproducible paths are removed.
  rmSync(join(root, "api/openapi.json"), { force: true });
  rmSync(join(directory, "src/api/generated"), { recursive: true, force: true });
  execute("uv", ["run", "--locked", "python", "scripts/export_openapi.py"], join(root, "backend"));
  execute("pnpm", ["exec", "openapi-ts"], directory);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  generate();
}
