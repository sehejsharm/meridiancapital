/**
 * Headers at 390, 820, 1084 and 1440 px (and 1024/1280): nothing in the header runs off the screen,
 * the page never scrolls sideways, and the desk's status badges stay whole even in the widest case
 * (an algorithm on real money, another on paper, a choice of algorithms). Desk, management, the
 * algorithm picker and the partners' portal. Also: the rail's More menu opens and closes, and a
 * reload in the same tab does not play the splash again (lib/splash.ts).
 */
import { type BrowserContext, type Page, expect, test } from "@playwright/test";

import { BASE_URL, loadState } from "./support";

const WIDTHS = [390, 640, 768, 820, 1024, 1084, 1280, 1440];
const PAGES = [
  { name: "desk", path: "/desk", audience: "desk" },
  { name: "controls", path: "/controls", audience: "desk" },
  { name: "management", path: "/management", audience: "desk" },
  { name: "operator", path: "/operator", audience: "desk" },
  { name: "portal", path: "/investor/portal", audience: "partner" },
] as const;

async function signIn(context: BrowserContext, audience: "desk" | "partner"): Promise<void> {
  const state = loadState();
  const host = new URL(BASE_URL).hostname;
  if (audience === "desk") {
    await context.addCookies([{ name: "meridian_session", value: state.deskCookie, domain: host, path: "/" }]);
    await context.addInitScript(() => {
      try {
        sessionStorage.setItem("meridian_tab_signed_in", "1");
      } catch {}
    });
  } else {
    test.skip(!state.partnerCookie, "no partner session from the check API");
    await context.addCookies([
      { name: "meridian_investor", value: state.partnerCookie!, domain: host, path: "/", sameSite: "Strict", httpOnly: true },
    ]);
    await context.addInitScript(() => {
      try {
        sessionStorage.setItem("meridian_investor_tab", "1");
        sessionStorage.setItem("meridian_investor_signed_at", String(Date.now()));
      } catch {}
    });
  }
}

/** The widest the desk's badges get: one algorithm on real money, one on paper, three to choose from. */
async function worstCaseFleet(page: Page): Promise<void> {
  await page.route("**/api/proxy/snapshot**", async (route) => {
    const res = await route.fetch();
    const body = await res.json().catch(() => null);
    if (body?.status) body.status.fleet = { ...(body.status.fleet ?? {}), total: 3, running: 2, live_running: 1 };
    await route.fulfill({ response: res, json: body });
  });
  // The live socket would replace the figures above with the check API's own.
  await page.routeWebSocket(/.*/, () => undefined);
}

/** What in the header is drawn outside the viewport (screen-reader-only and hidden things excepted). */
async function offScreen(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out: string[] = [];
    if (document.documentElement.scrollWidth > vw + 1) out.push(`page scrolls sideways: ${document.documentElement.scrollWidth} > ${vw}`);
    const header = document.querySelector("header");
    if (!header) return ["no header"];
    for (const el of header.querySelectorAll<HTMLElement>("a, button, span, [role=radiogroup]")) {
      if (el.closest(".sr-only, [hidden]")) continue;
      const cs = getComputedStyle(el);
      if (cs.visibility === "hidden" || cs.display === "none") continue;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      if (r.right > vw + 0.5 || r.left < -0.5) out.push(`${el.tagName} "${(el.textContent ?? "").trim().slice(0, 30)}" ${Math.round(r.left)}–${Math.round(r.right)}`);
    }
    return out;
  });
}

for (const width of WIDTHS) {
  for (const p of PAGES) {
    test(`${p.name} header at ${width}px stays on screen`, async ({ page, context }) => {
      await page.setViewportSize({ width, height: 900 });
      await signIn(context, p.audience);
      if (p.audience === "desk") await worstCaseFleet(page);
      await page.goto(p.path, { waitUntil: "load" });
      await page.locator('[data-testid="splash"]').waitFor({ state: "detached", timeout: 10_000 }).catch(() => undefined);
      await page.waitForTimeout(1500);
      expect(await offScreen(page)).toEqual([]);
      if (p.audience === "desk" && p.name !== "operator" && p.name !== "management") {
        // The badge is whole: "real money" is drawn, not cut.
        const badge = page.locator("header").getByText(/real money/).first();
        await expect(badge).toBeVisible();
        // The alert bell (from 640 px up) is in the header too, and on screen (checked above).
        if (width >= 640) await expect(page.locator('header a[href="/alerts"]')).toBeVisible();
      }
    });
  }
}

test("the rail's More menu lists what did not fit, keeps Controls in view, and closes on Escape", async ({ page, context }) => {
  await page.setViewportSize({ width: 1084, height: 900 });
  await signIn(context, "desk");
  await worstCaseFleet(page);
  await page.goto("/desk", { waitUntil: "load" });
  await page.locator('[data-testid="splash"]').waitFor({ state: "detached", timeout: 10_000 }).catch(() => undefined);
  const rail = page.getByRole("navigation", { name: "Sections" }).first();
  await expect(rail.getByRole("link", { name: "Controls" })).toBeVisible();
  const more = rail.getByRole("button", { name: "More" });
  await expect(more).toBeVisible();
  await more.click();
  const menu = page.locator("#rail-more");
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("link", { name: "Switch algorithm" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(more).toBeFocused();
});

test("the splash plays once per tab: not again on a reload or a route change", async ({ page, context }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await signIn(context, "desk");
  await page.goto("/desk", { waitUntil: "domcontentloaded" });
  await expect(page.locator('[data-testid="splash"]')).toHaveCount(1);
  await page.locator('[data-testid="splash"]').waitFor({ state: "detached", timeout: 10_000 });
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator('[data-testid="splash"]')).toBeHidden();
  await page.getByRole("navigation", { name: "Sections" }).first().getByRole("link", { name: "Metrics" }).click();
  await page.waitForURL("**/metrics");
  await expect(page.locator('[data-testid="splash"]')).toHaveCount(0);
});
