/**
 * The control center and the partners' portal end to end, in a real browser, against the
 * throwaway API (backend/scripts/site_check_server.py) and the built dashboard:
 *
 *   create a fund → link an algorithm → add an investor → commitment (zero refused, visibly) →
 *   invite → activate (TOTP from the provisioning link) → partner sign-in through the form →
 *   Documents card reads 0/14 → the KYC gate refuses the first contribution → checklist done →
 *   contribution → letter draft, approval by a second account (compliance), shown to the
 *   partner → statement PDF (text checked) → call, distribution, crystallise, fee payment →
 *   the partner cookie cannot open /management or its API → mobile layout without sideways
 *   scroll → 30 seconds hidden signs out → invite reuse refused → sign-in lockout.
 *
 *   node scripts/portal-flow.cjs        (dashboard on :3100, API on :8090; PW_CHROMIUM optional)
 *
 * Everything here is made up and local; nothing reaches a broker.
 */
const { chromium } = require("playwright");
const { createHmac } = require("node:crypto");

const RELAY_SECRET = process.env.MERIDIAN_RELAY_SECRET || "site-check-relay-" + "r".repeat(32);
process.env.MERIDIAN_RELAY_SECRET = RELAY_SECRET;
const BASE = process.env.PORTAL_FLOW_BASE || "http://127.0.0.1:3100";
const API = process.env.PORTAL_FLOW_API || "http://127.0.0.1:8090";
const DEVICE = "site-check-device-" + "c".repeat(32);

function relayToken() {
  const ts = String(Math.floor(Date.now() / 1000));
  return `v1.${ts}.${createHmac("sha256", RELAY_SECRET).update(`meridian-relay-v1:${ts}`).digest("base64url")}`;
}

function totp(base32, step = Math.floor(Date.now() / 30000)) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of base32.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const mac = createHmac("sha1", key).update(counter).digest();
  const o = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}

let failures = 0;
function check(ok, what, extra = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "ok  " : "FAIL"} ${what}${extra ? `  (${extra})` : ""}`);
  return ok;
}

/** A desk sign-in on the check API from its approved device, as a sealed dashboard cookie. */
async function deskCookie(body) {
  const r = await fetch(`${API}/api/auth/login`, { method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian-Device": DEVICE, "X-Meridian-Relay": relayToken() }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`desk sign-in failed: ${r.status} ${await r.text()}`);
  const { token } = await r.json();
  const { sealSession } = await import("../lib/session-cookie.ts");
  return sealSession(token, 3600);
}

async function deskContext(browser, cookie, width = 1366) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, locale: "en-IN", bypassCSP: true });
  await ctx.addCookies([{ name: "meridian_session", value: cookie, domain: "127.0.0.1", path: "/" }]);
  await ctx.addInitScript(() => { try { sessionStorage.setItem("meridian_tab_signed_in", "1"); sessionStorage.setItem("meridian_signed_at", String(Date.now())); } catch {} });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/management`, { waitUntil: "domcontentloaded" });
  // The management relay, from the page itself (same origin, the desk cookie).
  const call = (method, path, body) => page.evaluate(async ([m, p, b]) => {
    // As the dashboard does: a change carries the session's CSRF token from its cookie (lib/csrfClient.ts).
    const csrf = (document.cookie.split(";").map((c) => c.trim().split("=")).find(([n]) => n === "meridian_csrf" || n === "__Host-meridian_csrf") || [])[1];
    const headers = { ...(b ? { "Content-Type": "application/json" } : {}), ...(m !== "GET" && csrf ? { "X-Meridian-CSRF": csrf } : {}) };
    const r = await fetch(`/api/proxy${p}`, { method: m, headers, body: b ? JSON.stringify(b) : undefined });
    let data = null;
    try { data = await r.json(); } catch {}
    return { status: r.status, data };
  }, [method, path, body ?? null]);
  return { ctx, page, call };
}

(async () => {
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const owner = await deskContext(browser, await deskCookie({ operator: process.env.MERIDIAN_OPERATOR || "sehej", password: "site-check" }));
  const { call } = owner;
  const today = new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10);
  const daysAgo = (n) => new Date(Date.now() + 5.5 * 3600_000 - n * 86400_000).toISOString().slice(0, 10);

  // ── the books ──────────────────────────────────────────────────────────────
  const fund = await call("POST", "/fund/funds", { name: "Flow Fund", inception: daysAgo(3) });
  check(fund.status === 200, "create a fund", fund.status);
  const fid = fund.data?.fund?.id;
  const algos = await call("GET", "/algos");
  const algoList = Array.isArray(algos.data) ? algos.data : Array.isArray(algos.data?.algos) ? algos.data.algos : [];
  const free = algoList.map((a) => a.id || a.algo_id).find((id) => id && id !== "check");
  if (free) check((await call("POST", `/fund/funds/${fid}/algos`, { algo_id: free })).status === 200, "link an algorithm to the fund");
  else console.log("note no free algorithm on the check API: linking is covered by the backend tests");
  const inv = await call("POST", "/fund/investors", { name: "Flow Partner", type: "individual" });
  check(inv.status === 200 && inv.data.investor.status === "prospect", "add an investor (prospect)");
  const iid = inv.data.investor.id;
  const zero = await call("POST", `/fund/investors/${iid}/commitments`, { fund_id: fid, amount: 0 });
  check(zero.status === 400 && /more than zero/.test(zero.data?.detail || ""), "a zero commitment is a visible error", zero.data?.detail);
  check((await call("POST", `/fund/investors/${iid}/commitments`, { fund_id: fid, amount: 500000, date: daysAgo(3) })).status === 200, "record a commitment");
  const invite = await call("POST", `/fund/investors/${iid}/invite`);
  const code = invite.data?.code || "";
  check(invite.status === 200 && /^MC(-[A-HJKMNP-Z2-9]{4}){4}$/.test(code), "issue an invite (no 0/O/1/I/L)", code.slice(0, 3));

  // ── activation and sign-in, as the partner ─────────────────────────────────
  const pctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: "en-IN", bypassCSP: true });
  const ppage = await pctx.newPage();
  await ppage.goto(`${BASE}/investor/activate`, { waitUntil: "domcontentloaded" });
  const act = await ppage.evaluate(async ([c]) => {
    const r = await fetch("/api/investor/session/activate", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: c, username: "flow.partner", password: "flow-partner-pass-1" }) });
    return { status: r.status, data: await r.json() };
  }, [code]);
  const secret = new URL(act.data.otpauth_uri || "otpauth://totp/x?secret=").searchParams.get("secret");
  check(act.status === 200 && !!secret, "activation gives the authenticator link", act.status === 200 ? "" : JSON.stringify(act.data));
  const step = Math.floor(Date.now() / 30000);
  const confirm = await ppage.evaluate(async ([c, t]) => {
    const r = await fetch("/api/investor/session/confirm", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: c, totp: t }) });
    return r.status;
  }, [code, totp(secret, step - 1)]);
  check(confirm === 200, "the first authenticator code activates the account");
  const reuse = await ppage.evaluate(async ([c]) => (await fetch("/api/investor/session/activate", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: c, username: "flow.other", password: "flow-partner-pass-1" }) })).status, [code]);
  check(reuse === 400, "the invite cannot be used twice", reuse);
  await pctx.clearCookies();
  await ppage.goto(`${BASE}/investor/login`, { waitUntil: "domcontentloaded" });
  await ppage.fill('input[name="username"]', "flow.partner");
  await ppage.fill('input[name="password"]', "flow-partner-pass-1");
  await ppage.fill('input[name="totp"]', totp(secret, step));
  await Promise.all([ppage.waitForURL(/\/investor\/portal/, { timeout: 20000 }).catch(() => null), ppage.click('button[type="submit"]')]);
  check(new URL(ppage.url()).pathname === "/investor/portal", "the partner signs in through the form");
  await ppage.waitForTimeout(3000);
  let text = await ppage.evaluate(() => document.body.innerText);
  check(/0\/14\s*complete/i.test(text) && /still needed/i.test(text) && !/onboarding is complete/i.test(text), "Documents card: 0/14 from the real checklist, pending items listed");
  const sideways = await ppage.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check(sideways <= 1, "the portal fits a 390 px phone", `${sideways}px`);
  const walled = await ppage.evaluate(async () => [(await fetch("/api/proxy/fund/overview")).status, (await fetch("/management", { redirect: "manual" })).status]);
  check(walled[0] === 401 && walled[1] !== 200, "the partner cookie opens neither the management API nor its pages", walled.join(","));

  // ── the KYC gate and the first contribution ────────────────────────────────
  const flow = { investor_id: iid, fund_id: fid, date: daysAgo(2) };
  check((await call("POST", "/fund/transactions", { ...flow, type: "call", amount: 300000 })).status === 200, "a capital call");
  const blocked = await call("POST", "/fund/transactions", { ...flow, type: "contribution", amount: 300000 });
  check(blocked.status === 400 && /KYC/.test(blocked.data?.detail || ""), "the first contribution waits for KYC", blocked.status);
  const keys = ["eligibility", "pan", "identity", "address", "bank", "photo", "fatca_crs", "pep_sanctions", "risk_profile", "nominee", "fee_schedule", "offering_document", "subscription_agreement"];
  const onboarding = Object.fromEntries(keys.map((k) => [k, { status: "done" }]).concat([["side_letter", { status: "na" }]]));
  check((await call("PATCH", `/fund/investors/${iid}`, { onboarding })).status === 200, "the checklist is completed");
  check((await call("POST", "/fund/transactions", { ...flow, type: "contribution", amount: 300000 })).status === 200, "the contribution is booked");
  const after = await call("GET", `/fund/investors/${iid}`);
  check(after.data?.investor?.status === "active", "lifecycle: the investor is now active", after.data?.investor?.status);

  // ── a letter, approved by a second account ─────────────────────────────────
  const op = await call("POST", "/operators", { name: "flowcompliance", password: "flow-compliance-1" });
  check(op.status === 200, "a second desk account");
  check((await call("POST", "/fund/roles/flowcompliance", { role: "compliance" })).status === 200, "granted the Compliance role");
  const letter = await call("POST", "/fund/updates", { title: "Welcome to the fund", body: "Dear partner,\n\nMade-up letter.", investor_id: iid });
  const lid = letter.data?.update?.id;
  await call("POST", `/fund/updates/${lid}/submit`);
  const selfApprove = await call("POST", `/fund/updates/${lid}/approve`);
  check(selfApprove.status === 400 || selfApprove.status === 403, "the author cannot approve their own letter", selfApprove.status);
  const comp = await deskContext(browser, await deskCookie({ operator: "flowcompliance", password: "flow-compliance-1" }));
  const approved = await comp.call("POST", `/fund/updates/${lid}/approve`);
  check(approved.status === 200 && approved.data?.update?.status === "published", "compliance approves and publishes it");
  const compWrite = await comp.call("POST", "/fund/transactions", { ...flow, type: "call", amount: 1 });
  check(compWrite.status === 403, "compliance cannot book capital flows", compWrite.status);
  await comp.ctx.close();
  await ppage.reload({ waitUntil: "domcontentloaded" });
  await ppage.waitForTimeout(3000);
  text = await ppage.evaluate(() => document.body.innerText);
  check(/Welcome to the fund/.test(text), "the partner reads the approved letter");
  check(/14\/14\s*complete/i.test(text), "Documents card: 14/14 complete");

  // ── more flows ─────────────────────────────────────────────────────────────
  check((await call("POST", "/fund/transactions", { ...flow, type: "distribution", amount: 1000, date: daysAgo(1) })).status === 200, "a distribution");
  check((await call("POST", `/fund/funds/${fid}/crystallize`, { period_end: daysAgo(1) })).status === 200, "crystallise the performance fee");
  const fees = await call("GET", `/fund/fees?fund_id=${fid}`);
  const bal = fees.data?.funds?.[0]?.manager_balance || 0;
  // Paid against the balance at the previous close: one paisa is always within it once fees exist.
  if (bal >= 0.02) {
    const fee = await call("POST", "/fund/transactions", { fund_id: fid, type: "fee_payment", amount: 0.01, date: today });
    check(fee.status === 200, "a fee payment to the manager", fee.data?.detail);
  }
  else console.log("note the manager balance is still zero: fee payments are covered by the backend tests");
  const red = await call("POST", "/fund/transactions", { ...flow, type: "redemption", amount: 1000, date: today });
  check(red.status === 200, "a redemption");

  // ── the statement ──────────────────────────────────────────────────────────
  const pdf = await ppage.evaluate(async () => {
    const list = await (await fetch("/api/investor-proxy/statements")).json();
    const period = (list.statements || [])[0]?.period;
    const r = await fetch(`/api/investor-proxy/statements/${period}.pdf`);
    const bytes = new Uint8Array(await r.arrayBuffer());
    return { status: r.status, type: r.headers.get("content-type"), text: new TextDecoder("latin1").decode(bytes) };
  });
  check(pdf.status === 200 && /application\/pdf/.test(pdf.type) && pdf.text.startsWith("%PDF"), "the statement downloads as a PDF");
  check(/Flow Partner/.test(pdf.text) && /Closing value/.test(pdf.text) && /FLOW FUND/.test(pdf.text), "the statement names the partner, the fund and the closing value");

  // ── 30 seconds away signs out ──────────────────────────────────────────────
  await ppage.evaluate(() => {
    sessionStorage.setItem("meridian_investor_hidden_at", String(Date.now() - 31_000));
    window.dispatchEvent(new Event("focus"));
  });
  await ppage.waitForURL(/\/investor\/login/, { timeout: 10000 }).catch(() => null);
  check(new URL(ppage.url()).pathname === "/investor/login", "30 seconds hidden: signed out");
  const dead = await ppage.evaluate(async () => (await fetch("/api/investor-proxy/me")).status);
  check(dead === 401, "and the session is over on the server", dead);

  // ── lockout (last: it locks this address out) ──────────────────────────────
  let last = 0;
  for (let i = 0; i < 7; i += 1) {
    last = await ppage.evaluate(async () => (await fetch("/api/investor/session", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: "flow.partner", password: "wrong-password-xx", totp: "000000" }) })).status);
  }
  check(last === 429, "repeated wrong sign-ins are locked out", last);

  await pctx.close();
  await owner.ctx.close();
  await browser.close();
  console.log(failures ? `${failures} portal-flow check(s) failed` : "the portal flow passed");
  process.exit(failures ? 1 : 0);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
