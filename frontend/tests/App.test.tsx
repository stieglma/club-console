import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { App } from "@/App";
import { accountApi } from "@/api/accounts";
import { AppLink } from "@/lib/navigation";
import { navigationGroups } from "@/lib/pages";

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  vi.spyOn(accountApi, "session").mockResolvedValue({
    authenticated: true,
    admitted: true,
    step: "ready",
    email: "test@example.org",
    technical_admin: true,
    totp_required: true,
    totp_enrolled: true,
    permissions: ["members.read", "finance.read", "club_settings.read", "users.read"],
  });
  vi.stubGlobal(
    "matchMedia",
    vi
      .fn()
      .mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  );
  vi.stubGlobal("scrollTo", vi.fn());
  Object.defineProperties(HTMLDialogElement.prototype, {
    close: {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.removeAttribute("open");
      },
    },
    showModal: {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.setAttribute("open", "");
      },
    },
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLDialogElement.prototype, "close");
  Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal");
});
async function renderApp() {
  await act(async () => {
    render(<App />);
  });
}
const pages = navigationGroups.flatMap((group) => group.pages);

test("access readers get group navigation without audit or account administration", async () => {
  vi.mocked(accountApi.session).mockResolvedValue({
    authenticated: true,
    admitted: true,
    step: "ready",
    email: "reader@example.org",
    technical_admin: false,
    totp_enrolled: false,
    totp_required: false,
    permissions: ["access.read"],
  });
  await renderApp();
  expect(screen.getByRole("link", { name: "Zugriffsgruppen" })).toHaveAttribute("href", "/access");
  expect(screen.queryByRole("link", { name: /Änderungsprotokoll/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Benutzerkonten" })).not.toBeInTheDocument();
});

test("home is neutral and retains utility links without implying member access", async () => {
  await renderApp();
  expect(screen.getByRole("heading", { level: 1, name: "Übersicht" })).toBeVisible();
  expect(
    screen.queryByRole("heading", { name: "Noch nicht implementiert" }),
  ).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Mitglieder — geplant" })).not.toHaveAttribute(
    "aria-current",
  );
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Third-party notices" })).toHaveAttribute(
    "href",
    "/third-party/THIRD_PARTY_NOTICES.txt",
  );
  expect(screen.getByRole("link", { name: "API-Beispiel" })).not.toHaveAttribute("aria-current");
  expect(screen.getByRole("link", { name: "Zum Inhalt springen" })).toHaveAttribute(
    "href",
    "#main-content",
  );
  expect(document.title).toBe("Übersicht · Club Console");
});
test.each(pages)(
  "direct navigation to $path selects $title and opens its group",
  async ({ path, title }) => {
    window.history.replaceState(null, "", path);
    await renderApp();
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeVisible();
    expect(screen.getByRole("link", { name: `${title} — geplant` })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("heading", { name: "Noch nicht implementiert" })).toBeVisible();
  },
);
test("route changes update content, title and focus, including browser history events", async () => {
  await renderApp();
  fireEvent.click(screen.getByRole("link", { name: "Kontakte — geplant" }));
  expect(window.location.pathname).toBe("/contacts");
  expect(screen.getByRole("heading", { level: 1, name: "Kontakte" })).toBeVisible();
  expect(screen.getByRole("main")).toHaveFocus();
  expect(document.title).toBe("Kontakte · Club Console");
  act(() => {
    window.history.replaceState(null, "", "/settings/club");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  expect(screen.getByRole("heading", { level: 1, name: "Vereinsdaten" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Einstellungen" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  fireEvent.click(screen.getByRole("link", { name: "API-Beispiel" }));
  expect(screen.getByRole("heading", { level: 1, name: "API-Beispiel" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Nachricht" })).toBeVisible();
  expect(
    screen.queryByRole("heading", { name: "Noch nicht implementiert" }),
  ).not.toBeInTheDocument();
});
test("groups collapse independently; icon-only navigation retains all accessible destinations", async () => {
  await renderApp();
  const settings = screen.getByRole("button", { name: "Einstellungen" });
  expect(settings).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(settings);
  fireEvent.click(screen.getByRole("button", { name: "Finanzen" }));
  expect(screen.queryByRole("link", { name: "Rechnungen — geplant" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Vereinsdaten — geplant" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Sidebar einklappen" }));
  expect(screen.getByRole("button", { name: "Sidebar erweitern" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  for (const page of pages)
    expect(screen.getByRole("link", { name: `${page.title} — geplant` })).toHaveAttribute(
      "title",
      `${page.title} — geplant`,
    );
  fireEvent.click(screen.getByRole("button", { name: "Sidebar erweitern" }));
  expect(settings).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("button", { name: "Finanzen" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
});
test("mobile menu opens and closes on selection and has an explicit close control", async () => {
  await renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Menü öffnen" }));
  const dialog = screen.getByRole("dialog", { name: "Navigationsmenü" });
  fireEvent.click(within(dialog).getByRole("link", { name: "Kontakte — geplant" }));
  expect(dialog).not.toHaveAttribute("open");
  expect(screen.getByRole("heading", { level: 1, name: "Kontakte" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Menü öffnen" }));
  fireEvent.click(within(dialog).getByRole("button", { name: "Menü schließen" }));
  expect(dialog).not.toHaveAttribute("open");
});
test.each(["/missing", "/design", "/members/missing"])(
  "unknown route %s has a recoverable not-found page",
  async (path) => {
    window.history.replaceState(null, "", path);
    await renderApp();
    expect(screen.getByRole("heading", { level: 1, name: "Seite nicht gefunden" })).toBeVisible();
    fireEvent.click(within(screen.getByRole("main")).getByRole("link", { name: "Übersicht" }));
    expect(screen.getByRole("heading", { level: 1, name: "Übersicht" })).toBeVisible();
  },
);
test("trailing slashes resolve the same page", async () => {
  window.history.replaceState(null, "", "/settings/club/");
  await renderApp();
  expect(screen.getByRole("heading", { level: 1, name: "Vereinsdaten" })).toBeVisible();
});
test("API example accepts multiple trailing slashes", async () => {
  window.history.replaceState(null, "", "/tools/api-example///");
  await renderApp();
  expect(screen.getByRole("heading", { level: 1, name: "API-Beispiel" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Nachricht" })).toBeVisible();
});
test("links preserve native modifier, target, external and cancelled navigation behavior", () => {
  render(
    <>
      <AppLink href="/contacts">Contacts</AppLink>
      <AppLink href="/members" target="_blank">
        New tab
      </AppLink>
      <AppLink href="https://example.invalid">External</AppLink>
      <AppLink href="/families" onClick={(event) => event.preventDefault()}>
        Cancelled
      </AppLink>
    </>,
  );
  const contacts = screen.getByRole("link", { name: "Contacts" });
  expect(fireEvent.click(contacts, { ctrlKey: true })).toBe(true);
  expect(fireEvent.click(contacts, { metaKey: true })).toBe(true);
  expect(fireEvent.click(screen.getByRole("link", { name: "New tab" }))).toBe(true);
  expect(fireEvent.click(screen.getByRole("link", { name: "External" }))).toBe(true);
  fireEvent.click(screen.getByRole("link", { name: "Cancelled" }));
  expect(window.location.pathname).toBe("/");
});
test("accounts without member-directory access do not see its links and direct routing is forbidden", async () => {
  vi.mocked(accountApi.session).mockResolvedValue({
    authenticated: true,
    admitted: true,
    step: "ready",
    permissions: ["profile.read"],
    email: "member@example.org",
    technical_admin: false,
    totp_required: true,
    totp_enrolled: true,
  });
  window.history.replaceState(null, "", "/members");
  await renderApp();
  expect(screen.queryByRole("link", { name: "Mitglieder — geplant" })).not.toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("keine Berechtigung");
});
