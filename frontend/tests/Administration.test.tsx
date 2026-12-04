import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { accountApi } from "@/api/accounts";
import type { SessionResponse } from "@/api/generated/types.gen";
import { Administration } from "@/components/Administration";
const ordinary = {
  id: 2,
  identity: "00000000-0000-4000-8000-000000000002",
  email: "ordinary@example.org",
  state: "active",
  technical_admin: false,
  bootstrap: false,
  groups: [],
};
const technical = { ...ordinary, id: 1, email: "technical@example.org", technical_admin: true };
const session = (permissions: string[] = [], admin = false): SessionResponse => ({
  authenticated: true,
  admitted: true,
  step: "ready",
  email: "current@example.org",
  permissions,
  technical_admin: admin,
  totp_enrolled: false,
});
const refresh = vi.fn<() => Promise<void>>();
beforeEach(() => {
  refresh.mockReset().mockResolvedValue();
  vi.spyOn(accountApi, "accounts").mockResolvedValue({ items: [technical, ordinary], count: 2 });
  vi.spyOn(accountApi, "groups").mockResolvedValue({
    groups: [
      {
        id: 1,
        name: "Mitglied",
        roles: [],
        membership_management: "user_admin",
        broad_delegation: false,
      },
    ],
    roles: [{ id: "own_profile_reader", permissions: ["profile.read"] }],
  });
  vi.spyOn(accountApi, "audit").mockResolvedValue({
    count: 60,
    items: [
      {
        id: 7,
        action: "account.created",
        actor_id: 1,
        target_id: 2,
        actor_label: "technical@example.org",
        target_label: ordinary.email,
        occurred_at: "2025-01-01T00:00:00Z",
        details: {},
      },
    ],
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.removeAttribute("open");
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    },
  });
});
afterEach(() => vi.restoreAllMocks());
test("access readers can inspect groups but cannot mutate or open audit", async () => {
  const configure = vi.spyOn(accountApi, "configure");
  const remove = vi.spyOn(accountApi, "deleteGroup");
  const view = render(
    <Administration section="groups" session={session(["access.read"])} refresh={refresh} />,
  );
  expect(await screen.findByRole("heading", { name: "Mitglied" })).toBeVisible();
  expect(screen.getByDisplayValue("Mitglied")).toBeDisabled();
  expect(
    screen.getByRole("checkbox", { name: /Weitreichende Zuweisungsbefugnis/i }),
  ).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Speichern" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Löschen" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Neue Gruppe" })).not.toBeInTheDocument();
  expect(configure).not.toHaveBeenCalled();
  expect(remove).not.toHaveBeenCalled();
  view.rerender(
    <Administration section="audit" session={session(["access.read"])} refresh={refresh} />,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
  expect(accountApi.audit).not.toHaveBeenCalled();
});

test("deleted audit identities remain visible instead of becoming system events", async () => {
  const actor = "00000000-0000-4000-8000-000000000003";
  const target = "00000000-0000-4000-8000-000000000004";
  vi.mocked(accountApi.audit).mockResolvedValue({
    count: 1,
    items: [
      {
        id: 8,
        action: "account.updated",
        actor_id: null,
        target_id: null,
        actor_label: null,
        target_label: null,
        actor_identity: actor,
        target_identity: target,
        occurred_at: "2025-01-01T00:00:00Z",
        details: {},
      },
    ],
  });
  render(<Administration section="audit" session={session([], true)} refresh={refresh} />);
  expect(await screen.findByText(actor)).toBeVisible();
  expect(screen.getByText(target)).toBeVisible();
  expect(screen.queryByText("System / Betreiber")).not.toBeInTheDocument();
});

test("missing account permission denies the view without protected requests", () => {
  render(<Administration section="accounts" session={session()} refresh={refresh} />);
  expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
  expect(accountApi.accounts).not.toHaveBeenCalled();
});
test.each(["groups", "audit"] as const)(
  "ordinary account managers cannot open technical %s administration",
  (section) => {
    render(
      <Administration
        section={section}
        session={session(["users.read", "users.write"])}
        refresh={refresh}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
    expect(accountApi.groups).not.toHaveBeenCalled();
    expect(accountApi.audit).not.toHaveBeenCalled();
  },
);
test("read-only users see a compact account table with no mutation controls", async () => {
  render(<Administration section="accounts" session={session(["users.read"])} refresh={refresh} />);
  expect(await screen.findByText(ordinary.email)).toBeVisible();
  expect(screen.getByRole("table")).toBeVisible();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Bearbeiten" })).not.toBeInTheDocument();
});
test("account editors are collapsed and protected technical accounts cannot be edited", async () => {
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  const cell = await screen.findByText(technical.email);
  expect(within(cell.closest("tr")!).queryByRole("button")).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Einrichtungs-/Passwortlink ausstellen" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  const editor = screen.getByRole("dialog", { name: "Benutzerkonto bearbeiten" });
  expect(within(editor).getByText(ordinary.identity)).toBeVisible();
  expect(within(editor).getByText(ordinary.identity).closest("header")).toHaveTextContent(
    ordinary.email,
  );
  expect(
    within(editor).getByRole("button", { name: "Einrichtungs-/Passwortlink ausstellen" }),
  ).toBeVisible();
});
test("account deletion requires confirmation and refreshes the list", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const remove = vi.spyOn(accountApi, "deleteAccount").mockResolvedValue({ success: true });
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  const button = screen.getByRole("button", { name: "Benutzerkonto löschen" });
  fireEvent.click(button);
  expect(remove).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  vi.mocked(accountApi.accounts).mockResolvedValue({ items: [technical], count: 1 });
  fireEvent.click(button);
  await waitFor(() => expect(remove).toHaveBeenCalledWith(ordinary.id));
  await waitFor(() => expect(screen.queryByText(ordinary.email)).not.toBeInTheDocument());
  expect(refresh).toHaveBeenCalledOnce();
});
test("dialog saves email and groups from one form and can be cancelled", async () => {
  const update = vi.spyOn(accountApi, "update").mockResolvedValue(ordinary);
  const memberships = vi.spyOn(accountApi, "memberships").mockResolvedValue(ordinary);
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  const editor = screen.getByRole("dialog", { name: "Benutzerkonto bearbeiten" });
  fireEvent.change(within(editor).getByLabelText("Anmelde-E-Mail"), {
    target: { value: "changed@example.org" },
  });
  fireEvent.click(within(editor).getByLabelText("Mitglied"));
  fireEvent.click(within(editor).getByRole("button", { name: "Speichern" }));
  await waitFor(() =>
    expect(update).toHaveBeenCalledWith(ordinary.id, { email: "changed@example.org" }),
  );
  await waitFor(() => expect(memberships).toHaveBeenCalledWith(ordinary.id, [1]));
  await waitFor(() =>
    expect(within(editor).getByRole("button", { name: "Abbrechen" })).toBeEnabled(),
  );
  fireEvent.click(within(editor).getByRole("button", { name: "Abbrechen" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Bearbeiten" })).toBeVisible();
});
test("creation immediately shows the setup link inside the new account, not above the list", async () => {
  const created = {
    ...ordinary,
    id: 3,
    email: "new@example.org",
    setup_link: "http://localhost/setup#token=public-fixture",
  };
  const create = vi.spyOn(accountApi, "create").mockResolvedValue(created);
  vi.mocked(accountApi.accounts)
    .mockResolvedValueOnce({ items: [ordinary], count: 1 })
    .mockResolvedValue({ items: [created, ordinary], count: 2 });
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  const createButton = screen.getByRole("button", { name: "Konto anlegen" });
  expect(createButton.closest("th")).toHaveClass("account-table-actions");
  fireEvent.click(createButton);
  const creation = screen.getByRole("dialog", { name: "Konto anlegen" });
  fireEvent.change(within(creation).getByLabelText("Anmelde-E-Mail"), {
    target: { value: created.email },
  });
  fireEvent.click(within(creation).getByRole("button", { name: "Konto anlegen" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith(created.email));
  const editor = await screen.findByRole("dialog", { name: "Benutzerkonto bearbeiten" });
  expect(within(editor).getByLabelText(/Persönlicher Einrichtungslink/)).toHaveValue(
    created.setup_link,
  );
  expect(within(editor).getByLabelText("Mitglied")).toBeVisible();
  expect(screen.queryByRole("dialog", { name: "Konto anlegen" })).not.toBeInTheDocument();
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
});
test("creation can be cancelled without creating an account", async () => {
  const create = vi.spyOn(accountApi, "create");
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  fireEvent.click(screen.getByRole("button", { name: "Konto anlegen" }));
  const dialog = screen.getByRole("dialog", { name: "Konto anlegen" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Abbrechen" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});
test("reissued links remain attached to their account", async () => {
  vi.spyOn(accountApi, "recovery").mockResolvedValue({
    link: "http://localhost/setup#token=replacement",
    expires_in_hours: 24,
    notification_required: true,
  });
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  const editor = screen.getByRole("dialog", { name: "Benutzerkonto bearbeiten" });
  fireEvent.click(
    within(editor).getByRole("button", { name: "Einrichtungs-/Passwortlink ausstellen" }),
  );
  await waitFor(() =>
    expect(within(editor).getByLabelText(/Persönlicher Einrichtungslink/)).toHaveValue(
      "http://localhost/setup#token=replacement",
    ),
  );
});
test("stale authentication is confirmed only for the requested action and retries once", async () => {
  const reset = vi
    .spyOn(accountApi, "reset")
    .mockRejectedValueOnce(Object.assign(new Error(), { code: "reauthentication_required" }))
    .mockResolvedValue({ success: true });
  const reauthenticate = vi.spyOn(accountApi, "reauthenticate").mockResolvedValue({
    status: 200,
    data: {
      methods: [],
      user: { display: "Fixture", username: "fixture", has_usable_password: true },
    },
    meta: { is_authenticated: true },
  });
  const factor = vi.spyOn(accountApi, "challenge");
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
  await screen.findByText(ordinary.email);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  fireEvent.click(screen.getByRole("button", { name: "Authenticator zurücksetzen" }));
  const dialog = await screen.findByRole("dialog", { name: "Aktion bestätigen" });
  fireEvent.change(within(dialog).getByLabelText("Aktuelles Passwort"), {
    target: { value: "public-fixture-password" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Bestätigen und fortfahren" }));
  await waitFor(() => expect(reset).toHaveBeenCalledTimes(2));
  expect(reauthenticate).toHaveBeenCalledWith("public-fixture-password");
  expect(factor).not.toHaveBeenCalled();
});
test("technical administrators edit localized roles and group policy", async () => {
  const save = vi.spyOn(accountApi, "configure").mockResolvedValue({
    id: 1,
    name: "Aktive",
    roles: ["own_profile_reader"],
    membership_management: "user_admin",
    broad_delegation: false,
  });
  render(<Administration section="groups" session={session([], true)} refresh={refresh} />);
  const heading = await screen.findByRole("heading", { name: "Mitglied" });
  const article = within(heading.closest("article")!);
  fireEvent.change(article.getByLabelText("Gruppenname"), { target: { value: "Aktive" } });
  fireEvent.click(article.getByRole("checkbox", { name: /^Eigenes Profil lesen/ }));
  fireEvent.click(article.getByRole("button", { name: "Speichern" }));
  await waitFor(() =>
    expect(save).toHaveBeenCalledWith({
      id: 1,
      name: "Aktive",
      roles: ["own_profile_reader"],
      membership_management: "user_admin",
      broad_delegation: false,
    }),
  );
});
test("audit displays readable system actions and attribution, never raw JSON or routes", async () => {
  render(<Administration section="audit" session={session([], true)} refresh={refresh} />);
  await screen.findByText("Benutzerkonto angelegt");
  expect(screen.getByText(ordinary.email)).toBeVisible();
  expect(screen.getByText(technical.email)).toBeVisible();
  expect(screen.queryByText("account.created")).not.toBeInTheDocument();
  expect(document.querySelector("pre")).toBeNull();
  expect(screen.getByText("1–25 / 60")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Weiter" }));
  await waitFor(() => expect(accountApi.audit).toHaveBeenLastCalledWith(25));
  expect(screen.getByText("26–50 / 60")).toBeVisible();
});
test("backend errors never render untrusted server details", async () => {
  vi.mocked(accountApi.accounts).mockRejectedValueOnce(
    Object.assign(new Error("private-server-detail"), { code: "private-server-detail" }),
  );
  render(<Administration section="accounts" session={session(["users.read"])} refresh={refresh} />);
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent(
      "Die Anfrage konnte nicht ausgeführt werden",
    ),
  );
  expect(screen.queryByText(/private-server-detail/)).not.toBeInTheDocument();
});
