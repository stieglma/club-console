import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { Authentication, PersonalSecurity } from "@/components/Authentication";
import { accountApi } from "@/api/accounts";

const session = (step: string, admitted = false) => ({
  authenticated: step !== "login" && step !== "challenge_login",
  admitted,
  step,
  email: "person@example.org",
  technical_admin: false,
  permissions: [],
  totp_required: true,
  totp_enrolled: false,
});
async function show() {
  await act(async () => {
    render(<Authentication>{() => <h1>Protected content</h1>}</Authentication>);
  });
}
beforeEach(() => {
  window.history.replaceState(null, "", "/");
});
afterEach(() => vi.restoreAllMocks());

test("anonymous navigation shows login without mounting protected content", async () => {
  vi.spyOn(accountApi, "session").mockResolvedValue(session("login"));
  await show();
  expect(screen.getByRole("heading", { name: "Anmelden" })).toBeVisible();
  expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  expect(screen.queryByText(/registrieren|Passwort vergessen/i)).not.toBeInTheDocument();
});
test("a setup link is exchanged once and removed from the URL before showing the password form", async () => {
  window.history.replaceState(null, "", "/setup#token=synthetic-fixture-token");
  const exchange = vi.spyOn(accountApi, "exchange").mockResolvedValue(session("password"));
  await show();
  expect(exchange).toHaveBeenCalledExactlyOnceWith("synthetic-fixture-token");
  expect(window.location.hash).toBe("");
  expect(screen.getByLabelText(/^Neues Passwort \(/)).toBeVisible();
  expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
});
test("first-password submission resumes TOTP setup without granting admission", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("password"))
    .mockResolvedValue(session("enroll_totp"));
  const password = vi.spyOn(accountApi, "setupPassword").mockResolvedValue(session("enroll_totp"));
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue({
    secret: "SYNTHETICSECRET",
    qr_code: "data:image/svg+xml;base64,PHN2Zy8+",
  });
  await show();
  fireEvent.change(screen.getByLabelText(/^Neues Passwort \(/), {
    target: { value: "synthetic-password-731" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort wiederholen"), {
    target: { value: "synthetic-password-731" },
  });
  await act(async () =>
    fireEvent.submit(screen.getByRole("button", { name: "Weiter" }).closest("form")!),
  );
  expect(password).toHaveBeenCalledWith("synthetic-password-731");
  expect(screen.getByRole("img", { name: /QR-Code/ })).toHaveAttribute(
    "src",
    "data:image/svg+xml;base64,PHN2Zy8+",
  );
  expect(screen.getByText("SYNTHETICSECRET")).not.toBeVisible();
  expect(screen.queryByRole("button", { name: "Jetzt überspringen" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByText("QR-Code lässt sich nicht scannen?"));
  expect(screen.getByText("SYNTHETICSECRET")).toBeVisible();
  expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
});
test("an interrupted factor challenge restores the pending allauth flow", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce(session("challenge_login"))
    .mockResolvedValue(session("ready", true));
  const challenge = vi
    .spyOn(accountApi, "challenge")
    .mockResolvedValue({ status: 401, data: { flows: [] }, meta: { is_authenticated: false } });
  await show();
  fireEvent.change(screen.getByLabelText("Authenticator- oder Wiederherstellungscode"), {
    target: { value: "123456" },
  });
  await act(async () =>
    fireEvent.submit(screen.getByRole("button", { name: "Weiter" }).closest("form")!),
  );
  expect(challenge).toHaveBeenCalledWith("123456", true);
  expect(screen.getByText("Protected content")).toBeVisible();
});
test("optional setup offers an explicit skip without activating an authenticator", async () => {
  vi.spyOn(accountApi, "session")
    .mockResolvedValueOnce({ ...session("enroll_totp"), totp_required: false })
    .mockResolvedValue({ ...session("ready", true), totp_required: false });
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue({
    secret: "SYNTHETICSECRET",
    qr_code: "data:image/svg+xml;base64,PHN2Zy8+",
  });
  const finish = vi.spyOn(accountApi, "finish").mockResolvedValue(session("ready", true));
  const enroll = vi.spyOn(accountApi, "enroll");
  await show();
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "Jetzt überspringen" })),
  );
  expect(finish).toHaveBeenCalledOnce();
  expect(enroll).not.toHaveBeenCalled();
  expect(screen.getByText("Protected content")).toBeVisible();
});
test("account security offers enrollment later with a QR code and cancellation", async () => {
  vi.spyOn(accountApi, "setupTotp").mockResolvedValue({
    secret: "SYNTHETICSECRET",
    qr_code: "data:image/svg+xml;base64,PHN2Zy8+",
  });
  render(
    <PersonalSecurity
      session={{ ...session("ready", true), totp_required: false }}
      refresh={vi.fn()}
    />,
  );
  expect(
    screen.queryByLabelText("Authenticator- oder Wiederherstellungscode"),
  ).not.toBeInTheDocument();
  await act(async () =>
    fireEvent.click(screen.getByRole("button", { name: "Authenticator einrichten" })),
  );
  expect(screen.getByRole("img", { name: /QR-Code/ })).toBeVisible();
  expect(screen.getAllByRole("heading", { name: "Authenticator einrichten" })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
  expect(screen.queryByRole("img")).not.toBeInTheDocument();
  expect(screen.getAllByRole("heading", { name: "Authenticator einrichten" })).toHaveLength(1);
});
test("login uses the shared club brand and only labels the identifier as email", async () => {
  vi.spyOn(accountApi, "session").mockResolvedValue(session("login"));
  await show();
  expect(screen.getByLabelText("E-Mail-Adresse")).toBeVisible();
  expect(screen.queryByText(/oder admin/)).not.toBeInTheDocument();
  expect(screen.getByText("club console")).toBeVisible();
  expect(screen.getByRole("button", { name: "Weiter" })).toHaveClass("auth-primary");
});
test("password confirmation is validated locally without making authentication requests", () => {
  const reauthenticate = vi.spyOn(accountApi, "reauthenticate");
  const change = vi.spyOn(accountApi, "changePassword");
  render(
    <PersonalSecurity
      session={{ ...session("ready", true), totp_required: false }}
      refresh={vi.fn()}
    />,
  );
  expect(screen.queryByRole("heading", { name: "Sicherheitsbestätigung" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Aktuelles Passwort"), {
    target: { value: "public-current-password" },
  });
  fireEvent.change(screen.getByLabelText(/^Neues Passwort \(/), {
    target: { value: "public-new-password" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort wiederholen"), {
    target: { value: "typing-mistake" },
  });
  fireEvent.submit(screen.getByRole("button", { name: "Passwort ändern" }).closest("form")!);
  expect(screen.getByRole("status")).toHaveTextContent("Passwörter stimmen nicht überein");
  expect(reauthenticate).not.toHaveBeenCalled();
  expect(change).not.toHaveBeenCalled();
});
test("password changes never send a null second-factor code for unenrolled accounts", async () => {
  const success = {
    status: 200 as const,
    data: {
      methods: [],
      user: { display: "Fixture", username: "fixture", has_usable_password: true },
    },
    meta: { is_authenticated: true },
  };
  const reauthenticate = vi.spyOn(accountApi, "reauthenticate").mockResolvedValue(success);
  const change = vi.spyOn(accountApi, "changePassword").mockResolvedValue(success);
  const challenge = vi.spyOn(accountApi, "challenge");
  render(
    <PersonalSecurity
      session={{ ...session("ready", true), totp_required: false }}
      refresh={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText("Aktuelles Passwort"), {
    target: { value: "public-current-password" },
  });
  fireEvent.change(screen.getByLabelText(/^Neues Passwort \(/), {
    target: { value: "public-new-password" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort wiederholen"), {
    target: { value: "public-new-password" },
  });
  await act(async () =>
    fireEvent.submit(screen.getByRole("button", { name: "Passwort ändern" }).closest("form")!),
  );
  expect(reauthenticate).toHaveBeenCalledWith("public-current-password");
  expect(change).toHaveBeenCalledWith("public-current-password", "public-new-password");
  expect(challenge).not.toHaveBeenCalled();
  expect(screen.getByRole("status")).toHaveTextContent("Ihr Passwort wurde geändert");
});
test.each([false, true])(
  "recovery codes cannot leak across setup flows (late response: %s)",
  async (late) => {
    const state = vi.spyOn(accountApi, "session").mockResolvedValue(session("recovery_codes"));
    let resolveOld!: (value: { data: { unused_codes: string[] } }) => void;
    const old = new Promise<{ data: { unused_codes: string[] } }>((resolve) => {
      resolveOld = resolve;
    });
    vi.spyOn(accountApi, "codes")
      .mockReturnValueOnce(old as ReturnType<typeof accountApi.codes>)
      .mockRejectedValueOnce(new Error("request failed"));
    await show();
    if (!late) await act(async () => resolveOld({ data: { unused_codes: ["OLD-ACCOUNT-CODE"] } }));
    state.mockResolvedValue(session("login"));
    await act(async () => {
      window.dispatchEvent(new Event("session-invalidated"));
    });
    state.mockResolvedValue(session("recovery_codes"));
    await act(async () => {
      window.dispatchEvent(new Event("session-invalidated"));
    });
    if (late) await act(async () => resolveOld({ data: { unused_codes: ["OLD-ACCOUNT-CODE"] } }));
    expect(screen.queryByText("OLD-ACCOUNT-CODE")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /gespeichert/i })).toBeDisabled();
  },
);

test("expired tokens produce a localized message without raw server errors", async () => {
  window.history.replaceState(null, "", "/setup#token=expired-fixture-token");
  vi.spyOn(accountApi, "exchange").mockRejectedValue(
    Object.assign(new Error("secret diagnostic"), { code: "invalid_setup_link" }),
  );
  await show();
  expect(screen.getByRole("alert")).toHaveTextContent("abgelaufen");
  expect(screen.queryByText("secret diagnostic")).not.toBeInTheDocument();
});
