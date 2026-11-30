/**
 * The public entrance and sign-in: which paths need a session, the relay
 * mismatch message, the picked-algorithm cookie, and the activity log shapes.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { ALGO_COOKIE, algoCookieString, chooseAlgo, readAlgoCookie, validAlgoId } from "../lib/algoSelection.ts";
import { auditBullets, auditQuery, auditTime, normalizeAuditPage } from "../lib/audit.ts";
import { isPublicPath } from "../lib/publicPaths.ts";
import { RELAY_MISMATCH_MESSAGE, signInDetail } from "../lib/relayError.ts";

test("the welcome, the investor page and sign-in are public", () => {
  for (const p of ["/", "/investor", "/login", "/api/session", "/api/session/passkey", "/api/session/claim", "/offline", "/sw.js"]) {
    assert.equal(isPublicPath(p), true, p);
  }
});

test("the desk, the picker, admin and the relay need a session", () => {
  for (const p of ["/desk", "/operator", "/admin", "/controls", "/trades", "/algos", "/api/proxy/status", "/investor/x", "/loginx", "//desk"]) {
    assert.equal(isPublicPath(p), false, p);
  }
});

test("a 403 'forbidden' from the control plane reads as the relay secret mismatch", () => {
  assert.equal(signInDetail(403, "forbidden"), RELAY_MISMATCH_MESSAGE);
  assert.equal(signInDetail(403, "Forbidden "), RELAY_MISMATCH_MESSAGE);
  assert.match(RELAY_MISMATCH_MESSAGE, /Dashboard says forbidden/);
  assert.doesNotMatch(RELAY_MISMATCH_MESSAGE, /MERIDIAN_|secret/i);
});

test("other refusals keep their own words", () => {
  assert.equal(signInDetail(403, "device not approved"), "device not approved");
  assert.equal(signInDetail(401, "invalid password"), "That operator name or password is not right.");
  assert.equal(signInDetail(401, "operator disabled"), "operator disabled");
  assert.equal(signInDetail(500, undefined), "sign-in failed");
  assert.equal(signInDetail(500, undefined, "Face ID was refused"), "Face ID was refused");
});

test("the algorithm cookie round-trips and refuses anything that is not an id", () => {
  const set = algoCookieString("ganesh-kavach", true);
  assert.match(set, /^meridian_algo=ganesh-kavach; Path=\/; Max-Age=\d+; SameSite=Strict; Secure$/);
  assert.doesNotMatch(algoCookieString("og", false), /Secure/);
  assert.equal(readAlgoCookie(`theme=dark; ${ALGO_COOKIE}=ganesh-kavach; x=1`), "ganesh-kavach");
  assert.equal(readAlgoCookie("theme=dark"), null);
  assert.equal(readAlgoCookie(`${ALGO_COOKIE}=%3Cscript%3E`), null);
  assert.equal(readAlgoCookie(`${ALGO_COOKIE}=%E0%A4%A`), null);
  assert.equal(validAlgoId("a b"), false);
  assert.throws(() => algoCookieString("../x", true));
});

test("choosing: the picked one if it still exists, the only one automatically, else none", () => {
  const two = [{ id: "og" }, { id: "kavach" }];
  assert.deepEqual(chooseAlgo(two, "kavach"), { id: "kavach", auto: false });
  assert.deepEqual(chooseAlgo(two, "removed"), { id: null, auto: false });
  assert.deepEqual(chooseAlgo(two, null), { id: null, auto: false });
  assert.deepEqual(chooseAlgo([{ id: "og" }], null), { id: "og", auto: true });
  assert.deepEqual(chooseAlgo([{ id: "og" }], "og"), { id: "og", auto: false });
  assert.deepEqual(chooseAlgo([], null), { id: null, auto: false });
});

test("an algorithm update's activity entry renders as its change bullets", () => {
  assert.deepEqual(auditBullets({ action: "algo.updated", detail: "v3 → v4 • STOP_PCT 0.2 → 0.25 • new file" }), [
    "v3 → v4",
    "STOP_PCT 0.2 → 0.25",
    "new file",
  ]);
  assert.equal(auditBullets({ action: "auth.login", detail: "a • b" }), null);
  assert.equal(auditBullets({ action: "algo.updated", detail: null }), null);
});

test("the activity log reads the new paged shape and the old one", () => {
  assert.equal(auditQuery({ actor: "arjun", algo_id: "og" }, 50, 120), "/audit?limit=50&actor=arjun&algo_id=og&before_id=120");
  assert.equal(auditQuery({}, 50), "/audit?limit=50");
  const fresh = normalizeAuditPage({ rows: [{ id: 9, ts: "2026-11-30T10:12:05", actor: "owner", action: "algo.start", detail: "paper", ip: null, algo_id: "og" }], next_before_id: 9 });
  assert.equal(fresh.rows[0].algo_id, "og");
  assert.equal(fresh.next_before_id, 9);
  const old = normalizeAuditPage({ entries: [{ id: 3, ts: "2026-11-30T09:00:00+05:30", actor: "operator", action: "login", detail: "", ip: "1.2.3.4" }] });
  assert.equal(old.rows.length, 1);
  assert.equal(old.rows[0].algo_id, null);
  assert.equal(old.next_before_id, null);
  assert.equal(auditTime("2026-11-30T09:00:00+05:30"), "30 Nov 2026, 09:00:00");
});

test("the welcome page's Operator door always asks for the password", async () => {
  const { readFileSync } = await import("node:fs");
  const page = readFileSync(new URL("../app/page.tsx", import.meta.url), "utf8");
  assert.match(page, /href="\/login\?next=\/operator"/);
  assert.doesNotMatch(page, /href="\/operator"/);
});

test("Management goes through the operator sign-in and is never public", async () => {
  const { readFileSync } = await import("node:fs");
  const page = readFileSync(new URL("../app/page.tsx", import.meta.url), "utf8");
  assert.match(page, /href="\/login\?next=\/management"/);
  assert.equal(isPublicPath("/management"), false);
});
