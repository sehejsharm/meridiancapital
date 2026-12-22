/**
 * A change that gets no answer (the connection broke, or the server restarted under it) may have been done. The page
 * says so (lib/lostAnswer.ts) instead of a bare network error, which reads as "it was not": money entered a second
 * time counts twice. The answers are lost here in the browser, so the check API never sees these changes.
 */
import { type BrowserContext, type Page, expect, test } from "@playwright/test";

import { BASE_URL, loadState } from "./support";

async function desk(context: BrowserContext): Promise<void> {
  await context.addCookies([{ name: "meridian_session", value: loadState().deskCookie, domain: new URL(BASE_URL).hostname, path: "/" }]);
  await context.addInitScript(() => {
    try {
      sessionStorage.setItem("meridian_tab_signed_in", "1");
      sessionStorage.setItem("meridian_splash_seen", "1");
    } catch {}
  });
}

/** Every POST to `path` is sent and loses its answer: first in the browser, then at the server's own front door. */
async function loseAnswers(page: Page, path: string): Promise<{ sent: () => number }> {
  let sent = 0;
  await page.route(`**/api/proxy${path}`, (route) => {
    if (route.request().method() !== "POST") return route.continue();
    sent += 1;
    return sent === 1 ? route.abort("connectionreset") : route.fulfill({ status: 502, body: "" });
  });
  return { sent: () => sent };
}

test("a money entry whose answer is lost: look before entering it again, and what was typed stays", async ({ page, context }) => {
  const { investorId } = loadState();
  test.skip(!investorId, "no investor on the check API");
  await desk(context);
  const lost = await loseAnswers(page, "/fund/transactions");
  await page.goto(`/management/investors/${encodeURIComponent(investorId!)}`, { waitUntil: "load" });
  await page.getByRole("button", { name: "Record transaction" }).click();
  const amount = page.getByLabel("Amount (₹)");
  await amount.fill("50000");
  const record = page.getByRole("button", { name: "Record contribution" });
  for (const attempt of [1, 2]) {
    await record.click();
    await expect.poll(lost.sent).toBe(attempt);
    await expect(page.getByText(/may or may not have been done\. Reload the page and look before you do it again/)).toBeVisible();
    await expect(record).toBeEnabled();
    await expect(amount).toHaveValue("50000");
  }
});

test("an emergency stop whose answer is lost: safe to press again", async ({ page, context }) => {
  await desk(context);
  const lost = await loseAnswers(page, "/control/nuke");
  await page.goto("/controls", { waitUntil: "load" });
  await page.getByRole("button", { name: "Stop everything" }).click();
  await page.getByLabel("Confirmation phrase").fill("NUKE ALL");
  const confirm = page.getByRole("button", { name: "Confirm", exact: true });
  for (const attempt of [1, 2]) {
    await confirm.click();
    await expect.poll(lost.sent).toBe(attempt);
    await expect(page.getByText(/may or may not have been done\. It is safe to press it again\. If a trade is open, watch it/)).toBeVisible();
    await expect(confirm).toBeEnabled();
  }
});
