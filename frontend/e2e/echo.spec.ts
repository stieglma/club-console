import { expect, test } from "@playwright/test";

// Playwright creates a fresh browser context/cookie jar for each test. Echo is
// stateless: there is no domain persistence or fabricated account fixture here.
test("A visitor sends a message through the real CSRF-protected API", async ({ page, context }) => {
  await test.step("Given a visitor opens the assembled application", async () => {
    await page.goto("/tools/api-example");
    await expect(page.getByRole("heading", { name: "API-Beispiel", exact: true })).toBeVisible();
    expect(await context.cookies()).toEqual([]);
  });
  await test.step("When the visitor sends a message", async () => {
    await page.getByLabel("Message", { exact: true }).fill("Browser journey");
    await page.getByRole("button", { name: "Send message" }).click();
  });
  await test.step("Then the server echoes it using a real CSRF cookie", async () => {
    await expect(page.getByRole("status")).toHaveText("Echo: Browser journey (healthy: yes)");
    expect((await context.cookies()).some((cookie) => cookie.name === "csrftoken")).toBe(true);
  });
});

test("A visitor sends 100 supplementary-plane characters through the real API", async ({
  page,
}) => {
  const message = "😀".repeat(100);
  await page.goto("/tools/api-example");
  await page.getByLabel("Message", { exact: true }).fill(message);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status")).toHaveText(`Echo: ${message} (healthy: yes)`);
});

for (const message of ["", "x".repeat(101)]) {
  test(`A visitor recovers from ${message ? "an overlong" : "an empty"} message`, async ({
    page,
  }) => {
    await test.step("Given the message is outside the supported 1–100 code-point range", async () => {
      await page.goto("/tools/api-example");
      await page.getByLabel("Message", { exact: true }).fill(message);
    });
    await test.step("When the visitor submits the invalid message", async () => {
      await page.getByRole("button", { name: "Send message" }).click();
    });
    await test.step("Then an accessible validation message allows correction and a successful retry", async () => {
      await expect(page.getByRole("alert")).toContainText(
        "Enter a message between 1 and 100 Unicode code points",
      );
      await page.getByLabel("Message", { exact: true }).fill("Corrected message");
      await expect(page.getByRole("alert")).toHaveCount(0);
      await page.getByRole("button", { name: "Send message" }).click();
      await expect(page.getByRole("status")).toHaveText("Echo: Corrected message (healthy: yes)");
    });
  });
}
