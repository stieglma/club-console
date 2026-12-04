import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { Authentication, PersonalSecurity } from "@/components/Authentication";
import { accountApi } from "@/api/accounts";

vi.mock("qrcode", () => ({
  default: { toDataURL: vi.fn().mockResolvedValue("data:image/png;base64,fixture") },
}));
const session = (step: string, admitted = false) => ({
  authenticated: step !== "login" && step !== "challenge_login",
  admitted,
  step,
  username: "person",
  technical_admin: false,
  permissions: [],
  totp_required: true,
  totp_enrolled: false,
});
const authenticated = {
  status: 200 as const,
  meta: { is_authenticated: true },
  data: {
    user: { display: "Fixture", username: "fixture", has_usable_password: true },
    methods: [],
  },
};
const setup = { secret: "SYNTHETICSECRET", totp_url: "otpauth://totp/fixture" };
async function show() {
  await act(async () => {
    render(<Authentication>{() => <h1>Protected content</h1>}</Authentication>);
  });
}
function change(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
async function submit() {
  await act(async () => {
    fireEvent.submit(screen.getByRole("button", { name: "Weiter" }).closest("form")!);
  });
}
beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => vi.restoreAllMocks());

test("anonymous navigation goes to login without mounting protected content", async () => {
  window.history.replaceState(null, "", "/users");
  vi.spyOn(accountApi, "session").mockResolvedValue(session("login"));
  await show();
  expect(screen.getByRole("heading", { name: "Anmelden" })).toBeVisible();
  expect(window.location.pathname).toBe("/login");
  expect(window.history.state.returnTo).toBe("/users");
  expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  expect(screen.queryByText(/registrieren|Passwort vergessen/i)).not.toBeInTheDocument();
  expect(screen.getByLabelText("Benutzername")).toHaveAttribute("pattern", "[A-Za-z0-9_.-]+");
});

test("username login preserves intended destination", async () => {
  window.history.replaceState(null, "", "/users");
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("login"))
    .mockResolvedValue(session("ready", true));
  const login = vi.spyOn(accountApi, "login").mockResolvedValue(authenticated);
  await show();
  change("Benutzername", "Some.User");
  change("Passwort", "synthetic-password");
  await submit();
  expect(login).toHaveBeenCalledWith("Some.User", "synthetic-password");
  expect(window.location.pathname).toBe("/users");
  expect(screen.getByText("Protected content")).toBeVisible();
});

test("temporary-password change uses ordinary allauth current/new password fields", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("password"))
    .mockResolvedValue(session("enroll_totp"));
  const password = vi.spyOn(accountApi, "changePassword").mockResolvedValue(authenticated);
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue(setup);
  await show();
  expect(window.location.pathname).toBe("/security");
  change("Aktuelles Passwort", "synthetic-temporary-password");
  change(/^Neues Passwort \(/, "synthetic-new-password");
  change("Neues Passwort wiederholen", "synthetic-new-password");
  await submit();
  expect(password).toHaveBeenCalledWith("synthetic-temporary-password", "synthetic-new-password");
  expect(await screen.findByRole("img", { name: /QR-Code/ })).toHaveAttribute(
    "src",
    "data:image/png;base64,fixture",
  );
  expect(screen.getByText(setup.secret)).not.toBeVisible();
  fireEvent.click(screen.getByText("QR-Code lässt sich nicht scannen?"));
  expect(screen.getByText(setup.secret)).toBeVisible();
  expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
});

test("password confirmation is validated without sending credentials", async () => {
  vi.spyOn(accountApi, "session").mockResolvedValue(session("password"));
  const password = vi.spyOn(accountApi, "changePassword");
  await show();
  change(/^Neues Passwort \(/, "synthetic-new-password");
  change("Neues Passwort wiederholen", "different-new-password");
  await submit();
  expect(password).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("stimmen nicht überein");
});

test("ordinary pending MFA challenge is restored before access", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("challenge_login"))
    .mockResolvedValue(session("ready", true));
  const challenge = vi.spyOn(accountApi, "challenge").mockResolvedValue(authenticated);
  await show();
  change("Authenticator- oder Wiederherstellungscode", "123456");
  await submit();
  expect(challenge).toHaveBeenCalledWith("123456", true);
  expect(screen.getByText("Protected content")).toBeVisible();
});

test("optional unenrolled users are admitted without a custom skip request", async () => {
  vi.spyOn(accountApi, "session").mockResolvedValue({
    ...session("ready", true),
    totp_required: false,
  });
  const setupTotp = vi.spyOn(accountApi, "setupTotp");
  await show();
  expect(screen.getByText("Protected content")).toBeVisible();
  expect(setupTotp).not.toHaveBeenCalled();
});

test("required enrollment displays codes as local UX, not a backend activation", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("enroll_totp"))
    .mockResolvedValue(session("ready", true));
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue(setup);
  vi.spyOn(accountApi, "enroll").mockResolvedValue({
    status: 200,
    data: { type: "totp", created_at: 1, last_used_at: null },
  });
  vi.spyOn(accountApi, "codes").mockResolvedValue({
    status: 200,
    data: {
      unused_codes: ["SYNTHETIC-CODE"],
      total_code_count: 1,
      unused_code_count: 1,
      created_at: 1,
      last_used_at: null,
      type: "recovery_codes",
    },
  });
  await show();
  await screen.findByRole("img");
  change("Sechsstelliger Authenticator-Code", "123456");
  await act(async () => {
    fireEvent.submit(
      screen.getByRole("button", { name: "Authenticator aktivieren" }).closest("form")!,
    );
  });
  expect(await screen.findByText("SYNTHETIC-CODE")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /sicher gespeichert/ }));
  expect(screen.getByText("Protected content")).toBeVisible();
});

test("late recovery-code response is ignored after session invalidation", async () => {
  const state = vi.spyOn(accountApi, "session").mockResolvedValue(session("enroll_totp"));
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue(setup);
  vi.spyOn(accountApi, "enroll").mockResolvedValue({
    status: 200,
    data: { type: "totp", created_at: 1, last_used_at: null },
  });
  let resolve!: (value: Awaited<ReturnType<typeof accountApi.codes>>) => void;
  vi.spyOn(accountApi, "codes").mockReturnValue(
    new Promise((done) => {
      resolve = done;
    }),
  );
  await show();
  await screen.findByRole("img");
  change("Sechsstelliger Authenticator-Code", "123456");
  fireEvent.submit(
    screen.getByRole("button", { name: "Authenticator aktivieren" }).closest("form")!,
  );
  await waitFor(() => expect(accountApi.codes).toHaveBeenCalled());
  state.mockResolvedValue(session("login"));
  await act(async () => {
    window.dispatchEvent(new Event("session-invalidated"));
  });
  await act(async () => {
    resolve({
      status: 200,
      data: {
        unused_codes: ["OLD-ACCOUNT-CODE"],
        total_code_count: 1,
        unused_code_count: 1,
        created_at: 1,
        last_used_at: null,
        type: "recovery_codes",
      },
    });
  });
  expect(screen.queryByText("OLD-ACCOUNT-CODE")).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Anmelden" })).toBeVisible();
});

test("personal security offers optional enrollment and cancellation", async () => {
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue(setup);
  render(
    <PersonalSecurity
      session={{ ...session("ready", true), totp_required: false }}
      refresh={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Authenticator einrichten" }));
  expect(await screen.findByRole("img", { name: /QR-Code/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
  expect(screen.queryByRole("img")).not.toBeInTheDocument();
});

test("personal password change never sends a null MFA code for unenrolled users", async () => {
  const refresh = vi.fn();
  const reauthenticate = vi.spyOn(accountApi, "reauthenticate").mockResolvedValue(authenticated);
  const password = vi.spyOn(accountApi, "changePassword").mockResolvedValue(authenticated);
  const challenge = vi.spyOn(accountApi, "challenge");
  render(
    <PersonalSecurity
      session={{ ...session("ready", true), totp_required: false }}
      refresh={refresh}
    />,
  );
  change("Aktuelles Passwort", "synthetic-current-password");
  change(/^Neues Passwort \(/, "synthetic-new-password");
  change("Neues Passwort wiederholen", "synthetic-new-password");
  fireEvent.click(screen.getByRole("button", { name: "Passwort ändern" }));
  await waitFor(() =>
    expect(password).toHaveBeenCalledWith("synthetic-current-password", "synthetic-new-password"),
  );
  expect(reauthenticate).toHaveBeenCalledWith("synthetic-current-password");
  expect(challenge).not.toHaveBeenCalled();
});
