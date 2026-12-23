/**
 * The dashboard's own door (proxy.ts) and its relay (app/api/proxy): what needs a session and what opens without one,
 * and that what a page sends with a change reaches the control plane whole.
 */
import { expect, test } from "@playwright/test";

import { sealSession } from "../lib/session-cookie";
import { API_URL, BASE_URL, DEMO_DESK_OPERATOR, DEMO_DESK_PASSWORD, DEMO_DEVICE, relayToken } from "./support";

test("a page needs a session, whatever its address ends in", async ({ request }) => {
  for (const p of ["/desk", "/algos/some.txt", "/management/investors/7.png", "/journal/x.ico", "/replay/1.svg", "/icons.txt/x"]) {
    const res = await request.get(`${BASE_URL}${p}`, { maxRedirects: 0 });
    expect(res.status(), p).toBe(307);
    expect(new URL(res.headers()["location"], BASE_URL).pathname, p).toBe("/login");
    expect(res.headers()["cache-control"], `${p}: an answer about this session, kept by no cache`).toContain("no-store");
  }
  const data = await request.get(`${BASE_URL}/api/proxy/fund/x.txt`, { maxRedirects: 0 });
  expect(data.status()).toBe(401);
  expect(data.headers()["cache-control"]).toContain("no-store");
});

test("what a browser fetches without its session opens", async ({ request }) => {
  for (const [p, type] of [
    ["/favicon.ico", "image/"], ["/icon.svg", "image/svg+xml"], ["/apple-icon.png", "image/png"],
    ["/apple-touch-icon.png", "image/png"], ["/apple-touch-icon-precomposed.png", "image/png"], ["/icons/icon-192.png", "image/png"],
    ["/manifest.webmanifest", "json"], ["/robots.txt", "text/plain"], ["/sw.js", "javascript"],
  ]) {
    const res = await request.get(`${BASE_URL}${p}`, { maxRedirects: 0 });
    expect(res.status(), p).toBe(200);
    expect(res.headers()["content-type"], p).toContain(type);
  }
});

test("what is said with a deletion reaches the control plane", async ({ page, context }) => {
  // A sign-in of its own: a deletion needs a password typed within the last five minutes.
  const login = await fetch(`${API_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian-Device": DEMO_DEVICE, "X-Meridian-Relay": relayToken() },
    body: JSON.stringify({ operator: DEMO_DESK_OPERATOR, password: DEMO_DESK_PASSWORD }),
  });
  const { token } = (await login.json()) as { token: string };
  await context.addCookies([{ name: "meridian_session", value: await sealSession(token, 1800), domain: new URL(BASE_URL).hostname, path: "/" }]);
  await context.addInitScript(() => sessionStorage.setItem("meridian_tab_signed_in", "1"));    // or the page signs out
  await page.goto("/management");                                // a signed-in page hands the session its check value
  const answers = await page.evaluate(async () => {
    const csrf = /(?:^|; )meridian_csrf=([^;]+)/.exec(document.cookie)?.[1] ?? "";
    const ask = async (body?: string) => {
      const r = await fetch("/api/proxy/fund/investors/99999999", { method: "DELETE", headers: { "X-Meridian-CSRF": csrf }, body });
      return [r.status, JSON.stringify(await r.json())] as const;
    };
    return { said: await ask(JSON.stringify({ reason: "entered twice" })), silent: await ask() };
  });
  expect(answers.said, answers.said[1]).toEqual([404, expect.stringContaining("no such investor")]);
  expect(answers.silent[0], "without its reason it is refused").toBe(422);
});
