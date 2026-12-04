import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vite-plus/test";
import { App } from "@/App";
import { AppLink } from "@/lib/navigation";
import { navigationGroups } from "@/lib/pages";

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  vi.stubGlobal(
    "matchMedia",
    vi
      .fn()
      .mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }),
  );
  vi.stubGlobal("scrollTo", vi.fn());
  // JSDOM does not implement dialog methods; native focus/escape behavior is covered in E2E.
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

const pages = navigationGroups.flatMap((group) => group.pages);

test("home opens Mitglieder with honest planned content and utility links", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "Mitglieder" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Noch nicht implementiert" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Mitglieder — geplant" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Third-party notices" })).toHaveAttribute(
    "href",
    "/third-party/THIRD_PARTY_NOTICES.txt",
  );
  expect(screen.getByRole("link", { name: "API-Beispiel" })).not.toHaveAttribute("aria-current");
  expect(screen.getByRole("link", { name: "Zum Inhalt springen" })).toHaveAttribute(
    "href",
    "#main-content",
  );
  expect(document.title).toBe("Mitglieder · Club Console");
});

test.each(pages)(
  "direct navigation to $path selects $title and opens its group",
  ({ path, title }) => {
    window.history.replaceState(null, "", path);
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeVisible();
    expect(screen.getByRole("link", { name: `${title} — geplant` })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("heading", { name: "Noch nicht implementiert" })).toBeVisible();
  },
);

test("route changes update content, title and focus, including browser history events", () => {
  render(<App />);
  const link = screen.getByRole("link", { name: "Kontakte — geplant" });
  fireEvent.click(link);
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
  expect(screen.getByRole("textbox", { name: "Message" })).toBeVisible();
  expect(
    screen.queryByRole("heading", { name: "Noch nicht implementiert" }),
  ).not.toBeInTheDocument();
});

test("groups collapse independently; icon-only navigation retains all accessible destinations", () => {
  render(<App />);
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

test("mobile menu opens and closes on selection and has an explicit close control", () => {
  render(<App />);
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
  (path) => {
    window.history.replaceState(null, "", path);
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "Seite nicht gefunden" })).toBeVisible();
    fireEvent.click(screen.getByRole("link", { name: "Zur Mitgliederseite" }));
    expect(screen.getByRole("heading", { level: 1, name: "Mitglieder" })).toBeVisible();
  },
);

test("trailing slashes resolve the same page", () => {
  window.history.replaceState(null, "", "/settings/club/");
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "Vereinsdaten" })).toBeVisible();
});

test("API example accepts multiple trailing slashes", () => {
  window.history.replaceState(null, "", "/tools/api-example///");
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "API-Beispiel" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Message" })).toBeVisible();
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
