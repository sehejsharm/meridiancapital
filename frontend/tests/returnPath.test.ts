/**
 * Back to the same page after signing in again (lib/returnPath.ts): only an allow-listed path of
 * this site is ever followed, per audience.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { allowedReturn, signInUrl } from "../lib/returnPath.ts";
import { IDLE_LIMIT_MS, SESSION_CAP_MS, WARN_BEFORE_MS, sessionWarning, warningAnnouncement } from "../lib/sessionPolicy.ts";

test("desk pages and mission control come back, with their query", () => {
  assert.equal(allowedReturn("/trades/123", "desk"), "/trades/123");
  assert.equal(allowedReturn("/journal?from=2026-11-01&to=2026-11-30", "desk"), "/journal?from=2026-11-01&to=2026-11-30");
  assert.equal(allowedReturn("/management/investors/inv_7", "desk"), "/management/investors/inv_7");
  assert.equal(allowedReturn("/desk", "desk"), "/desk");
});

test("anything else is dropped: other sites, sign-in pages, APIs, unknown paths, the partners' side", () => {
  for (const bad of [
    "//evil.example/desk",
    "https://evil.example/desk",
    "/\\evil.example",
    "/%2F%2Fevil.example",
    "javascript:alert(1)",
    "/login",
    "/login?next=/desk",
    "/api/proxy/status",
    "/investor/portal",
    "/deskx",
    "/",
    "",
    null,
    undefined,
    "/desk\u0000",
    `/desk/${"a".repeat(3000)}`,
  ]) {
    assert.equal(allowedReturn(bad as string | null | undefined, "desk"), null, String(bad));
  }
});

test("the partners' sign-in returns only to the portal, keeping a section anchor and nothing else", () => {
  assert.equal(allowedReturn("/investor/portal", "investor"), "/investor/portal");
  assert.equal(allowedReturn("/investor/portal#statements", "investor"), "/investor/portal#statements");
  assert.equal(allowedReturn("/investor/portal?x=1#bad\"><", "investor"), "/investor/portal");
  assert.equal(allowedReturn("/desk", "investor"), null);
  assert.equal(allowedReturn("/investor/login", "investor"), null);
  assert.equal(allowedReturn("//evil.example/investor/portal", "investor"), null);
});

test("sign-in URLs carry an encoded, allowed next and the arrival reason", () => {
  assert.equal(signInUrl("desk", "/trades/9?x=1"), "/login?next=%2Ftrades%2F9%3Fx%3D1");
  assert.equal(signInUrl("desk", "/login"), "/login");
  assert.equal(signInUrl("investor", "/investor/portal#fees", { expired: "1" }), "/investor/login?expired=1&next=%2Finvestor%2Fportal%23fees");
  assert.equal(signInUrl("investor", "/elsewhere", { away: "1" }), "/investor/login?away=1");
});

test("the cap and idle limits are unchanged, and the warning comes two minutes before", () => {
  assert.equal(SESSION_CAP_MS, 30 * 60_000);
  assert.equal(IDLE_LIMIT_MS, 5 * 60_000);
  assert.equal(WARN_BEFORE_MS, 2 * 60_000);
  const t0 = 1_000_000;
  const cap = sessionWarning(t0, t0 + SESSION_CAP_MS - 60_000, t0 + SESSION_CAP_MS - 60_000);
  assert.equal(cap.kind, "cap");
  // the cap cannot be renewed: "Sign in again", never "Stay signed in"
  assert.equal(cap.kind === "cap" && cap.canRenew, false);
});

test("a screen reader hears the warning once: the announcement does not change as the clock ticks", () => {
  const t0 = 1_000_000;
  const a = sessionWarning(t0, t0, t0 + IDLE_LIMIT_MS - 110_000);
  const b = sessionWarning(t0, t0, t0 + IDLE_LIMIT_MS - 50_000);
  assert.equal(a.kind, "idle");
  assert.notEqual(a.kind === "idle" && a.msLeft, b.kind === "idle" && b.msLeft);
  assert.equal(warningAnnouncement(a), warningAnnouncement(b));
  assert.match(warningAnnouncement(a), /Stay signed in/);
  assert.equal(warningAnnouncement({ kind: "none" }), "");
});

test("wired: every signed-in shell warns; expiry and away sign-outs return; sign-in pages use the allow-list", () => {
  const desk = readFileSync("components/AppShell.tsx", "utf8");
  assert.match(desk, /<SessionTimeout [^>]*watchIdle=\{false\}/);
  assert.match(desk, /signOut\(\{ returnHere: true \}\)/);
  const entry = readFileSync("components/EntryShell.tsx", "utf8");
  assert.match(entry, /<SessionTimeout [^>]*watchIdle=\{management\}/);
  assert.match(readFileSync("components/investor/PortalShell.tsx", "utf8"), /<SessionTimeout /);
  assert.match(readFileSync("components/SessionGuard.tsx", "utf8"), /signOut\(\{ returnHere: true \}\)/);
  assert.match(readFileSync("app/login/page.tsx", "utf8"), /allowedReturn\(params\.get\("next"\), "desk"\)/);
  assert.match(readFileSync("components/investor/LoginForm.tsx", "utf8"), /allowedReturn\(params\.get\("next"\), "investor"\)/);
  // the warning never takes focus and never reads the countdown out every second
  const warn = readFileSync("components/SessionTimeout.tsx", "utf8");
  assert.doesNotMatch(warn, /\.focus\(\)|autoFocus|role="alertdialog"/);
  assert.doesNotMatch(warn, /<section[^>]*aria-live/);
});
