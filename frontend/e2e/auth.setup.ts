import { readFile } from "node:fs/promises";
import { expect, test as setup } from "@playwright/test";
import { codeFor } from "./auth-helpers";

setup(
  process.env.AUTH_TOTP_REQUIRED === "false"
    ? "bootstrap setup supports explicit development TOTP opt-out"
    : "bootstrap owner sets a password and enrolls TOTP through the browser",
  async ({ page }) => {
    if (!process.env.BOOTSTRAP_LINK_FILE) throw new Error("Missing isolated bootstrap path");
    const path = process.env.BOOTSTRAP_LINK_FILE;
    await setup.step("Given the operator-delivered setup link", async () => {
      await page.goto((await readFile(path, "utf8")).trim());
      await expect(page.getByLabel(/^Neues Passwort \(/)).toBeVisible();
      await expect(page).not.toHaveURL(/token=/);
    });
    await setup.step("When the account owner chooses a password and confirms TOTP", async () => {
      await page.getByLabel(/^Neues Passwort \(/).fill("public-e2e-owner-password-731!");
      await page
        .getByLabel("Neues Passwort wiederholen", { exact: true })
        .fill("public-e2e-owner-password-731!");
      await page.getByRole("button", { name: "Weiter", exact: true }).click();
      if (process.env.AUTH_TOTP_REQUIRED === "false") {
        await page.getByRole("button", { name: "Jetzt überspringen", exact: true }).click();
      } else {
        await expect(page.locator(".auth-secret")).toHaveText(/[A-Z2-7]{32}/);
        const secret = (await page.locator(".auth-secret").textContent())!.trim();
        await expect(page.getByRole("img", { name: /QR-Code/ })).toBeVisible();
        await page.getByLabel("Sechsstelliger Authenticator-Code").fill(codeFor(secret));
        await page.getByRole("button", { name: "Authenticator aktivieren", exact: true }).click();
        await page.getByRole("button", { name: "Codes sicher gespeichert", exact: false }).click();
      }
    });
    await setup.step(
      "Then the owner enters the application and the operator file is removed",
      async () => {
        await expect(page.getByRole("heading", { name: "Übersicht", exact: true })).toBeVisible();
        await expect(readFile(path, "utf8")).rejects.toThrow();
        await page.context().storageState({ path: "test-results/auth.json" });
      },
    );
  },
);
