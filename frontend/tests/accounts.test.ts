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
afterEach(() => vi.unstubAllGlobals());

test("same-origin session restoration validates the generated response", async () => {
  const fetcher = transport(200, {
    authenticated: false,
    admitted: false,
    step: "login",
    email: "",
    technical_admin: false,
    permissions: [],
  });
  expect((await accountApi.session()).authenticated).toBe(false);
  expect(fetcher.mock.calls[1]![0].credentials).toBe("same-origin");
});
test("setup exchange sends its token only in a CSRF-protected POST body", async () => {
  const fetcher = transport(200, {
    authenticated: true,
    admitted: false,
    step: "password",
    email: "",
    technical_admin: false,
    permissions: [],
  });
  await accountApi.exchange("synthetic-one-time-token");
  const request = fetcher.mock.calls[1]![0] as Request;
  expect(request.method).toBe("POST");
  expect(request.url).not.toContain("synthetic-one-time-token");
  expect(request.headers.get("X-CSRFToken")).toBe("csrf-fixture");
  expect(await request.json()).toEqual({ token: "synthetic-one-time-token" });
});
test("allauth's pending-factor 401 is a contract-validated flow, not a transport failure", async () => {
  transport(401, {
    status: 401,
    data: { flows: [{ id: "mfa_authenticate", is_pending: true }] },
    meta: { is_authenticated: false },
  });
  expect((await accountApi.login("person@example.org", "fixture-password")).status).toBe(401);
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
