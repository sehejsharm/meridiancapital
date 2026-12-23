/**
 * End-to-end suite: every route at three widths (load, console, axe, visual), and the
 * security headers. Runs against a local production build and the throwaway check API
 * (backend/scripts/site_check_server.py), never a real deployment. See e2e/README.md.
 *
 *   npm run build && npm run e2e          # starts both servers itself when they are not up
 *   npm run e2e:update                    # re-record the visual snapshots (Linux only)
 */
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

import { API_URL, BASE_URL, DATA_DIR, RELAY_SECRET } from "./e2e/support";

const python = process.env.E2E_PYTHON || "python3";
const backend = path.resolve(__dirname, "..", "backend");
const desktop = devices["Desktop Chrome"];

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/.output",
  globalSetup: "./e2e/global-setup.ts",
  // One file per route keeps the snapshots reviewable; the platform suffix keeps a
  // macOS or Windows run from comparing against the Linux pictures CI uses.
  snapshotPathTemplate: "{testDir}/__screenshots__/{projectName}/{arg}-{platform}{ext}",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 3 : 4,
  timeout: 60_000,
  reporter: process.env.CI ? [["list"], ["github"]] : [["list"]],
  expect: {
    toHaveScreenshot: {
      animations: "disabled",
      caret: "hide",
      scale: "css",
      // Layout, not pixels: the check API's figures are dated from the day it runs,
      // and a font hint or an anti-aliased edge must not fail the build.
      maxDiffPixelRatio: 0.03,
      threshold: 0.3,
    },
  },
  use: {
    baseURL: BASE_URL,
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
    // CLAUDE.md: a local build needs it (the CSP names the production socket origin).
    // The security-header tests read the headers themselves and do not rely on the browser.
    bypassCSP: true,
    trace: "off",
    video: "off",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "w1280", testMatch: /routes\.spec\.ts/, use: { ...desktop, viewport: { width: 1280, height: 800 } } },
    { name: "w820", testMatch: /routes\.spec\.ts/, use: { ...desktop, viewport: { width: 820, height: 1180 } } },
    // A phone width in a desktop Chrome: same engine and fonts as the other two, so the
    // only thing that changes is the layout.
    { name: "w390", testMatch: /routes\.spec\.ts/, use: { ...desktop, viewport: { width: 390, height: 844 } } },
    { name: "headers", testMatch: /headers\.spec\.ts/, use: { ...desktop } },
    // Header layout at 390–1440 px, the rail's More menu, the splash once per tab, the session
    // warning (sets its own viewport per test), the door and the relay.
    { name: "layout", testMatch: /(layout|session|lost-answer|relay)\.spec\.ts/, use: { ...desktop } },
  ],
  // Started only when not already up (CI and a local run alike), with the shared
  // test-only relay secret. The dashboard must already be built (`npm run build`).
  webServer: [
    {
      command: `rm -rf "${DATA_DIR}" && "${python}" scripts/site_check_server.py "${DATA_DIR}"`,
      cwd: backend,
      url: `${API_URL}/health`,
      reuseExistingServer: true,
      timeout: 120_000,
      env: { MERIDIAN_RELAY_SECRET: RELAY_SECRET },
      stdout: "ignore",
      stderr: "pipe",
    },
    {
      command: `node_modules/.bin/next start -p ${new URL(BASE_URL).port || "3100"}`,
      cwd: __dirname,
      url: `${BASE_URL}/login`,
      reuseExistingServer: true,
      timeout: 120_000,
      env: { MERIDIAN_RELAY_SECRET: RELAY_SECRET, MERIDIAN_API_URL: API_URL },
      stdout: "ignore",
      stderr: "pipe",
    },
  ],
});
