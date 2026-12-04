import { expect, test } from "@playwright/test";

test("Navigation, icon-only sidebar and browser history keep the correct page selected", async ({
  page,
}) => {
  await test.step("Given the neutral authenticated landing page", async () => {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { level: 1, name: "Übersicht", exact: true }),
    ).toBeVisible();
  });
  await test.step("When a visitor navigates with both sidebar states", async () => {
    await page.getByRole("link", { name: "Kontakte — geplant", exact: true }).click();
    await expect(page).toHaveURL(/\/contacts$/);
    await expect(page.getByRole("main")).toBeFocused();
    await page.getByRole("button", { name: "Sidebar einklappen" }).click();
    const club = page.getByRole("link", { name: "Vereinsdaten — geplant", exact: true });
    await expect(club).toHaveAttribute("title", "Vereinsdaten — geplant");
    await club.click();
    await page.getByRole("button", { name: "Sidebar erweitern" }).click();
    await expect(page.getByRole("button", { name: "Einstellungen", exact: true })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    await expect(club).toHaveAttribute("aria-current", "page");
  });
  await test.step("Then back, forward and refresh preserve real routes and planned status", async () => {
    await page.goBack();
    await expect(
      page.getByRole("heading", { level: 1, name: "Kontakte", exact: true }),
    ).toBeVisible();
    await page.goForward();
    await expect(
      page.getByRole("heading", { level: 1, name: "Vereinsdaten", exact: true }),
    ).toBeVisible();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Noch nicht implementiert" })).toBeVisible();
  });
});

test("Keyboard users can skip navigation and operate expandable groups", async ({ page }) => {
  await test.step("Given a keyboard user opens the application", async () => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Übersicht", exact: true })).toBeVisible();
  });
  await test.step("When they skip navigation and expand settings", async () => {
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Zum Inhalt springen" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused();
    const settings = page.getByRole("button", { name: "Einstellungen", exact: true });
    await settings.focus();
    await page.keyboard.press("Enter");
    await expect(settings).toHaveAttribute("aria-expanded", "true");
  });
  await test.step("Then they can reach a page and focus moves to its content", async () => {
    await page.keyboard.press("Tab");
    await expect(
      page.getByRole("link", { name: "Vereinsdaten — geplant", exact: true }),
    ).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused();
    await expect(
      page.getByRole("heading", { level: 1, name: "Vereinsdaten", exact: true }),
    ).toBeVisible();
  });
});

test("Small screens use an accessible left drawer with Escape and focus restoration", async ({
  page,
}) => {
  await test.step("Given a visitor on a small screen", async () => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/");
    await expect(page.getByRole("complementary", { name: "Seitennavigation" })).not.toBeVisible();
  });
  const open = page.getByRole("button", { name: "Menü öffnen" });
  const dialog = page.getByRole("dialog", { name: "Navigationsmenü" });
  await test.step("When they open and dismiss the drawer with Escape", async () => {
    await open.click();
    await expect(dialog).toBeVisible();
    await expect(dialog.locator(":focus")).toHaveCount(1);
    await page.keyboard.press("Escape");
    await expect(dialog).not.toBeVisible();
    await expect(open).toBeFocused();
  });
  await test.step("Then navigation closes the drawer and desktop resizing restores the sidebar", async () => {
    await open.click();
    await dialog.getByRole("link", { name: "Familien — geplant", exact: true }).click();
    await expect(dialog).not.toBeVisible();
    await expect(
      page.getByRole("heading", { level: 1, name: "Familien", exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("main")).toBeFocused();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    await open.click();
    await page.setViewportSize({ width: 1280, height: 900 });
    await expect(dialog).not.toBeVisible();
    await expect(page.getByRole("complementary", { name: "Seitennavigation" })).toBeVisible();
  });
});

test("Unknown routes show a recovery link instead of pretending to be implemented", async ({
  page,
}) => {
  await test.step("Given an unknown frontend URL", async () => {
    await page.goto("/not-a-page");
    await expect(
      page.getByRole("heading", { level: 1, name: "Seite nicht gefunden" }),
    ).toBeVisible();
  });
  await test.step("When the visitor follows the recovery link", async () => {
    await page.getByRole("main").getByRole("link", { name: "Übersicht" }).click();
  });
  await test.step("Then the neutral landing page is available", async () => {
    await expect(
      page.getByRole("heading", { level: 1, name: "Übersicht", exact: true }),
    ).toBeVisible();
  });
});
