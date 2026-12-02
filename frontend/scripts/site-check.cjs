/**
 * Opens every page of the built dashboard at a phone and a desktop width against
 * the throwaway API (backend/scripts/site_check_server.py) and fails on a page
 * error, a failed sign-in, or any sideways scroll. Then the phone features: the
 * service worker takes control, a pushed alert becomes a notification, and with
 * the network cut a page turns into the offline page instead of an error.
 *
 *   node scripts/site-check.cjs <trade id>     (dashboard on :3100, API on :8090)
 */
const { chromium } = require("playwright");
const { createHmac } = require("node:crypto");

// The same secret as the check API (site_check_server.py) and the dashboard under test.
const RELAY_SECRET = process.env.MERIDIAN_RELAY_SECRET || "site-check-relay-" + "r".repeat(32);
process.env.MERIDIAN_RELAY_SECRET = RELAY_SECRET;
function relayToken() {
  const ts = String(Math.floor(Date.now() / 1000));
  return `v1.${ts}.${createHmac("sha256", RELAY_SECRET).update(`meridian-relay-v1:${ts}`).digest("base64url")}`;
}

// The check API's demo partner (backend/scripts/site_check_server.py; made up, local only).
const DEMO_TOTP_SECRET = "MERIDIANSITECHECKDEMOTOTP234567A";
function totp(base32, nowMs = Date.now()) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of base32.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(nowMs / 30000)));
  const mac = createHmac("sha1", key).update(counter).digest();
  const o = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}

const BASE = "http://127.0.0.1:3100";
const API = "http://127.0.0.1:8090";
const tradeId = process.argv[2] || "1";
const PAGES = ["/", "/investor", "/investor/login", "/investor/activate", "/operator", "/management", "/admin", "/desk", "/metrics", "/today", "/algos", "/algos/check", "/trades", `/trades/${tradeId}`, "/reports", "/analytics", "/journal",
  "/replay", "/reliability", "/strategy", "/controls", "/alerts", "/plan", "/offline"];
const WIDTHS = [[390, 844], [1366, 900]];

(async () => {
  // From the device the check API approved up front (backend/scripts/site_check_server.py).
  const login = await fetch(`${API}/api/auth/login`, { method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian-Device": "site-check-device-" + "c".repeat(32), "X-Meridian-Relay": relayToken() },
    // The check API's owner (its MERIDIAN_OPERATOR default): a sign-in names its account.
    body: JSON.stringify({ operator: process.env.MERIDIAN_OPERATOR || "sehej", password: "site-check" }) });
  if (!login.ok) { console.error("sign-in to the check API failed:", login.status); process.exit(1); }
  const { token: raw } = await login.json();
  // The dashboard only accepts its own sealed session cookie (lib/session-cookie.ts).
  const { sealSession } = await import("../lib/session-cookie.ts");
  const token = await sealSession(raw, 3600);
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  let failures = 0;
  for (const [width, height] of WIDTHS) {
    const ctx = await browser.newContext({ viewport: { width, height }, locale: "en-IN", bypassCSP: true });
    await ctx.addCookies([{ name: "meridian_session", value: token, domain: "127.0.0.1", path: "/" }]);
    // A tab that signed in itself (lib/awayGuard.ts): otherwise every desk page signs out at once.
    await ctx.addInitScript(() => { try { sessionStorage.setItem("meridian_tab_signed_in", "1"); } catch {} });
    for (const path of PAGES) {
      const page = await ctx.newPage();
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      const res = await page.goto(BASE + path, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(2500);
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      // The page clips sideways overflow, so a too-wide card never scrolls: it is cut off. Look for that directly.
      const cut = await page.evaluate(() => [...document.querySelectorAll("#main section, #main svg, #main table")]
        .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.right > window.innerWidth + 1; })
        .map((e) => (e.querySelector("header") || e).textContent.trim().slice(0, 40)));
      const onLogin = new URL(page.url()).pathname.startsWith("/login");
      const words = (await page.evaluate(() => document.body.innerText)).trim().length;
      const bad = errors.length > 0 || sideways > 1 || cut.length > 0 || onLogin || !res || res.status() >= 400 || words < 40;
      if (bad) failures += 1;
      console.log(`${bad ? "FAIL" : "ok  "} ${width}px ${path}  status ${res ? res.status() : "none"}  page errors ${errors.length}  sideways ${sideways}px${cut.length ? `  CUT OFF: ${cut.slice(0, 3).join(" | ")}` : ""}${onLogin ? "  (sent to sign-in)" : ""}${errors[0] ? "  " + errors[0] : ""}`);
      await page.close();
    }
    await ctx.close();
  }
  // ── the partners' portal, with the investor cookie only ────────────────────
  // Signs in as the check API's demo partner through the dashboard's own partner
  // session route (username, password, a TOTP code from the demo seed in
  // backend/scripts/site_check_server.py). A check API without partner endpoints
  // answers 404: the portal is then opened with a made-up sealed cookie and must
  // show its "being prepared" state cleanly instead.
  {
    const login = await fetch(`${BASE}/api/investor/session`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: "demo.investor", password: "site-check-investor", totp: totp(DEMO_TOTP_SECRET) }) });
    let partner = null;
    let real = false;
    if (login.ok) {
      const set = login.headers.getSetCookie().find((c) => c.startsWith("meridian_investor="));
      partner = set ? decodeURIComponent(set.split(";")[0].slice("meridian_investor=".length)) : null;
      real = !!partner;
      const strict = !!set && /samesite=strict/i.test(set) && /httponly/i.test(set) && !/max-age|expires/i.test(set);
      if (!strict) failures += 1;
      console.log(`${strict ? "ok  " : "FAIL"} partner sign-in through /api/investor/session: an httpOnly, SameSite=Strict, browser-session cookie`);
    } else if (login.status === 404) {
      const { sealInvestorSession } = await import("../lib/session-cookie.ts");
      partner = await sealInvestorSession("site-check-partner-token", 1800);
      console.log("note the check API has no partner endpoints: checking the portal's 'being prepared' state");
    } else {
      failures += 1;
      console.log(`FAIL partner sign-in through /api/investor/session answered ${login.status}`);
    }
    for (const [width, height] of partner ? WIDTHS : []) {
      const ctx = await browser.newContext({ viewport: { width, height }, locale: "en-IN", bypassCSP: true });
      await ctx.addCookies([{ name: "meridian_investor", value: partner, domain: "127.0.0.1", path: "/", sameSite: "Strict", httpOnly: true }]);
      // A tab that signed in itself (lib/investor/guard.ts): otherwise the portal signs out at once.
      await ctx.addInitScript(() => { try { sessionStorage.setItem("meridian_investor_tab", "1"); sessionStorage.setItem("meridian_investor_signed_at", String(Date.now())); } catch {} });
      const page = await ctx.newPage();
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      const res = await page.goto(`${BASE}/investor/portal`, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(3500);
      const path = new URL(page.url()).pathname;
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      const text = await page.evaluate(() => document.body.innerText);
      const drawn = real ? /current value/i.test(text) && /your statements/i.test(text) : /being prepared/i.test(text);
      const bad = path !== "/investor/portal" || errors.length > 0 || sideways > 1 || !res || res.status() >= 400 || !drawn;
      if (bad) failures += 1;
      console.log(`${bad ? "FAIL" : "ok  "} ${width}px /investor/portal${real ? "" : " (being prepared)"}  status ${res ? res.status() : "none"}  page errors ${errors.length}  sideways ${sideways}px${path !== "/investor/portal" ? `  (sent to ${path})` : ""}${errors[0] ? "  " + errors[0] : ""}`);
      // The desk's relay never opens with the partner cookie, and the partner relay goes nowhere but its list.
      const [desk, deskInvestor, offList, write] = await page.evaluate(async () => [
        (await fetch("/api/proxy/status")).status, (await fetch("/api/proxy/investor/me")).status,
        (await fetch("/api/investor-proxy/fund/overview")).status, (await fetch("/api/investor-proxy/me", { method: "POST" })).status]);
      const walled = desk === 401 && deskInvestor === 401 && offList === 404 && write === 405;
      if (!walled) failures += 1;
      console.log(`${walled ? "ok  " : "FAIL"} ${width}px the desk's relay refuses the partner cookie (${desk}, ${deskInvestor}); the partner relay refuses off-list paths (${offList}) and writes (${write})`);
      if (real && width === WIDTHS[0][0]) {
        const pdf = await page.evaluate(async () => {
          const list = await (await fetch("/api/investor-proxy/statements")).json();
          const period = (list.statements || [])[0]?.period;
          if (!period) return "no statements";
          const r = await fetch(`/api/investor-proxy/statements/${period}.pdf`);
          const head = new Uint8Array(await r.arrayBuffer()).slice(0, 5);
          return `${r.status} ${r.headers.get("content-type")} ${String.fromCharCode(...head)}`;
        });
        const ok = /^200 application\/pdf %PDF-/.test(pdf);
        if (!ok) failures += 1;
        console.log(`${ok ? "ok  " : "FAIL"} a statement downloads as a PDF through the partner relay (${pdf})`);
      }
      await ctx.close();
    }
    if (real) {
      await fetch(`${BASE}/api/investor/session`, { method: "DELETE", headers: { Cookie: `meridian_investor=${partner}` } });
      const after = await fetch(`${BASE}/api/investor-proxy/me`, { headers: { Cookie: `meridian_investor=${partner}` } });
      if (after.status !== 401) failures += 1;
      console.log(`${after.status === 401 ? "ok  " : "FAIL"} after sign-out the partner session is over on the server too (${after.status})`);
    }
  }
  // ── the phone: service worker, a pushed alert, no network ──────────────────
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "en-IN", bypassCSP: true });
    await ctx.addCookies([{ name: "meridian_session", value: token, domain: "127.0.0.1", path: "/" }]);
    // A tab that signed in itself (lib/awayGuard.ts): otherwise every desk page signs out at once.
    await ctx.addInitScript(() => { try { sessionStorage.setItem("meridian_tab_signed_in", "1"); } catch {} });
    const page = await ctx.newPage();
    const check = (ok, what) => { if (!ok) failures += 1; console.log(`${ok ? "ok  " : "FAIL"} phone: ${what}`); };
    await page.goto(`${BASE}/today`, { waitUntil: "domcontentloaded" });
    const controlled = await page.evaluate(async () => {
      const reg = await navigator.serviceWorker.ready;
      for (let i = 0; i < 100 && !navigator.serviceWorker.controller; i += 1) await new Promise((r) => setTimeout(r, 100));
      const kept = await (await caches.open("meridian-static-v1")).keys();
      return { active: !!reg.active, controller: !!navigator.serviceWorker.controller, scope: reg.scope,
        offline: kept.some((k) => new URL(k.url).pathname === "/offline"),
        pages: kept.filter((k) => !/\/_next\/static\/|\/icons\/|\/offline$/.test(new URL(k.url).pathname)).length };
    });
    check(controlled.active && controlled.controller, "the service worker is in control of the page");
    check(controlled.offline, "the offline page is stored on the phone");
    check(controlled.pages === 0, "no page or API answer is stored");
    // A headless browser refuses every notification, so the worker's own handler is given a
    // push and what it asks the phone to show is read back. Delivery by Apple or Google to a
    // real phone is the one step no test here can cover.
    try {
      const worker = ctx.serviceWorkers()[0];
      const shown = await Promise.race([worker.evaluate(async () => {
        const asked = [];
        self.registration.showNotification = async (title, options) => { asked.push({ title, ...options }); };
        for (const data of [{ title: "Trade entered", body: "NIFTY 24500 CE at ₹212.40", kind: "entry", level: "info", ts: 1 },
          { title: "Program crashed", body: "exit code 1", kind: "crash", level: "critical", ts: 2 }]) {
          self.dispatchEvent(new PushEvent("push", { data: JSON.stringify(data) }));
        }
        await new Promise((r) => setTimeout(r, 300));
        return asked;
      }), new Promise((_, reject) => setTimeout(() => reject(new Error("the worker did not answer")), 8000))]);
      check(shown.length === 2 && shown[0].title === "Trade entered" && shown[0].body === "NIFTY 24500 CE at ₹212.40"
        && shown[0].data.url === "/today" && shown[1].requireInteraction === true && shown[1].data.url === "/controls",
      "a pushed alert asks the phone for a notification (a crash stays until tapped and opens Controls)");
    } catch (e) {
      check(false, `a pushed alert asks the phone for a notification (${e.message})`);
    }
    await page.waitForTimeout(11000);                      // the desk saves its figures for the offline page
    // The network is cut where the worker sees it: its own fetch fails, as it does with no signal.
    // (A browser's "offline" switch is not applied to service workers the same way in every version.)
    await ctx.serviceWorkers()[0].evaluate(() => { self.fetch = () => Promise.reject(new TypeError("no network")); });
    await page.goto(`${BASE}/controls`, { waitUntil: "domcontentloaded" }).catch(() => undefined);
    await page.waitForTimeout(1500);
    const text = (await page.evaluate(() => document.body.innerText).catch(() => "")).toLowerCase();
    const offline = text.includes("no connection") && text.includes("old");
    check(offline, "with the network cut, a page becomes the offline page, figures marked old");
    if (!offline) console.log("     the page showed:", JSON.stringify(text.slice(0, 200)));
    await ctx.close();
  }
  await browser.close();
  console.log(failures ? `${failures} page check(s) failed` : `all ${PAGES.length * WIDTHS.length} page checks and the phone checks passed`);
  process.exit(failures ? 1 : 0);
})();
