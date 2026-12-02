/**
 * Security headers: what the built dashboard sends (next.config.mjs), what the
 * control plane sends (backend app/main.py), that HSTS goes out on Vercel, and that
 * no other site can frame a page of the desk.
 */
import { execFileSync } from "node:child_process";
import path from "node:path";

import { type APIResponse, expect, test } from "@playwright/test";

import { API_URL, BASE_URL } from "./support";

const PAGES = ["/", "/login", "/investor/login", "/offline", "/desk", "/investor/portal"];

function expectHardened(res: APIResponse, what: string) {
  const h = res.headers();
  const csp = h["content-security-policy"] ?? "";
  expect(csp, `${what}: a Content-Security-Policy`).toContain("default-src 'self'");
  // Framing refused both ways: the CSP directive and the older header.
  expect(/frame-ancestors 'none'/.test(csp) || h["x-frame-options"] === "DENY", `${what}: framing refused`).toBe(true);
  expect(csp, `${what}: frame-ancestors 'none'`).toContain("frame-ancestors 'none'");
  expect(h["x-frame-options"], `${what}: X-Frame-Options`).toBe("DENY");
  expect(csp, `${what}: no plugins`).toContain("object-src 'none'");
  expect(csp, `${what}: no <base> rewrite`).toContain("base-uri 'none'");
  expect(h["x-content-type-options"], `${what}: nosniff`).toBe("nosniff");
  expect(h["referrer-policy"], `${what}: Referrer-Policy`).toMatch(/^(no-referrer|same-origin|strict-origin(-when-cross-origin)?)$/);
  expect(h["x-powered-by"], `${what}: no framework banner`).toBeUndefined();
}

test.describe("dashboard headers", () => {
  for (const p of PAGES) {
    test(`${p} is served hardened`, async ({ request }) => {
      // Signed-in pages answer a redirect without a session; the redirect carries the headers too.
      const res = await request.get(`${BASE_URL}${p}`, { maxRedirects: 0 });
      expect(res.status()).toBeLessThan(500);
      expectHardened(res, p);
    });
  }

  test("the relay answers hardened too, and refuses without a session", async ({ request }) => {
    const res = await request.get(`${BASE_URL}/api/proxy/status`, { maxRedirects: 0 });
    expect(res.status()).toBe(401);
    expectHardened(res, "/api/proxy/status");
  });

  test("no HSTS over plain http (a local `next start`)", async ({ request }) => {
    const res = await request.get(`${BASE_URL}/login`);
    expect(res.headers()["strict-transport-security"]).toBeUndefined();
  });
});

/** The header list next.config.mjs would serve, with the given environment. */
function configHeaders(env: Record<string, string>): { source: string; headers: { key: string; value: string }[] }[] {
  const script =
    "const { pathToFileURL } = require('node:url');" +
    "import(pathToFileURL(process.argv[1]).href).then(async (m) => process.stdout.write(JSON.stringify(await m.default.headers())));";
  const out = execFileSync(process.execPath, ["-e", script, path.join(__dirname, "..", "next.config.mjs")], {
    env: { ...process.env, VERCEL: "", ...env },
    encoding: "utf8",
  });
  return JSON.parse(out);
}

test.describe("next.config.mjs header logic", () => {
  test("on Vercel: HSTS for two years with subdomains, and insecure requests upgraded", () => {
    const all = configHeaders({ VERCEL: "1" }).find((r) => r.source === "/:path*")!.headers;
    const get = (k: string) => all.find((h) => h.key.toLowerCase() === k.toLowerCase())?.value;
    const hsts = get("Strict-Transport-Security") ?? "";
    expect(Number(/max-age=(\d+)/.exec(hsts)?.[1] ?? 0)).toBeGreaterThanOrEqual(31536000);
    expect(hsts).toContain("includeSubDomains");
    expect(get("Content-Security-Policy")).toContain("upgrade-insecure-requests");
    expect(get("Content-Security-Policy")).toContain("frame-ancestors 'none'");
    expect(get("X-Frame-Options")).toBe("DENY");
  });

  test("off Vercel: no HSTS (it would break plain-http local development)", () => {
    const all = configHeaders({}).find((r) => r.source === "/:path*")!.headers;
    expect(all.some((h) => h.key === "Strict-Transport-Security")).toBe(false);
  });
});

test("the control plane answers hardened", async ({ request }) => {
  const res = await request.get(`${API_URL}/health`);
  expect(res.ok()).toBe(true);
  const h = res.headers();
  expect(h["content-security-policy"]).toContain("frame-ancestors 'none'");
  expect(h["x-frame-options"]).toBe("DENY");
  expect(h["x-content-type-options"]).toBe("nosniff");
  expect(h["referrer-policy"]).toBe("no-referrer");
});

test.describe("framing", () => {
  // The browser's own CSP enforcement is on here (the suite's default turns it off).
  test.use({ bypassCSP: false });

  test("another site cannot frame the sign-in page", async ({ page }) => {
    const blocked: string[] = [];
    page.on("console", (m) => {
      if (/frame-ancestors|X-Frame-Options|refused to (display|frame)/i.test(m.text())) blocked.push(m.text());
    });
    await page.setContent(`<iframe id="f" src="${BASE_URL}/login" width="800" height="600"></iframe>`);
    await page.waitForTimeout(2000);
    const frame = page.frames().find((f) => f !== page.mainFrame());
    const text = frame ? await frame.evaluate(() => document.body?.innerText ?? "").catch(() => "") : "";
    // A refused frame is an error page with no content of the dashboard's.
    expect(text).not.toMatch(/password|sign in|meridian/i);
    expect(blocked.length, "the browser said why it refused").toBeGreaterThan(0);
  });
});
