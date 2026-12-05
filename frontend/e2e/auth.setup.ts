import { readFile, unlink } from "node:fs/promises";
import { expect, test as setup } from "@playwright/test";
import { codeFor } from "./auth-helpers";

setup("bootstrap owner logs in with a privately delivered temporary password", async ({ page }) => {
  const path = process.env.BOOTSTRAP_PASSWORD_FILE;
  if (!path) throw new Error("Missing isolated bootstrap path");
  const temporary = (await readFile(path, "utf8")).trim();
  await unlink(path);
  await page.goto("/");
  await page.getByLabel("Benutzername", { exact: true }).fill("admin");
  await page.getByLabel("Passwort", { exact: true }).fill(temporary);
  await page.getByRole("button", { name: "Weiter", exact: true }).click();
  await page.getByLabel("Aktuelles Passwort", { exact: true }).fill(temporary);
  await page.getByLabel(/^Neues Passwort \(/).fill("public-e2e-owner-password-731!");
  await page
    .getByLabel("Neues Passwort wiederholen", { exact: true })
    .fill("public-e2e-owner-password-731!");
  await page.getByRole("button", { name: "Weiter", exact: true }).click();
  if (process.env.AUTH_TOTP_REQUIRED !== "false") {
    await expect(page.getByRole("img", { name: /QR-Code/ })).toBeVisible();
    const secret = (await page.locator(".auth-secret").textContent())!.trim();
    await page.getByLabel("Sechsstelliger Authenticator-Code").fill(codeFor(secret));
    await page.getByRole("button", { name: "Authenticator aktivieren", exact: true }).click();
    const recovery = (await page.locator("li code").first().textContent())!;
    await page.getByRole("button", { name: "Codes sicher gespeichert", exact: false }).click();
    // Enrollment is not a fabricated MFA login record. Obtain recent assurance
    // for later administrative API mutations through allauth reauthentication.
    const csrf = (await (await page.request.get("/api/csrf")).json()).token;
    const response = await page.request.post("/_allauth/browser/v1/auth/2fa/reauthenticate", {
      headers: { "X-CSRFToken": csrf },
      data: { code: recovery },
    });
    expect(response.status()).toBe(200);
  }
  await expect(page.getByRole("heading", { name: "Übersicht", exact: true })).toBeVisible();
  await expect(readFile(path, "utf8")).rejects.toThrow();
  await page.context().storageState({ path: "test-results/auth.json" });
});
