import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const root = resolve(frontend, "..");
const mode = process.argv[2];
if (!["update", "check"].includes(mode)) {
  throw new Error("Usage: node scripts/api-contract.mjs update|check");
}

// Compare complete trees, not git diff: new, removed, ignored, and untracked
// output files must all participate, including on an uncommitted scaffold.
function snapshot() {
  const result = new Map();
  function visit(path) {
    let entries;
    try {
      entries = readdirSync(path, { withFileTypes: true });
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
      return;
    }
    for (const entry of entries) {
      const file = join(path, entry.name);
      if (entry.isDirectory()) visit(file);
      else if (entry.isFile()) {
        result.set(
          relative(root, file),
          createHash("sha256").update(readFileSync(file)).digest("hex"),
        );
      } else throw new Error(`Unexpected generated entry: ${file}`);
    }
  }
  visit(join(root, "api"));
  visit(join(frontend, "src/api/generated"));
  return result;
}

function run(command, args, cwd) {
  const result = spawnSync(command, args, { cwd, stdio: "inherit" });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

const before = snapshot();
run("uv", ["run", "--locked", "python", "scripts/export_openapi.py"], join(root, "backend"));
run("pnpm", ["exec", "openapi-ts"], frontend);
if (mode === "check") {
  const after = snapshot();
  const changed = [...new Set([...before.keys(), ...after.keys()])]
    .filter((file) => before.get(file) !== after.get(file))
    .sort();
  if (changed.length) {
    console.error(
      `API artifacts are stale. Run pnpm api:update and commit all changes:\n${changed.join("\n")}`,
    );
    process.exit(1);
  }
  console.log("API contract and generated client are fresh.");
}
