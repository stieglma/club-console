import { expect, test } from "@playwright/test";

test("A technical administrator provisions accounts, assigns groups, and edits group content", async ({
  page,
}) => {
  await test.step("Given the account administration screen", async () => {
    await page.goto("/users");
    await expect(page.getByRole("heading", { level: 1, name: "Benutzerkonten" })).toBeVisible();
  });
  await test.step("When the administrator creates an account and assigns Mitglied", async () => {
    await page.getByRole("button", { name: "Konto anlegen" }).click();
    const create = page.getByRole("dialog", { name: "Konto anlegen" });
    await create.getByLabel("Anmelde-E-Mail").fill("ui-admin-e2e@example.org");
    await create.getByRole("button", { name: "Konto anlegen" }).click();
    const row = page.getByRole("dialog", { name: "Benutzerkonto bearbeiten" });
    await expect(row).toBeVisible();
    await expect(row.getByLabel(/Persönlicher Einrichtungslink/)).toHaveValue(/\/setup#token=/);
    const membership = row.getByRole("group", { name: "Zugriffsgruppen" });
    await membership.getByLabel("Mitglied", { exact: true }).check();
    const saved = page.waitForResponse(
      (response) => response.url().endsWith("/groups") && response.request().method() === "PUT",
    );
    await row.getByRole("button", { name: "Speichern", exact: true }).click();
    expect((await saved).status()).toBe(200);
    await page.reload();
    const accountRow = page.getByRole("row").filter({ hasText: "ui-admin-e2e@example.org" });
    await expect(accountRow.getByRole("button", { name: "Bearbeiten" })).toHaveAttribute(
      "aria-haspopup",
      "dialog",
    );
    await accountRow.getByRole("button", { name: "Bearbeiten" }).click();
    await expect(
      page
        .getByRole("dialog", { name: "Benutzerkonto bearbeiten" })
        .getByLabel("Mitglied", { exact: true }),
    ).toBeChecked();
  });
  await test.step("Then an editable German group name survives a full reload", async () => {
    await page.goto("/access");
    const group = page
      .locator("article")
      .filter({ has: page.getByRole("heading", { name: "Mitglied", exact: true }) });
    await group.getByLabel("Gruppenname").fill("Mitglied (angepasst)");
    const saved = page.waitForResponse(
      (response) => response.url().endsWith("/groups") && response.request().method() === "POST",
    );
    await group.getByRole("button", { name: "Speichern" }).click();
    expect((await saved).status()).toBe(200);
    await page.reload();
    await expect(
      page.getByRole("heading", { name: "Mitglied (angepasst)", exact: true }),
    ).toBeVisible();
  });
});
