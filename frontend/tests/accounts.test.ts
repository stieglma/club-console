import { afterEach, expect, test, vi } from "vite-plus/test";
import { accountApi } from "@/api/accounts";

function transport(status: number, body: unknown) {
  const headers = { "Content-Type": "application/json" };
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      new Response(JSON.stringify({ token: "csrf-fixture" }), { status: 200, headers }),
    )
    .mockResolvedValueOnce(new Response(JSON.stringify(body), { status, headers }));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test.each([false, true])(
  "same-origin discovery uses supported allauth challenge state (%s)",
  async (pending) => {
    const fetcher = transport(200, {
      authenticated: false,
      admitted: false,
      step: "login",
      username: "",
      technical_admin: false,
      permissions: [],
    });
    const headers = { "Content-Type": "application/json" };
    fetcher.mockResolvedValueOnce(
      new Response(JSON.stringify({ token: "csrf-fixture" }), { status: 200, headers }),
    );
    fetcher.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: 401,
          meta: { is_authenticated: false },
          data: {
            flows: pending ? [{ id: "mfa_authenticate", is_pending: true }] : [{ id: "login" }],
          },
        }),
        { status: 401, headers },
      ),
    );
    const restored = await accountApi.session();
    expect(restored.authenticated).toBe(false);
    expect(restored.step).toBe(pending ? "challenge_login" : "login");
    expect(fetcher.mock.calls[1]![0].credentials).toBe("same-origin");
    expect(fetcher.mock.calls[3]![0].url).toContain("/_allauth/browser/v1/auth/session");
  },
);
test("username login sends credentials only in the CSRF-protected body", async () => {
  const fetcher = transport(200, {
    status: 200,
    meta: { is_authenticated: true },
    data: {
      user: { display: "Some.User", username: "Some.User", has_usable_password: true },
      methods: [],
    },
  });
  await accountApi.login("Some.User", "synthetic-password");
  const request = fetcher.mock.calls[1]![0] as Request;
  expect(request.method).toBe("POST");
  expect(request.url).not.toContain("synthetic-password");
  expect(request.headers.get("X-CSRFToken")).toBe("csrf-fixture");
  expect(await request.json()).toEqual({ username: "Some.User", password: "synthetic-password" });
});
test("allauth's pending-factor 401 is a contract-validated flow, not a transport failure", async () => {
  transport(401, {
    status: 401,
    data: { flows: [{ id: "mfa_authenticate", is_pending: true }] },
    meta: { is_authenticated: false },
  });
  expect((await accountApi.login("person", "fixture-password")).status).toBe(401);
});
test("revocation during an otherwise accepted allauth 401 remains a structured expiry", async () => {
  const dispatch = vi.spyOn(window, "dispatchEvent");
  transport(401, { code: "session_expired" });
  await expect(accountApi.login("person", "synthetic-password")).rejects.toMatchObject({
    kind: "http",
    code: "session_expired",
  });
  expect(dispatch).toHaveBeenCalledOnce();
});
test("the upstream TOTP 404 enrollment contract is validated", async () => {
  transport(404, {
    status: 404,
    meta: { secret: "SYNTHETIC", totp_url: "otpauth://totp/fixture" },
  });
  expect((await accountApi.totp()).meta.secret).toBe("SYNTHETIC");
});
test.each([null, { authenticated: "yes" }, { status: 404 }])(
  "malformed expected response is a contract failure: %j",
  async (body) => {
    transport(200, body);
    await expect(accountApi.session()).rejects.toMatchObject({ kind: "contract" });
  },
);
test("HTTP failures expose only stable codes, never server exception text", async () => {
  transport(403, { code: "protected_account", detail: "sensitive server diagnostic" });
  await expect(accountApi.reset(1)).rejects.toMatchObject({
    kind: "http",
    code: "protected_account",
  });
});
test("network failures remain distinct from HTTP and response-contract failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("network details")));
  await expect(accountApi.session()).rejects.toMatchObject({ kind: "network" });
});

test.each([
  [
    "bootstrap admin login",
    () => accountApi.login("ADMIN", "fixture"),
    "POST",
    { username: "ADMIN", password: "fixture" },
  ],
  ["pending challenge", () => accountApi.challenge("123456", true), "POST", { code: "123456" }],
  ["fresh challenge", () => accountApi.challenge("654321", false), "POST", { code: "654321" }],
  ["logout", () => accountApi.logout(), "DELETE", undefined],
  ["TOTP setup", () => accountApi.setupTotp(), "GET", undefined],
  ["TOTP enrollment", () => accountApi.enroll("123456"), "POST", { code: "123456" }],
  ["recovery codes", () => accountApi.codes(), "GET", undefined],
  ["regenerate codes", () => accountApi.regenerateCodes(), "POST", undefined],
  ["reauthentication", () => accountApi.reauthenticate("fixture"), "POST", { password: "fixture" }],
  [
    "change password",
    () => accountApi.changePassword("old", "new"),
    "POST",
    { current_password: "old", new_password: "new" },
  ],
  ["accounts", () => accountApi.accounts(), "GET", undefined],
  ["account page", () => accountApi.accounts(25), "GET", undefined],
  ["create account", () => accountApi.create("person"), "POST", { username: "person" }],
  ["update account", () => accountApi.update(7, { active: false }), "PATCH", { active: false }],
  ["delete account", () => accountApi.deleteAccount(7), "DELETE", undefined],
  ["memberships", () => accountApi.memberships(7, [1, 2]), "PUT", { groups: [1, 2] }],
  ["recovery", () => accountApi.recovery(7), "POST", undefined],
  ["technical admin", () => accountApi.technical(7, true), "PUT", { enabled: true }],
  ["groups", () => accountApi.groups(), "GET", undefined],
  [
    "configure group",
    () =>
      accountApi.configure({
        name: "Fixture",
        roles: [],
        membership_management: "technical",
        broad_delegation: false,
      }),
    "POST",
    { name: "Fixture", roles: [], membership_management: "technical", broad_delegation: false },
  ],
  ["delete group", () => accountApi.deleteGroup(3), "DELETE", undefined],
  ["audit", () => accountApi.audit(), "GET", undefined],
  ["audit page", () => accountApi.audit(25), "GET", undefined],
] as const)(
  "%s uses CSRF-protected requests and propagates stable errors",
  async (_label, operation, method, body) => {
    const fetcher = transport(403, { code: "forbidden" });
    await expect(operation()).rejects.toMatchObject({ kind: "http", code: "forbidden" });
    const request = fetcher.mock.calls[1]![0] as Request;
    expect(request.method).toBe(method);
    expect(request.headers.get("X-CSRFToken")).toBe("csrf-fixture");
    expect(request.credentials).toBe("same-origin");
    if (body) expect(await request.json()).toEqual(body);
  },
);

test.each([
  [429, {}, "rate_limited", false],
  [401, {}, "authentication_required", true],
  [500, {}, "request_failed", false],
  [401, { code: "reauthentication_required" }, "reauthentication_required", false],
  [
    400,
    { status: 400, errors: [{ code: "incorrect_password", message: "private detail" }] },
    "incorrect_password",
    false,
  ],
])(
  "HTTP %i is normalized without leaking response text",
  async (status, body, code, invalidated) => {
    const dispatch = vi.spyOn(window, "dispatchEvent");
    transport(status, body);
    await expect(accountApi.session()).rejects.toMatchObject({ kind: "http", code });
    expect(dispatch).toHaveBeenCalledTimes(invalidated ? 1 : 0);
  },
);

test.each([
  [503, {}, "http"],
  [200, {}, "contract"],
])("invalid CSRF bootstrap (%i) stops before the operation", async (status, body, kind) => {
  const fetcher = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetcher);
  await expect(accountApi.session()).rejects.toMatchObject({ kind });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
