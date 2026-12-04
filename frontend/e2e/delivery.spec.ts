import { expect, test } from "@playwright/test";

test("A nested frontend route survives a browser refresh", async ({ page }) => {
  await test.step("Given a visitor opens a nested frontend route", async () => {
    await page.goto("/settings/club");
    await expect(page.getByRole("heading", { name: "Vereinsdaten", exact: true })).toBeVisible();
  });
  await test.step("When the browser refreshes the route", async () => {
    await page.reload();
  });
  await test.step("Then Django still serves the assembled React application", async () => {
    await expect(page.getByRole("heading", { name: "Vereinsdaten", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Noch nicht implementiert" })).toBeVisible();
  });
});

test("Production assets and original third-party notices are delivered with appropriate caching", async ({
  page,
  request,
}) => {
  let noticePath: string;
  let assetPath: string;
  await test.step("Given the assembled application links its assets and notices", async () => {
    await page.goto("/");
    noticePath = (await page
      .getByRole("link", { name: "Third-party notices" })
      .getAttribute("href"))!;
    assetPath = (await page.locator("script[src]").getAttribute("src"))!;
  });
  await test.step("When a visitor follows the notices link", async () => {
    await page.getByRole("link", { name: "Third-party notices" }).click();
  });
  await test.step("Then notices exist, fingerprinted assets are immutable and the index revalidates", async () => {
    await expect(page.locator("body")).toContainText("Club Console — third-party notices");
    expect((await request.get(noticePath)).status()).toBe(200);
    const asset = await request.get(assetPath);
    expect(asset.status()).toBe(200);
    expect(asset.headers()["cache-control"]).toContain("immutable");
    const index = await request.head("/", { headers: { Accept: "text/html" } });
    expect(index.headers()["cache-control"]).toBe("no-cache");
  });
});

test("Reserved routes and missing static files never fall back to the SPA", async ({ request }) => {
  const paths = [
    "/api/missing",
    "/api",
    "/assets/missing.js",
    "/third-party/missing.txt",
    "/_allauth/browser/v1/auth/session",
  ];
  const responses: number[] = [];
  await test.step("Given reserved API/auth routes and nonexistent static files", async () => {
    expect((await request.get("/", { headers: { Accept: "text/html" } })).status()).toBe(200);
  });
  await test.step("When a client requests those paths", async () => {
    for (const path of paths) responses.push((await request.get(path)).status());
  });
  await test.step("Then every response is a real 404 rather than the frontend index", async () => {
    expect(responses).toEqual(paths.map(() => 404));
  });
});
