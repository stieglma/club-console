import { afterEach, expect, test, vi } from "vite-plus/test";
import { echo } from "@/api/echo";
import {
  zCsrfBootstrapResponse,
  zExampleEchoResponse,
  zValidationResponse,
} from "@/api/generated/zod.gen";

const json = (body: unknown, status = 200) => Response.json(body, { status });
const csrf = () => json({ token: "public-test-token" });
const validation = {
  detail: [
    {
      loc: ["body", "payload", "message"],
      msg: "Invalid",
      type: "string_too_long",
      ctx: { max_length: 100 },
    },
  ],
};

function mockResponses(...responses: Response[]) {
  const fetch = vi.fn<(request: Request) => Promise<Response>>();
  for (const response of responses) fetch.mockResolvedValueOnce(response);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("echo uses the real generated SDK, response validators, same-origin credentials and CSRF header", async () => {
  const bootstrapValidator = vi.spyOn(zCsrfBootstrapResponse, "safeParse");
  const echoValidator = vi.spyOn(zExampleEchoResponse, "safeParse");
  const fetch = mockResponses(csrf(), json({ message: "Hello", healthy: true }));
  expect(await echo("Hello")).toEqual({
    kind: "success",
    data: { message: "Hello", healthy: true },
  });
  expect(bootstrapValidator).toHaveBeenCalledOnce();
  expect(echoValidator).toHaveBeenCalledOnce();
  const [bootstrap, post] = fetch.mock.calls.map(([request]) => request);
  expect(bootstrap?.url).toBe(`${window.location.origin}/api/csrf`);
  expect(bootstrap?.credentials).toBe("same-origin");
  expect(post?.url).toBe(`${window.location.origin}/api/example`);
  expect(post?.method).toBe("POST");
  expect(post?.credentials).toBe("same-origin");
  expect(post?.headers.get("X-CSRFToken")).toBe("public-test-token");
  expect(await post?.json()).toEqual({ message: "Hello" });
});

test.each(["", "x".repeat(101)])(
  "local generated request validation rejects invalid message",
  async (message) => {
    const fetch = mockResponses();
    expect(await echo(message)).toEqual({ kind: "validation" });
    expect(fetch).not.toHaveBeenCalled();
  },
);

test("expected 422 executes the generated validation validator", async () => {
  const validator = vi.spyOn(zValidationResponse, "safeParse");
  mockResponses(csrf(), json(validation, 422));
  expect(await echo("Hello")).toEqual({ kind: "validation" });
  expect(validator).toHaveBeenCalledWith(validation);
});

test.each(["bootstrap", "post"])(
  "transport rejection during %s is a network error",
  async (stage) => {
    const fetch = mockResponses(...(stage === "post" ? [csrf()] : []));
    fetch.mockRejectedValueOnce(new Error("private network details"));
    expect(await echo("Hello")).toEqual({ kind: "network" });
  },
);

test.each([403, 404, 500, 201])(
  "unexpected HTTP %s takes precedence over an invalid body",
  async (status) => {
    mockResponses(csrf(), new Response("private server details", { status }));
    expect(await echo("Hello")).toEqual({ kind: "http" });
  },
);

test.each([
  new Response("invalid JSON", { status: 200 }),
  json({ message: "Hello", healthy: "yes" }),
  json({ message: "Hello" }),
  new Response("invalid JSON", { status: 422 }),
  json({ detail: "not an array" }, 422),
  json({ detail: [{ loc: ["body"], msg: "Invalid", type: "missing", ctx: null }] }, 422),
  json({ detail: [{ msg: "missing location and type" }] }, 422),
])("malformed expected response is a contract error, including malformed 422", async (response) => {
  mockResponses(csrf(), response);
  expect(await echo("Hello")).toEqual({ kind: "contract" });
});

test.each([new Response("bad json"), json({ token: null }), json({})])(
  "invalid CSRF bootstrap prevents unsafe request",
  async (response) => {
    const fetch = mockResponses(response);
    expect(await echo("Hello")).toEqual({ kind: "contract" });
    expect(fetch).toHaveBeenCalledTimes(1);
  },
);

test("bootstrap HTTP error prevents unsafe request", async () => {
  const fetch = mockResponses(json({ detail: "private" }, 500));
  expect(await echo("Hello")).toEqual({ kind: "http" });
  expect(fetch).toHaveBeenCalledTimes(1);
});

test("each retry reacquires a CSRF token", async () => {
  const fetch = mockResponses(
    csrf(),
    json({}, 503),
    json({ token: "fresh-token" }),
    json({ message: "again", healthy: false }),
  );
  expect(await echo("Hello")).toEqual({ kind: "http" });
  expect(await echo("again")).toEqual({
    kind: "success",
    data: { message: "again", healthy: false },
  });
  expect(fetch.mock.calls[3]?.[0].headers.get("X-CSRFToken")).toBe("fresh-token");
});

test("validation context may be omitted, not null", async () => {
  mockResponses(
    csrf(),
    json(
      { detail: [{ loc: ["body", "payload", "message"], msg: "Missing", type: "missing" }] },
      422,
    ),
  );
  expect(await echo("Hello")).toEqual({ kind: "validation" });
});
