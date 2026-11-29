import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite-plus";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      reporter: ["text", ["lcov", { projectRoot: ".." }]],
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/test-setup.ts", "src/api/generated/**"],
    },
  },
  fmt: { ignorePatterns: ["src/api/generated/**", "pnpm-lock.yaml", "node_modules/**", "dist/**"] },
  lint: { ignorePatterns: ["src/api/generated/**", "dist/**", "node_modules/**"] },
});
