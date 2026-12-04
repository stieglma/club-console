import { defineConfig, devices } from "@playwright/test";

if (!process.env.E2E_BASE_URL)
  throw new Error("Use pnpm e2e to provision the isolated application");

export default defineConfig({
  testDir: "./e2e",
  outputDir: "test-results/browser",
  timeout: 30_000,
  globalTimeout: 180_000,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "chromium",
      dependencies: ["setup"],
      use: { ...devices["Desktop Chrome"], storageState: "test-results/auth.json" },
    },
  ],
});
