import { expect, test } from "@playwright/test";

// Contexts restore a synthetic authenticated session. Echo remains stateless.
test("A signed-in user sends a message through the real CSRF-protected API", async ({
  page,
  context,
}) => {
  await test.step("Given the localized technical API example", async () => {
    await page.goto("/tools/api-example");
    await expect(page.getByRole("heading", { name: "API-Beispiel", exact: true })).toBeVisible();
    const session = (await context.cookies()).find((cookie) => cookie.name === "sessionid");
    expect(session?.httpOnly).toBe(true);
  });
  await test.step("When the user sends a message", async () => {
    await page.getByLabel("Nachricht", { exact: true }).fill("Browser journey");
    await page.getByRole("button", { name: "Nachricht senden" }).click();
  });
  await test.step("Then the server echoes it using a real CSRF cookie", async () => {
    await expect(page.getByRole("status")).toHaveText("Echo: Browser journey (betriebsbereit: ja)");
    expect((await context.cookies()).some((cookie) => cookie.name === "csrftoken")).toBe(true);
  });
});
test("A user sends 100 supplementary-plane characters through the real API", async ({ page }) => {
  const message = "😀".repeat(100);
  await test.step("Given a message at the Unicode code-point limit", async () => {
    await page.goto("/tools/api-example");
    await page.getByLabel("Nachricht", { exact: true }).fill(message);
  });
  await test.step("When the user submits it", async () => {
    await page.getByRole("button", { name: "Nachricht senden" }).click();
  });
  await test.step("Then the complete supplementary-plane message is echoed", async () => {
    await expect(page.getByRole("status")).toHaveText(`Echo: ${message} (betriebsbereit: ja)`);
  });
});
for (const message of ["", "x".repeat(101)]) {
  test(`A user recovers from ${message ? "an overlong" : "an empty"} message`, async ({ page }) => {
    await test.step("Given a message outside the 1–100 code-point range", async () => {
      await page.goto("/tools/api-example");
      await page.getByLabel("Nachricht", { exact: true }).fill(message);
    });
    await test.step("When the user submits the invalid message", async () => {
      await page.getByRole("button", { name: "Nachricht senden" }).click();
    });
    await test.step("Then localized validation permits a successful correction", async () => {
      await expect(page.getByRole("alert")).toContainText("1 bis 100 Unicode-Codepunkten");
      await page.getByLabel("Nachricht", { exact: true }).fill("Corrected message");
      await expect(page.getByRole("alert")).toHaveCount(0);
      await page.getByRole("button", { name: "Nachricht senden" }).click();
      await expect(page.getByRole("status")).toHaveText(
        "Echo: Corrected message (betriebsbereit: ja)",
      );
    });
  });
}
