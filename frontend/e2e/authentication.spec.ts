import { expect, test } from "@playwright/test";
import { codeFor } from "./auth-helpers";

test("username temp-password login, enrollment, recovery-code login and password change", async ({
  browser,
  page,
  request,
  baseURL,
}) => {
  const context = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  const owner = await context.newPage();
  try {
    await owner.goto("/members");
    await expect(owner).toHaveURL(/\/login$/);
    const csrf = (await (await request.get("/api/csrf")).json()).token;
    const headers = { "X-CSRFToken": csrf };
    const created = await request.post("/api/administration/accounts", {
      headers,
      data: { username: "ordinary-e2e" },
    });
    expect(created.status()).toBe(200);
    const account = await created.json();
    const replacement = await request.post(
      `/api/administration/accounts/${account.id}/password-recovery`,
      { headers },
    );
    expect(replacement.status()).toBe(200);
    const temporary = (await replacement.json()).temporary_password;
    expect(temporary).not.toBe(account.temporary_password);
    await owner.getByLabel("Benutzername", { exact: true }).fill("ORDINARY-e2e");
    await owner.getByLabel("Passwort", { exact: true }).fill(temporary);
    await owner.getByRole("button", { name: "Weiter", exact: true }).click();
    await expect(owner).toHaveURL(/\/security$/);
    const denied = await owner.request.get("/api/administration/groups");
    expect(denied.status()).toBe(403);
    expect((await denied.json()).code).toBe("password_change_required");
    await owner.getByLabel("Aktuelles Passwort", { exact: true }).fill(temporary);
    await owner.getByLabel(/^Neues Passwort \(/).fill("public-e2e-ordinary-password-731!");
    await owner
      .getByLabel("Neues Passwort wiederholen", { exact: true })
      .fill("public-e2e-ordinary-password-731!");
    await owner.getByRole("button", { name: "Weiter", exact: true }).click();
    const optional = process.env.AUTH_TOTP_REQUIRED === "false";
    if (optional) {
      await expect(owner.getByRole("link", { name: "Kontosicherheit" })).toBeVisible();
      await owner.goto("/security");
      await owner.getByRole("button", { name: "Authenticator einrichten", exact: true }).click();
    }
    const qr = owner.getByRole("img", { name: /QR-Code/ });
    await expect(qr).toBeVisible();
    await expect(qr).toHaveAttribute("src", /^data:image\/png;base64,/);
    const secret = (await owner.locator(".auth-secret").textContent())!.trim();
    await owner.getByLabel("Sechsstelliger Authenticator-Code").fill(codeFor(secret));
    await owner.getByRole("button", { name: "Authenticator aktivieren", exact: true }).click();
    await expect(owner.locator("li code").first()).toBeVisible();
    const recovery = (await owner.locator("li code").first().textContent())!;
    const passwordFactor = (await owner.locator("li code").nth(1).textContent())!;
    if (!optional)
      await owner.getByRole("button", { name: "Codes sicher gespeichert", exact: false }).click();
    await owner.goto("/users");
    await expect(owner.getByRole("alert")).toContainText("keine Berechtigung");
    await owner.getByRole("button", { name: "Abmelden" }).click();
    await owner.getByLabel("Benutzername", { exact: true }).fill("ordinary-e2e");
    await owner.getByLabel("Passwort", { exact: true }).fill("public-e2e-ordinary-password-731!");
    await owner.getByRole("button", { name: "Weiter", exact: true }).click();
    await owner.getByLabel("Authenticator- oder Wiederherstellungscode").fill(recovery);
    await owner.getByRole("button", { name: "Weiter", exact: true }).click();
    await expect(owner.getByRole("link", { name: "Kontosicherheit" })).toBeVisible();
    await page.goto("/users");
    await expect(page.getByText("ordinary-e2e", { exact: true })).toBeVisible();
    await page.goto("/audit");
    await expect(page.getByText("Benutzerkonto angelegt", { exact: true }).first()).toBeVisible();
    await owner.goto("/security");
    await owner
      .getByLabel("Aktuelles Passwort", { exact: true })
      .fill("public-e2e-ordinary-password-731!");
    await owner.getByLabel(/^Neues Passwort \(/).fill("public-e2e-replacement-password-842!");
    await owner.getByLabel("Neues Passwort wiederholen", { exact: true }).fill("typing-mistake");
    await owner.getByLabel("Authenticator- oder Wiederherstellungscode").fill(passwordFactor);
    await owner.getByRole("button", { name: "Passwort ändern", exact: true }).click();
    await expect(owner.getByRole("status")).toContainText("Passwörter stimmen nicht überein");
    await owner
      .getByLabel("Neues Passwort wiederholen", { exact: true })
      .fill("public-e2e-replacement-password-842!");
    await owner.getByRole("button", { name: "Passwort ändern", exact: true }).click();
    await expect(owner.getByRole("status")).toContainText("Ihr Passwort wurde geändert");
    await owner.getByRole("button", { name: "Abmelden" }).click();
    await owner.getByLabel("Benutzername", { exact: true }).fill("ordinary-e2e");
    await owner
      .getByLabel("Passwort", { exact: true })
      .fill("public-e2e-replacement-password-842!");
    await owner.getByRole("button", { name: "Weiter", exact: true }).click();
    await expect(owner.getByLabel("Authenticator- oder Wiederherstellungscode")).toBeVisible();
  } finally {
    await context.close();
  }
});
