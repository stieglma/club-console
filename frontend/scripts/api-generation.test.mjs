import assert from "node:assert/strict";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { mkdtemp, readFile, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createClient } from "@hey-api/openapi-ts";
import ts from "typescript";
import config from "../openapi-ts.config.ts";
import { generate } from "./api-contract.mjs";

test("generation starts clean, exports before the SDK, and preserves source files", async () => {
  const root = await mkdtemp(join(tmpdir(), "club-console-generation-"));
  const frontend = join(root, "frontend");
  const schema = join(root, "api/openapi.json");
  const output = join(frontend, "src/api/generated");
  const source = join(frontend, "src/api/client.ts");
  mkdirSync(join(root, "api"), { recursive: true });
  mkdirSync(output, { recursive: true });
  writeFileSync(schema, "stale schema");
  writeFileSync(join(output, "obsolete.ts"), "stale client");
  writeFileSync(source, "maintained source");
  try {
    const calls = [];
    const execute = (command, args, cwd) => {
      calls.push({ command, args, cwd });
      if (command === "uv") {
        assert.equal(existsSync(schema), false);
        assert.equal(existsSync(output), false);
        writeFileSync(schema, "fresh schema");
      } else {
        assert.equal(existsSync(schema), true);
        mkdirSync(output, { recursive: true });
        writeFileSync(join(output, "types.gen.ts"), "fresh client");
      }
    };
    generate(frontend, execute);
    assert.deepEqual(calls, [
      {
        command: "uv",
        args: ["run", "--locked", "python", "scripts/export_openapi.py"],
        cwd: join(root, "backend"),
      },
      { command: "pnpm", args: ["exec", "openapi-ts"], cwd: frontend },
    ]);
    assert.equal(existsSync(join(output, "obsolete.ts")), false);
    assert.equal(await readFile(source, "utf8"), "maintained source");
    // Missing outputs are valid input too, as after a clean checkout.
    await rm(schema);
    await rm(output, { recursive: true });
    generate(frontend, execute);
    assert.equal(await readFile(join(output, "types.gen.ts"), "utf8"), "fresh client");
    let attempts = 0;
    assert.throws(
      () =>
        generate(frontend, () => {
          attempts++;
          throw new Error("export failed");
        }),
      /export failed/,
    );
    assert.equal(attempts, 1);
    assert.equal(existsSync(schema), false);
    assert.equal(existsSync(output), false);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("pinned generator removes obsolete files, reflects schema changes and is repeatable", async () => {
  const output = await mkdtemp(join(tmpdir(), "club-console-refresh-"));
  const schema = (operationId) => ({
    openapi: "3.1.0",
    info: { title: "Refresh fixture", version: "1" },
    paths: {
      "/fixture": {
        get: {
          operationId,
          responses: {
            200: {
              description: "Fixture response",
              content: { "application/json": { schema: { type: "string" } } },
            },
          },
        },
      },
    },
  });
  const snapshot = async () => {
    const files = (await readdir(output, { recursive: true, withFileTypes: true }))
      .filter((entry) => entry.isFile())
      .map((entry) => join(entry.parentPath, entry.name))
      .sort();
    return Promise.all(files.map(async (file) => [file, await readFile(file, "utf8")]));
  };
  try {
    const generateFixture = (operation) =>
      createClient({
        ...config,
        input: schema(operation),
        output: { ...config.output, path: output },
      });
    await generateFixture("oldFixture");
    writeFileSync(join(output, "obsolete.gen.ts"), "obsolete");
    await generateFixture("newFixture");
    assert.equal(existsSync(join(output, "obsolete.gen.ts")), false);
    const sdk = await readFile(join(output, "sdk.gen.ts"), "utf8");
    assert.match(sdk, /newFixture/);
    assert.doesNotMatch(sdk, /oldFixture/);
    assert.match(await readFile(join(output, "zod.gen.ts"), "utf8"), /zNewFixtureResponse/);
    const before = await snapshot();
    await generateFixture("newFixture");
    assert.deepEqual(await snapshot(), before);
  } finally {
    await rm(output, { recursive: true, force: true });
  }
});

// Generate outside the repository output tree using the production plugin configuration.
// This protects the generator/runtime combination, not a handwritten substitute.
test("generated string bounds count code points in every schema context", async () => {
  const output = await mkdtemp(join(tmpdir(), "club-console-unicode-"));
  const bounded = { type: "string", minLength: 1, maxLength: 100 };
  try {
    await createClient({
      ...config,
      input: {
        openapi: "3.1.0",
        info: { title: "Unicode regression fixture", version: "1" },
        paths: {
          "/fixture": {
            post: {
              operationId: "fixture",
              requestBody: {
                required: true,
                content: {
                  "application/json": { schema: { $ref: "#/components/schemas/Envelope" } },
                },
              },
              responses: {
                200: {
                  description: "Constrained response string",
                  content: { "application/json": { schema: bounded } },
                },
              },
            },
          },
        },
        components: {
          schemas: {
            Text: bounded,
            Exact: { type: "string", minLength: 1, maxLength: 1 },
            Minimum: { type: "string", minLength: 2 },
            Envelope: {
              type: "object",
              required: ["nested", "items", "reference", "nullable"],
              properties: {
                nested: { type: "object", required: ["text"], properties: { text: bounded } },
                optional: bounded,
                nullable: { ...bounded, type: ["string", "null"] },
                items: { type: "array", items: bounded, minItems: 1, maxItems: 2 },
                reference: { $ref: "#/components/schemas/Text" },
              },
            },
          },
        },
      },
      output: { path: output },
    });
    const source = await readFile(join(output, "zod.gen.ts"), "utf8");
    // Resolve the sole runtime import from this project, not the temporary tree.
    const js = ts
      .transpileModule(source, {
        compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext },
      })
      .outputText.replaceAll(/(['"])zod\1/g, JSON.stringify(import.meta.resolve("zod")));
    const schemas = await import(
      `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
    );
    const { zText, zExact, zMinimum, zEnvelope, zFixtureBody, zFixtureResponse } = schemas;
    const envelope = (text) => ({
      nested: { text },
      optional: text,
      nullable: text,
      items: [text],
      reference: text,
    });
    for (const text of [
      "x",
      "x".repeat(100),
      "😀",
      "😀".repeat(51),
      "😀".repeat(100),
      "e\u0301".repeat(50),
      "👨‍👩‍👧‍👦".repeat(14),
    ]) {
      assert.equal(zText.safeParse(text).success, true);
      assert.equal(zEnvelope.safeParse(envelope(text)).success, true);
      assert.equal(zFixtureBody.safeParse(envelope(text)).success, true);
      assert.equal(zFixtureResponse.safeParse(text).success, true);
    }
    for (const text of [
      "",
      "x".repeat(101),
      "😀".repeat(101),
      "e\u0301".repeat(51),
      "👨‍👩‍👧‍👦".repeat(15),
    ]) {
      assert.equal(zText.safeParse(text).success, false);
      assert.equal(zFixtureResponse.safeParse(text).success, false);
      for (const change of [
        { nested: { text } },
        { optional: text },
        { nullable: text },
        { items: [text] },
        { reference: text },
      ]) {
        assert.equal(zEnvelope.safeParse({ ...envelope("valid"), ...change }).success, false);
      }
    }
    assert.equal(zExact.safeParse("😀").success, true);
    assert.equal(zExact.safeParse("e\u0301").success, false);
    assert.equal(zMinimum.safeParse("😀").success, false);
    assert.equal(zMinimum.safeParse("😀😀").success, true);
    const { optional: _optional, ...withoutOptional } = envelope("valid");
    assert.equal(zEnvelope.safeParse({ ...withoutOptional, nullable: null }).success, true);
    for (const change of [
      { items: [] },
      { items: ["a", "b", "c"] },
      { reference: null },
      { nested: {} },
      { optional: 123 },
    ]) {
      assert.equal(zEnvelope.safeParse({ ...envelope("valid"), ...change }).success, false);
    }
  } finally {
    await rm(output, { recursive: true, force: true });
  }
});
