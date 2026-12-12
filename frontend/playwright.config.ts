import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3000",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
  },
  webServer: {
    command: "node e2e/mock-services.mjs & sleep 1 && npm run dev -- --hostname 127.0.0.1",
    url: "http://127.0.0.1:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: {
      MARS_API_URL: "http://127.0.0.1:4011",
      MARS_API_TOKEN: "playwright-test-token",
      MARS_SESSION_SECRET: "playwright-session-secret-with-more-than-32-characters",
      NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:4011",
      NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_playwright_test_key",
    },
  },
});
