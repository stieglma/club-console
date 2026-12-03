import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { createClient } from "@hey-api/openapi-ts";
import ts from "typescript";
import config from "../openapi-ts.config.ts";

// Generate outside the committed tree using the production plugin configuration.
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
