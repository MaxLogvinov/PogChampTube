import { defineConfig, devices } from "@playwright/test";

/**
 * E2E against a deployed stand (docs/plan.md, stage 7). The stand must be reachable at the
 * same origin it was deployed with (PUBLIC_ORIGIN): the API checks Origin on every change.
 */
export default defineConfig({
  testDir: "./tests",
  timeout: 180_000, // includes real transcoding by the worker
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "https://127.0.0.1",
    ignoreHTTPSErrors: true, // self-signed certificate (ADR-0005)
    trace: "retain-on-failure",
    locale: "ru-RU",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
