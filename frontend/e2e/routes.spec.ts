/**
 * Every route at the project's width (1280, 820, 390): it loads signed in where it
 * needs to (no 5xx, not bounced to a sign-in page), logs no console error, has no
 * serious or critical axe violation, and still looks the way its snapshot does.
 *
 * Violations and console errors that exist today are findings (docs/ROADMAP.md,
 * "Phase 0 findings") and are listed in e2e/known-issues.json, so the suite is green
 * but anything new fails. Fix one, then delete its line: a listed issue that no
 * longer happens is reported (not failed) so the list does not rot.
 *
 *   E2E_RECORD=1 npx playwright test   # write what each page shows to e2e/.observed
 *   node e2e/record-baseline.cjs       # fold that into e2e/known-issues.json
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { type BrowserContext, type Page, expect, test } from "@playwright/test";

import { BASE_URL, type E2EState, ROUTES, type Route, loadState } from "./support";

interface KnownIssues {
  /** route name → axe rule ids (serious or critical) seen today. */
  a11y: Record<string, string[]>;
  /** route name → substrings of console errors seen today. */
  console: Record<string, string[]>;
  /** route name → the ROADMAP finding that makes the whole route test a fixme. */
  fixme: Record<string, string>;
}

const KNOWN = JSON.parse(readFileSync(path.join(__dirname, "known-issues.json"), "utf8")) as KnownIssues;
const RECORD = process.env.E2E_RECORD === "1";
const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function signIn(context: BrowserContext, route: Route, state: E2EState): Promise<void> {
  const host = new URL(BASE_URL).hostname;
  if (route.audience === "desk") {
    await context.addCookies([{ name: "meridian_session", value: state.deskCookie, domain: host, path: "/" }]);
    // A tab that signed in itself (lib/awayGuard.ts): otherwise every desk page signs out at once.
    await context.addInitScript(() => {
      try {
        sessionStorage.setItem("meridian_tab_signed_in", "1");
      } catch {}
    });
  } else if (route.audience === "partner" && state.partnerCookie) {
    await context.addCookies([
      { name: "meridian_investor", value: state.partnerCookie, domain: host, path: "/", sameSite: "Strict", httpOnly: true },
    ]);
    // A tab that signed in itself (lib/investor/guard.ts).
    await context.addInitScript(() => {
      try {
        sessionStorage.setItem("meridian_investor_tab", "1");
        sessionStorage.setItem("meridian_investor_signed_at", String(Date.now()));
      } catch {}
    });
  }
}

/** Waits out the splash and the first round of data, without waiting for a network that never idles. */
async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("load");
  await page.locator('[data-testid="splash"]').waitFor({ state: "detached", timeout: 10_000 }).catch(() => undefined);
  await page.waitForTimeout(1500);
}

/** What changes between two runs with the same code: clocks, figures, charts. */
function dynamic(page: Page) {
  return [
    // Ordered lists are the feeds (journal, events, trades): their length changes with the clock.
    // calendar-list: the whole fixed-height feed box, so a day with no rows ("Nothing logged yet") and a day with
    // rows snapshot the same (14 Dec 2026: replay's journal was an empty message on the recording day).
    page.locator('canvas, svg, time, video, input, select, textarea, ol, [aria-live], [data-dynamic], [data-e2e="calendar-list"]'),
    page.getByText(/\d/),
  ];
}

const errorsOf = (messages: string[], known: string[]) => messages.filter((m) => !known.some((k) => m.includes(k)));

for (const route of ROUTES) {
  test(`${route.name}`, async ({ page, context }, testInfo) => {
    const finding = KNOWN.fixme[route.name];
    test.fixme(!!finding && !RECORD, `known finding ${finding} (docs/ROADMAP.md)`);
    const state = loadState();
    const url = route.path(state);
    test.skip(url == null, "the check API has no record for this page");
    await signIn(context, route, state);

    const consoleErrors: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error") consoleErrors.push(m.text());
    });
    page.on("pageerror", (e) => consoleErrors.push(`pageerror: ${e.message}`));

    const response = await page.goto(url!, { waitUntil: "domcontentloaded" });
    await settle(page);

    // ── loads, signed in ──────────────────────────────────────────────────
    expect(response, "the page answered").not.toBeNull();
    expect(response!.status(), "no server error").toBeLessThan(500);
    expect(response!.status(), "no client error").toBeLessThan(400);
    const landed = new URL(page.url()).pathname;
    const signInPage = /^\/(login|investor\/login)(\/|$)/;
    if (!signInPage.test(new URL(url!, BASE_URL).pathname)) expect(landed, "not sent to a sign-in page").not.toMatch(signInPage);
    expect((await page.locator("body").innerText()).trim().length, "the page drew something").toBeGreaterThan(20);

    // ── accessibility ─────────────────────────────────────────────────────
    const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).exclude('[data-testid="splash"]').analyze();
    const serious = axe.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    const ruleIds = [...new Set(serious.map((v) => v.id))].sort();

    if (RECORD) {
      const out = path.join(__dirname, ".observed");
      mkdirSync(out, { recursive: true });
      writeFileSync(
        path.join(out, `${route.name}--${testInfo.project.name}.json`),
        JSON.stringify({ route: route.name, project: testInfo.project.name, a11y: ruleIds, console: consoleErrors,
          detail: serious.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, target: v.nodes[0]?.target, html: v.nodes[0]?.html.slice(0, 240) })) }, null, 2),
      );
    }

    const knownRules = KNOWN.a11y[route.name] ?? [];
    const newRules = serious.filter((v) => !knownRules.includes(v.id));
    expect.soft(
      newRules.map((v) => `${v.impact} ${v.id}: ${v.help} (${v.nodes.length}× e.g. ${JSON.stringify(v.nodes[0]?.target)})`),
      "no new serious/critical axe violation (known ones: e2e/known-issues.json)",
    ).toEqual([]);
    const fixedRules = knownRules.filter((id) => !ruleIds.includes(id));
    if (fixedRules.length) testInfo.annotations.push({ type: "fixed?", description: `axe no longer reports ${fixedRules.join(", ")} here` });

    // ── console ───────────────────────────────────────────────────────────
    expect.soft(errorsOf(consoleErrors, KNOWN.console[route.name] ?? []), "no new console error").toEqual([]);

    // ── visual ────────────────────────────────────────────────────────────
    if (!RECORD) {
      // Calendar-driven panels are taken out with the `hidden` attribute, not only display:none: a
      // display:none panel still counts for the space-y sibling margins, so on a day it renders the
      // page below it moves down (10 Dec 2026: the expiry notice moved the whole phone deck 20px).
      // Panels that appear later (polls) are hidden as they arrive.
      await page.evaluate(() => {
        const hide = () => document.querySelectorAll('[data-e2e="calendar"]').forEach((e) => e.setAttribute("hidden", ""));
        hide();
        new MutationObserver(hide).observe(document.body, { childList: true, subtree: true });
      });
      await expect.soft(page).toHaveScreenshot(`${route.name}.png`, {
        mask: dynamic(page),
        stylePath: path.join(__dirname, "screenshot.css"),
        timeout: 15_000,
      });
    }
  });
}
