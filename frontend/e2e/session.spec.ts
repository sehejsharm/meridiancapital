/**
 * The session warning (components/SessionTimeout.tsx, lib/sessionPolicy.ts) in a real browser:
 *
 *  - the desk warns two minutes before the 30-minute cap, without taking focus from a field being
 *    typed in, and "Sign in again" goes to the sign-in page with ?next= this page;
 *  - mission control and the partner portal warn before the 5-minute idle limit, and "Stay signed in"
 *    renews the session and hides the warning.
 *
 * Time is moved with Playwright's clock, never by waiting.
 */
import { type BrowserContext, expect, test } from "@playwright/test";

import { BASE_URL, loadState } from "./support";

async function desk(context: BrowserContext, signedAgoMs: number | null): Promise<void> {
  const host = new URL(BASE_URL).hostname;
  await context.addCookies([{ name: "meridian_session", value: loadState().deskCookie, domain: host, path: "/" }]);
  await context.addInitScript((ago) => {
    try {
      sessionStorage.setItem("meridian_tab_signed_in", "1");
      sessionStorage.setItem("meridian_splash_seen", "1");
      if (ago !== null) sessionStorage.setItem("meridian_signed_at", String(Date.now() - ago));
    } catch {}
  }, signedAgoMs);
}

test("desk: the cap warning leaves typing alone, and 'Sign in again' returns to this page", async ({ page, context }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  // Signed in 28 minutes 30 seconds ago: the warning is due at once.
  await desk(context, 28 * 60_000 + 30_000);
  // Signing out must not end the suite's shared session on the check API: answer the DELETE here.
  await page.route("**/api/session", (route) =>
    route.request().method() === "DELETE" ? route.fulfill({ status: 200, json: { ok: true } }) : route.continue(),
  );
  await page.goto("/journal?from=2026-11-02&to=2026-11-03", { waitUntil: "load" });
  const field = page.locator("main input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=date])").first();
  const typing = (await field.count()) > 0;
  if (typing) {
    await field.click();
    await field.pressSequentially("kept");
  }
  const warning = page.getByTestId("session-warning");
  await expect(warning).toBeVisible({ timeout: 5000 });
  await expect(warning).toContainText("30-minute session");
  await expect(warning.getByRole("button", { name: "Stay signed in" })).toHaveCount(0);
  if (typing) {
    await expect(field).toBeFocused();
    await expect(field).toHaveValue(/kept/);
  }
  await warning.getByRole("button", { name: "Sign in again" }).click();
  await page.waitForURL(/\/login\?next=/);
  const next = new URL(page.url()).searchParams.get("next");
  expect(next).toBe("/journal?from=2026-11-02&to=2026-11-03");
});

test("mission control: the idle warning, and 'Stay signed in' renews within the cap", async ({ page, context }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.clock.install();
  await desk(context, 60_000);
  await page.goto("/management", { waitUntil: "load" });
  // The warning starts its idle clock when it mounts: let the page hydrate before moving time.
  await expect(page.getByRole("navigation", { name: "Management" }).first()).toBeVisible();
  await page.waitForTimeout(1500);
  await page.clock.fastForward(3 * 60_000 + 5_000);
  const warning = page.getByTestId("session-warning");
  await expect(warning).toBeVisible({ timeout: 5000 });
  await expect(warning).toContainText("inactivity");
  const renewed = page.waitForResponse((r) => r.url().endsWith("/api/session") && r.request().method() === "PUT");
  await warning.getByRole("button", { name: "Stay signed in" }).click();
  expect((await renewed).ok()).toBe(true);
  await expect(warning).toBeHidden();
  await expect(page).toHaveURL(/\/management$/);
});

test("partner portal: the idle warning offers Stay signed in", async ({ page, context }) => {
  const state = loadState();
  test.skip(!state.partnerCookie, "no partner session from the check API");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.install();
  const host = new URL(BASE_URL).hostname;
  await context.addCookies([
    { name: "meridian_investor", value: state.partnerCookie!, domain: host, path: "/", sameSite: "Strict", httpOnly: true },
  ]);
  await context.addInitScript(() => {
    try {
      sessionStorage.setItem("meridian_investor_tab", "1");
      sessionStorage.setItem("meridian_investor_signed_at", String(Date.now()));
    } catch {}
  });
  await page.goto("/investor/portal", { waitUntil: "load" });
  await expect(page.getByRole("radiogroup", { name: "Money units" })).toBeVisible();
  await page.waitForTimeout(1500);
  await page.clock.fastForward(3 * 60_000 + 5_000);
  const warning = page.getByTestId("session-warning");
  await expect(warning).toBeVisible({ timeout: 5000 });
  await expect(warning.getByRole("button", { name: "Stay signed in" })).toBeVisible();
});
