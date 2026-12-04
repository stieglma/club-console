import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { accountApi } from "@/api/accounts";
import type { SessionResponse } from "@/api/generated/types.gen";
import { Administration } from "@/components/Administration";

const ordinary = {
  id: 2,
  identity: "00000000-0000-4000-8000-000000000002",
  username: "ordinary",
  state: "active",
  technical_admin: false,
  bootstrap: false,
  groups: [],
};
const technical = { ...ordinary, id: 1, username: "technical", technical_admin: true };
const session = (permissions: string[] = [], admin = false): SessionResponse => ({
  authenticated: true,
  admitted: true,
  step: "ready",
  username: "current",
  permissions,
  technical_admin: admin,
  totp_enrolled: false,
  totp_required: false,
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
  vi.spyOn(accountApi, "audit").mockResolvedValue({ count: 0, items: [] });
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

function accounts() {
  return render(
    <Administration
      section="accounts"
      session={session(["users.read", "users.write"])}
      refresh={refresh}
    />,
  );
}
async function editor() {
  await screen.findByText(ordinary.username);
  fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
  return screen.getByRole("dialog", { name: "Benutzerkonto bearbeiten" });
}

test("access readers inspect groups without mutation or audit access", async () => {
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
  expect(configure).not.toHaveBeenCalled();
  expect(remove).not.toHaveBeenCalled();
  view.rerender(
    <Administration section="audit" session={session(["access.read"])} refresh={refresh} />,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
  expect(accountApi.audit).not.toHaveBeenCalled();
});

test("deleted audit identities remain visible independently of nullable FKs", async () => {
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

test("missing account permission denies without protected requests", () => {
  render(<Administration section="accounts" session={session()} refresh={refresh} />);
  expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
  expect(accountApi.accounts).not.toHaveBeenCalled();
});

test("readers cannot create or edit accounts", async () => {
  render(<Administration section="accounts" session={session(["users.read"])} refresh={refresh} />);
  expect(await screen.findByText(ordinary.username)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Konto anlegen" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Bearbeiten" })).not.toBeInTheDocument();
});

test("username and group changes use the same editor without email inputs", async () => {
  const update = vi.spyOn(accountApi, "update").mockResolvedValue(ordinary);
  const membership = vi.spyOn(accountApi, "memberships").mockResolvedValue(ordinary);
  accounts();
  const dialog = await editor();
  fireEvent.change(within(dialog).getByLabelText("Benutzername"), {
    target: { value: "changed.user" },
  });
  expect(dialog.querySelector('input[type="email"]')).toBeNull();
  fireEvent.click(within(dialog).getByLabelText("Mitglied"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));
  await waitFor(() =>
    expect(update).toHaveBeenCalledWith(ordinary.id, { username: "changed.user" }),
  );
  await waitFor(() => expect(membership).toHaveBeenCalledWith(ordinary.id, [1]));
});

test("creation shows backend temporary password once and discards it on close", async () => {
  const created = {
    ...ordinary,
    id: 3,
    username: "new.user",
    temporary_password: "synthetic-temp-password",
  };
  const create = vi.spyOn(accountApi, "create").mockResolvedValue(created);
  vi.mocked(accountApi.accounts)
    .mockResolvedValueOnce({ items: [ordinary], count: 1 })
    .mockResolvedValue({ items: [created, ordinary], count: 2 });
  accounts();
  await screen.findByText(ordinary.username);
  fireEvent.click(screen.getByRole("button", { name: "Konto anlegen" }));
  const creation = screen.getByRole("dialog", { name: "Konto anlegen" });
  const input = within(creation).getByLabelText("Benutzername");
  expect(input).toHaveAttribute("pattern", "[A-Za-z0-9_.-]+");
  fireEvent.change(input, { target: { value: created.username } });
  fireEvent.click(within(creation).getByRole("button", { name: "Konto anlegen" }));
  await waitFor(() => expect(create).toHaveBeenCalledWith(created.username));
  const dialog = await screen.findByRole("dialog", { name: "Benutzerkonto bearbeiten" });
  expect(within(dialog).getByLabelText(/Temporäres Passwort/)).toHaveValue(
    created.temporary_password,
  );
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  fireEvent.click(within(dialog).getByRole("button", { name: "Schließen" }));
  expect(screen.queryByDisplayValue(created.temporary_password)).not.toBeInTheDocument();
});

test("creation cancellation never sends credentials", async () => {
  const create = vi.spyOn(accountApi, "create");
  accounts();
  await screen.findByText(ordinary.username);
  fireEvent.click(screen.getByRole("button", { name: "Konto anlegen" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Abbrechen" }));
  expect(create).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("lost temporary password is replaced rather than retrieved", async () => {
  const recovery = vi.spyOn(accountApi, "recovery").mockResolvedValue({
    temporary_password: "synthetic-replacement",
    notification_required: true,
  });
  accounts();
  const dialog = await editor();
  fireEvent.click(within(dialog).getByRole("button", { name: "Temporäres Passwort ausstellen" }));
  await waitFor(() => expect(recovery).toHaveBeenCalledWith(ordinary.id));
  expect(await within(dialog).findByDisplayValue("synthetic-replacement")).toBeVisible();
});

test("deletion requires explicit confirmation", async () => {
  const remove = vi.spyOn(accountApi, "deleteAccount").mockResolvedValue({ success: true });
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  accounts();
  const dialog = await editor();
  fireEvent.click(within(dialog).getByRole("button", { name: "Benutzerkonto löschen" }));
  expect(remove).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  fireEvent.click(within(dialog).getByRole("button", { name: "Benutzerkonto löschen" }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith(ordinary.id));
});
