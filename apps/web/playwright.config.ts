import { defineConfig, devices } from "@playwright/test";

// E2E runs against the Compose stack (make up). Mobile viewport first: low-cost Android + Chrome (NFR7).
export default defineConfig({
  testDir: "./e2e",
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000" },
  projects: [{ name: "mobile-chrome", use: { ...devices["Pixel 5"] } }],
});
