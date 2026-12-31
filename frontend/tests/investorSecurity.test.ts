/**
 * The partners' side is a separate audience: which paths are public, which open
 * only with the investor cookie, what the investor relay forwards (an allow-list),
 * what the desk's relay refuses, and that neither session cookie opens the other's
 * door. Also the sign-out rules and the activation rules.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  INVESTOR_AWAY_LIMIT_MS,
  INVESTOR_SESSION_CAP_MS,
  clockLeft,
  investorShouldSignOut,
  investorTimeLeft,
} from "../lib/investor/guard.ts";
import { NOT_OPEN, partnerDetail } from "../lib/investor/messages.ts";
import { deskRelayRefuses, investorFetchAllowed, investorRelayTarget } from "../lib/investor/relayPolicy.ts";
import {
  groupSecret,
  isPartnerToken,
  normalizeInviteCode,
  normalizeTotp,
  normalizeUsername,
  parseOtpauth,
  passwordIssues,
  passwordStrength,
  validInviteCode,
  validTotp,
  validUsername,
} from "../lib/investor/validate.ts";
import { isInvestorZone, isPublicPath } from "../lib/publicPaths.ts";
import {
  INVESTOR_SESSION_CAP_SEC,
  b64u,
  investorCookieName,
  investorCookieOptions,
  openInvestorSession,
  openSession,
  sealInvestorSession,
  sealSession,
  sessionCookieName,
} from "../lib/session-cookie.ts";

function jwt(claims: object): string {
  const part = (o: object) => b64u(new TextEncoder().encode(JSON.stringify(o)));
  return `${part({ alg: "HS256", typ: "JWT" })}.${part(claims)}.c2lnbmF0dXJl`;
}

function withSecret<T>(secret: string | undefined, run: () => Promise<T>): Promise<T> {
  const before = { s: process.env.MERIDIAN_SESSION_SECRET, r: process.env.MERIDIAN_RELAY_SECRET };
  delete process.env.MERIDIAN_RELAY_SECRET;
  if (secret === undefined) delete process.env.MERIDIAN_SESSION_SECRET;
  else process.env.MERIDIAN_SESSION_SECRET = secret;
  return run().finally(() => {
    if (before.s === undefined) delete process.env.MERIDIAN_SESSION_SECRET;
    else process.env.MERIDIAN_SESSION_SECRET = before.s;
    if (before.r !== undefined) process.env.MERIDIAN_RELAY_SECRET = before.r;
  });
}

const NOW = Date.UTC(2026, 11, 1, 6, 0, 0);
const DESK = jwt({ sub: "owner", role: "owner", exp: NOW / 1000 + 3600 });
const PARTNER = jwt({ sub: "inv-7", scope: "investor", exp: NOW / 1000 + 3600 });

// ── paths ───────────────────────────────────────────────────────────────────
test("the partners' landing, sign-in, activation and session route are public", () => {
  for (const p of ["/investor", "/investor/login", "/investor/activate", "/api/investor/session", "/api/investor/session/activate", "/api/investor/session/confirm"]) {
    assert.equal(isPublicPath(p), true, p);
    assert.equal(isInvestorZone(p), false, p);
  }
});

test("the portal and the investor relay open only through the investor door", () => {
  for (const p of ["/investor/portal", "/investor/portal/statements", "/api/investor-proxy/accounts", "/api/investor-proxy/statements/2026-10.pdf", "/investor/x", "/api/investor/me"]) {
    assert.equal(isPublicPath(p), false, p);
    assert.equal(isInvestorZone(p), true, p);
  }
});

test("the desk's pages and relay are never in the investor zone", () => {
  for (const p of ["/", "/desk", "/operator", "/management", "/admin", "/api/proxy/status", "/api/proxy/investor/me", "/investors", "/investorportal", "/login"]) {
    assert.equal(isInvestorZone(p), false, p);
  }
  for (const p of ["/investorportal", "/investors", "/investor/loginx", "/api/investor-proxyx"]) assert.equal(isPublicPath(p), false, p);
});

test("proxy.ts sends the investor zone to the investor cookie and the partner sign-in", () => {
  const src = readFileSync("proxy.ts", "utf8");
  assert.match(src, /isInvestorZone\(pathname\)/);
  assert.match(src, /openInvestorSession\(held\)/);
  assert.match(src, /INVESTOR_LOGIN_PATH/);
  // The investor branch comes before the desk's and returns from inside it.
  assert.ok(src.indexOf("isInvestorZone(pathname)") < src.indexOf("openSession(held)"));
});

// And for the public pages themselves: tests/proxyMatcher.test.ts.
test("the door is skipped only for files at the root, the icons and Next's own", () => {
  const src = readFileSync("proxy.ts", "utf8");
  const pattern = JSON.parse(/matcher: \[\s*("(?:[^"\\]|\\.)*"),?\s*\]/.exec(src)![1]) as string;
  const guarded = (p: string) => new RegExp(`^${pattern}$`).test(p);
  for (const p of ["/desk", "/algos/x.txt", "/management/investors/7.png", "/investor/portal.svg", "/api/proxy/fund/x.txt", "/iconsx/a"]) {
    assert.equal(guarded(p), true, p);
  }
  for (const p of ["/favicon.ico", "/icon.svg", "/apple-touch-icon.png", "/manifest.webmanifest", "/robots.txt", "/icons/icon-192.png", "/_next/static/chunks/a.js"]) {
    assert.equal(guarded(p), false, p);
  }
});

// ── the investor relay's allow-list ─────────────────────────────────────────
test("the investor relay forwards only the documented reads, to /api/investor/*", () => {
  const ok = (segments: string[], search = "") => investorRelayTarget("GET", segments, search);
  assert.deepEqual(ok(["me"]), { ok: true, path: "/api/investor/me" });
  assert.deepEqual(ok(["accounts"]), { ok: true, path: "/api/investor/accounts" });
  assert.deepEqual(ok(["nav"], "?fund_id=alpha-1"), { ok: true, path: "/api/investor/nav?fund_id=alpha-1" });
  assert.deepEqual(ok(["transactions"]), { ok: true, path: "/api/investor/transactions" });
  assert.deepEqual(ok(["statements"]), { ok: true, path: "/api/investor/statements" });
  assert.deepEqual(ok(["statements", "2026-10.pdf"]), { ok: true, path: "/api/investor/statements/2026-10.pdf" });
  assert.deepEqual(ok(["statements", "2026-Q3.pdf"], "?fund_id=f2"), { ok: true, path: "/api/investor/statements/2026-Q3.pdf?fund_id=f2" });
  assert.deepEqual(ok(["updates"]), { ok: true, path: "/api/investor/updates" });
});

test("everything else is refused: other paths, writes, traversal, odd queries", () => {
  const refused = (method: string, segments: string[], search = "") => {
    const d = investorRelayTarget(method, segments, search);
    assert.equal(d.ok, false, `${method} ${segments.join("/")}${search}`);
    return d.ok ? 0 : d.status;
  };
  for (const s of [["status"], ["fund", "overview"], ["auth", "login"], ["login"], ["logout"], ["activate"], ["activate", "confirm"], ["statements", "2026-13.pdf"],
    ["statements", "2026-10.csv"], ["statements", "x.pdf"], ["me", "extra"], ["accounts", "1", "2"], [], ["proxy"], ["ws"]]) {
    assert.ok([400, 404].includes(refused("GET", s)), s.join("/"));
  }
  for (const s of [["..", "fund", "overview"], ["."], ["me%2F.."], ["statements", "..%2F..%2Fadmin.pdf"], [".me"], ["me/../fund"]]) {
    assert.equal(refused("GET", s), 400, s.join("/"));
  }
  for (const m of ["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]) assert.equal(refused(m, ["me"]), 405, m);
  assert.equal(refused("GET", ["nav"], "?fund_id=a&fund_id=b"), 400);
  assert.equal(refused("GET", ["nav"], "?redirect=https://evil.example"), 400);
  assert.equal(refused("GET", ["nav"], "?fund_id=../x"), 400);
  assert.equal(refused("GET", ["nav"], "?from=yesterday"), 400);
});

test("the desk's relay refuses the partners' endpoints", () => {
  assert.equal(deskRelayRefuses(["investor", "me"]), true);
  assert.equal(deskRelayRefuses(["Investor", "accounts"]), true);
  assert.equal(deskRelayRefuses(["fund", "overview"]), false);
  assert.equal(deskRelayRefuses(["status"]), false);
  const src = readFileSync("app/api/proxy/[...path]/route.ts", "utf8");
  assert.match(src, /deskRelayRefuses\(segments\)/);
  assert.doesNotMatch(src, /investorCookieName|openInvestorSession|investorToken/);
});

test("the investor relay reads only the investor cookie, never the desk's", () => {
  const relay = readFileSync("app/api/investor-proxy/[...path]/route.ts", "utf8");
  assert.match(relay, /investorToken\(\)/);
  assert.doesNotMatch(relay, /sessionToken|sessionCookieName|openSession\(/);
  assert.match(relay, /investorRelayTarget\(/);
  const session = readFileSync("app/api/investor/session/route.ts", "utf8");
  assert.doesNotMatch(session, /setSessionCookie|sessionToken|deviceHeaders|currentDevice/);
  assert.match(session, /sameOrigin\(request\.headers\)/);
  for (const f of ["app/api/investor/session/activate/route.ts", "app/api/investor/session/confirm/route.ts"]) {
    assert.match(readFileSync(f, "utf8"), /sameOrigin\(request\.headers\)/, f);
  }
});

test("a read from another site is refused whatever the cookie says", () => {
  assert.equal(investorFetchAllowed(new Headers({ "sec-fetch-site": "same-origin" })), true);
  assert.equal(investorFetchAllowed(new Headers({ "sec-fetch-site": "none" })), true);
  assert.equal(investorFetchAllowed(new Headers()), true);
  assert.equal(investorFetchAllowed(new Headers({ "sec-fetch-site": "cross-site" })), false);
  assert.equal(investorFetchAllowed(new Headers({ "sec-fetch-site": "same-site" })), false);
});

// ── cookie separation ───────────────────────────────────────────────────────
test("the investor cookie is its own: own name, SameSite=Strict, httpOnly, browser-session", () => {
  assert.notEqual(investorCookieName(), sessionCookieName());
  const o = investorCookieOptions() as Record<string, unknown>;
  assert.equal(o.httpOnly, true);
  assert.equal(o.sameSite, "strict");
  assert.equal(o.path, "/");
  assert.equal("maxAge" in o, false, "no Max-Age: forgotten when the browser closes");
});

test("a partner cookie never opens the desk, and a desk cookie never opens the portal", () =>
  withSecret("s".repeat(48), async () => {
    const partner = await sealInvestorSession(PARTNER, 3600, NOW);
    const desk = await sealSession(DESK, 3600, NOW);
    assert.equal(await openInvestorSession(partner, NOW + 1000), PARTNER);
    assert.equal(await openSession(desk, NOW + 1000), DESK);
    assert.equal(await openSession(partner, NOW + 1000), null, "investor cookie at the desk's door");
    assert.equal(await openInvestorSession(desk, NOW + 1000), null, "desk cookie at the investor's door");
    assert.equal(await openInvestorSession(PARTNER, NOW), null, "a bare token is never a partner session");
  }));

test("a partner session is sealed for 30 minutes at most, whatever the server granted", () =>
  withSecret("s".repeat(48), async () => {
    assert.equal(INVESTOR_SESSION_CAP_SEC, 1800);
    const long = await sealInvestorSession(PARTNER, 12 * 3600, NOW);
    assert.equal(await openInvestorSession(long, NOW + 1799 * 1000), PARTNER);
    assert.equal(await openInvestorSession(long, NOW + 1801 * 1000), null);
    const short = await sealInvestorSession(PARTNER, 600, NOW);
    assert.equal(await openInvestorSession(short, NOW + 601 * 1000), null);
  }));

test("without a sealing secret there is no partner session at all", () =>
  withSecret(undefined, async () => {
    await assert.rejects(() => sealInvestorSession(PARTNER, 600, NOW));
    assert.equal(await openInvestorSession(PARTNER, NOW), null);
    // and a partner's bare token is never taken as a desk session either
    assert.equal(await openSession(PARTNER, NOW), null);
    assert.equal(await openSession(DESK, NOW), DESK);
  }));

test("only a partner token is ever put in the investor cookie", () => {
  assert.equal(isPartnerToken(PARTNER, {}), true);
  assert.equal(isPartnerToken(PARTNER, { scope: "investor" }), true);
  assert.equal(isPartnerToken("opaque-token-value", {}), true);
  assert.equal(isPartnerToken(DESK, {}), false);
  assert.equal(isPartnerToken(jwt({ scope: "operator" }), {}), false);
  assert.equal(isPartnerToken(PARTNER, { scope: "owner" }), false);
  assert.equal(isPartnerToken("", {}), false);
});

// ── sign-out rules ──────────────────────────────────────────────────────────
test("a partner is signed out in a new tab, after 30 s hidden, and 30 minutes after sign-in", () => {
  const t = NOW;
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: null, signedInAt: t, now: t + 60_000 }), false);
  assert.equal(investorShouldSignOut({ tabMarked: false, hiddenAt: null, signedInAt: t, now: t }), true, "new tab");
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: null, signedInAt: null, now: t }), true, "no sign-in time");
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: t, signedInAt: t, now: t + INVESTOR_AWAY_LIMIT_MS - 1 }), false);
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: t, signedInAt: t, now: t + INVESTOR_AWAY_LIMIT_MS }), true, "hidden 30 s");
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: null, signedInAt: t, now: t + INVESTOR_SESSION_CAP_MS }), true, "30-minute cap");
  assert.equal(investorShouldSignOut({ tabMarked: true, hiddenAt: null, signedInAt: t + 10 * 60_000, now: t }), true, "a sign-in time in the future");
  assert.equal(investorTimeLeft(t, t + 60_000), INVESTOR_SESSION_CAP_MS - 60_000);
  assert.equal(investorTimeLeft(t, t + INVESTOR_SESSION_CAP_MS + 5), 0);
  assert.equal(clockLeft(29 * 60_000 + 5_000), "29:05");
  assert.equal(clockLeft(0), "0:00");
});

// ── activation and sign-in rules ────────────────────────────────────────────
test("invite codes: pasted with spaces is fine, anything else is refused", () => {
  assert.equal(normalizeInviteCode(" K7QF-29XM\nPL3D "), "K7QF-29XMPL3D");
  assert.equal(validInviteCode("K7QF-29XM-PL3D"), true);
  assert.equal(validInviteCode("Zx_81kq-Lm"), true);
  for (const bad of ["", "abc", "-----", "K7QF 29XM", "<script>", "a".repeat(65), "ab/cd/ef"]) assert.equal(validInviteCode(bad), false, bad);
});

test("usernames are lower case, 3-32 characters, starting with a letter or digit", () => {
  assert.equal(normalizeUsername("  Arjun.Mehta "), "arjun.mehta");
  for (const ok of ["arjun", "a.m_e-1", "007", "x".repeat(32)]) assert.equal(validUsername(ok), true, ok);
  for (const bad of ["ab", ".arjun", "-x1", "arjun mehta", "ärjun", "x".repeat(33), "Arjun"]) assert.equal(validUsername(bad), false, bad);
});

test("passwords: 12+ characters, not the username, not common, not one character", () => {
  assert.deepEqual(passwordIssues("correct-Horse-battery"), []);
  assert.deepEqual(passwordIssues("a long passphrase of words"), []);
  assert.ok(passwordIssues("Short1!").includes("At least 12 characters"));
  assert.ok(passwordIssues("aaaaaaaaaaaaaa").length > 0);
  assert.ok(passwordIssues("arjun.mehta-2026!", "arjun.mehta").includes("Must not contain your username"));
  assert.ok(passwordIssues("passwordpassword").includes("Too common"));
  assert.ok(passwordIssues("abcdefghijkl").some((i) => /Mix letters/.test(i)));
  assert.ok(passwordIssues(" leading-space-1").length > 0);
  assert.ok(passwordIssues("x".repeat(300)).includes("At most 256 characters"));
});

test("the strength meter rises with length and variety, and never praises a refused password", () => {
  const weak = passwordStrength("Password1234");
  const strong = passwordStrength("tidal-Ledger-91-quietly");
  assert.ok(strong.score >= 3, `strong scored ${strong.score}`);
  assert.ok(weak.score <= 1, `weak scored ${weak.score}`);
  assert.ok(passwordStrength("qwertyuiop12").score <= 1);
  assert.equal(passwordStrength("").score, 0);
  assert.ok(passwordStrength("arjun-ledger-2026-tidal", "arjun").score <= 1);
});

test("six-digit codes", () => {
  assert.equal(normalizeTotp("123 456"), "123456");
  assert.equal(normalizeTotp("123-456"), "123456");
  assert.equal(validTotp("123456"), true);
  for (const bad of ["12345", "1234567", "12345a", ""]) assert.equal(validTotp(bad), false, bad);
});

test("the enrolment link: its secret for typing in, and nothing that is not a TOTP link", () => {
  const parsed = parseOtpauth("otpauth://totp/Meridian%20Capital:arjun?secret=JBSWY3DPEHPK3PXP&issuer=Meridian%20Capital");
  assert.deepEqual(parsed, { secret: "JBSWY3DPEHPK3PXP", issuer: "Meridian Capital", account: "arjun" });
  assert.equal(groupSecret("JBSWY3DPEHPK3PXP"), "JBSW Y3DP EHPK 3PXP");
  assert.equal(parseOtpauth("otpauth://hotp/x?secret=JBSWY3DPEHPK3PXP"), null);
  assert.equal(parseOtpauth("https://evil.example/?secret=JBSWY3DPEHPK3PXP"), null);
  assert.equal(parseOtpauth("otpauth://totp/x?secret=not-base32!"), null);
  assert.equal(parseOtpauth("nonsense"), null);
});

test("refusals are told in plain words, never which field was wrong", () => {
  assert.equal(partnerDetail("login", 404, "Not Found"), NOT_OPEN);
  assert.match(partnerDetail("login", 401, "invalid password"), /username, password and the current code/);
  assert.match(partnerDetail("login", 401, "invalid totp"), /username, password and the current code/);
  assert.match(partnerDetail("activate", 410, "expired"), /72 hours/);
  assert.match(partnerDetail("activate", 409, "username taken"), /username is taken/);
  assert.match(partnerDetail("confirm", 400, "bad code"), /did not match/);
  assert.match(partnerDetail("login", 429, ""), /wait/);
  assert.doesNotMatch(partnerDetail("login", 403, "forbidden"), /relay|secret|MERIDIAN/i);
});

test("the backend's activation refusals are passed on in plain words", () => {
  assert.match(partnerDetail("activate", 400, "this invite code is not valid — ask for a new one"), /invite code is not valid/);
  assert.equal(partnerDetail("activate", 400, "this username is taken — choose another"), "That username is taken. Please choose another.");
  assert.equal(partnerDetail("activate", 400, "the password must be at least 12 characters"), "The password must be at least 12 characters.");
  assert.equal(partnerDetail("activate", 400, "the username is 3-32 letters, digits, '.', '_' or '-'"), "The username is 3-32 letters, digits, '.', '_' or '-'.");
  assert.match(partnerDetail("confirm", 400, "that authenticator code is not right — check the time on your phone and try again"), /did not match/);
  assert.match(partnerDetail("confirm", 400, "this invite code is not valid — ask for a new one"), /invite code is not valid/);
  assert.match(partnerDetail("login", 401, "invalid username, password or authenticator code"), /username, password and the current code/);
});
