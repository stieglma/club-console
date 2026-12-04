import { expect, test } from "@playwright/test";
import { codeFor } from "./auth-helpers";

test("anonymous routing, ordinary setup, login assurance, and administration are enforced", async ({
  browser,
  page,
  request,
  baseURL,
}) => {
  const context = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  const owner = await context.newPage();
  let setupLink = "";
  let recovery = "";
  let passwordFactor = "";
  try {
    await test.step("Given an anonymous account owner and an administrator-provisioned setup link", async () => {
      await owner.goto("/members");
      await expect(owner.getByRole("heading", { name: "Anmelden" })).toBeVisible();
      const csrf = (await (await request.get("/api/csrf")).json()).token;
      const headers = { "X-CSRFToken": csrf };
      const created = await request.post("/api/administration/accounts", {
        headers,
        data: { email: "ordinary-e2e@example.org" },
      });
      expect(created.status()).toBe(200);
      const account = await created.json();
      const issued = await request.post(
        `/api/administration/accounts/${account.id}/password-recovery`,
        { headers },
      );
      expect(issued.status()).toBe(200);
      setupLink = (await issued.json()).link;
    });
    await test.step("When the owner sets a password and completes chosen factor setup", async () => {
      await owner.goto(setupLink);
      await owner.getByLabel(/^Neues Passwort \(/).fill("public-e2e-ordinary-password-731!");
      await owner
        .getByLabel("Neues Passwort wiederholen", { exact: true })
        .fill("public-e2e-ordinary-password-731!");
      await owner.getByRole("button", { name: "Weiter", exact: true }).click();
      if (process.env.AUTH_TOTP_REQUIRED === "false") {
        await owner.getByRole("button", { name: "Jetzt überspringen", exact: true }).click();
        await expect(owner.getByRole("heading", { name: "Übersicht", exact: true })).toBeVisible();
        await owner.goto("/security");
        await owner.getByRole("button", { name: "Authenticator einrichten", exact: true }).click();
      }
      const qr = owner.getByRole("img", { name: /QR-Code/ });
      await expect(qr).toBeVisible();
      await expect(qr).toHaveAttribute("src", /^data:image\/svg\+xml;base64,/);
      await expect(owner.locator(".auth-secret")).toHaveText(/[A-Z2-7]{32}/);
      const secret = (await owner.locator(".auth-secret").textContent())!.trim();
      await owner.getByLabel("Sechsstelliger Authenticator-Code").fill(codeFor(secret));
      await owner.getByRole("button", { name: "Authenticator aktivieren", exact: true }).click();
      await expect(owner.getByRole("heading", { name: "Wiederherstellungscodes" })).toBeVisible();
      recovery = (await owner.locator("li code").first().textContent())!;
      passwordFactor = (await owner.locator("li code").nth(1).textContent())!;
      await owner.getByRole("button", { name: "Codes sicher gespeichert", exact: false }).click();
      await expect(owner.getByRole("link", { name: "Kontosicherheit" })).toBeVisible();
      await owner.goto("/");
      await expect(owner.getByRole("heading", { name: "Übersicht", exact: true })).toBeVisible();
    });
    await test.step("Then missing permissions and required second-factor login are enforced", async () => {
      await expect(owner.getByRole("link", { name: "Mitglieder — geplant" })).toHaveCount(0);
      await owner.goto("/users");
      await expect(owner.getByRole("alert")).toContainText("keine Berechtigung");
      await owner.getByRole("button", { name: "Abmelden" }).click();
      await owner.getByLabel("E-Mail-Adresse", { exact: true }).fill("ordinary-e2e@example.org");
      await owner.getByLabel("Passwort", { exact: true }).fill("public-e2e-ordinary-password-731!");
      await owner.getByRole("button", { name: "Weiter", exact: true }).click();
      await owner.getByLabel("Authenticator- oder Wiederherstellungscode").fill(recovery);
      await owner.getByRole("button", { name: "Weiter", exact: true }).click();
      await expect(owner.getByRole("link", { name: "Kontosicherheit" })).toBeVisible();
      await page.goto("/users");
      await expect(page.getByText("ordinary-e2e@example.org", { exact: true })).toBeVisible();
      await page.goto("/access");
      await expect(page.getByRole("heading", { name: "Vorstand", exact: true })).toBeVisible();
      await page.goto("/audit");
      await expect(page.getByText("Benutzerkonto angelegt", { exact: true }).first()).toBeVisible();
    });
    await test.step("And password changes validate confirmation and preserve the current session", async () => {
      await owner.goto("/security");
      await expect(owner.getByRole("heading", { name: "Sicherheitsbestätigung" })).toHaveCount(0);
      const pageBox = await owner.locator(".personal-security").boundingBox();
      const header = await owner.locator(".shell-page-header").boundingBox();
      expect(pageBox!.x).toBe(header!.x);
      const current = owner.getByLabel("Aktuelles Passwort", { exact: true });
      expect((await current.boundingBox())!.width).toBeLessThan(450);
      await current.fill("public-e2e-ordinary-password-731!");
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
      await expect(owner.getByRole("link", { name: "Kontosicherheit" })).toBeVisible();
      await owner.getByRole("button", { name: "Abmelden" }).click();
      await owner.getByLabel("E-Mail-Adresse", { exact: true }).fill("ordinary-e2e@example.org");
      await owner
        .getByLabel("Passwort", { exact: true })
        .fill("public-e2e-replacement-password-842!");
      await owner.getByRole("button", { name: "Weiter", exact: true }).click();
      await expect(owner.getByLabel("Authenticator- oder Wiederherstellungscode")).toBeVisible();
    });
  } finally {
    await context.close();
  }
});
