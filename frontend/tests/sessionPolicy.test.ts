import assert from "node:assert/strict";
import { test } from "node:test";

import { dayOneFees, onboardingProgress, readMe } from "../lib/investor/data.ts";
import { CODE_ALPHABET, normalizeRecoveryCode, normalizeSecondFactor, validSecondFactor } from "../lib/investor/validate.ts";
import { IDLE_LIMIT_MS, SESSION_CAP_MS, WARN_BEFORE_MS, mmss, sessionWarning, withoutSecrets } from "../lib/sessionPolicy.ts";

const T0 = 1_800_000_000_000;

test("one policy: warn two minutes before the idle limit, renewable", () => {
  assert.deepEqual(sessionWarning(T0, T0, T0 + 60_000), { kind: "none" });
  const w = sessionWarning(T0, T0, T0 + IDLE_LIMIT_MS - WARN_BEFORE_MS + 1000);
  assert.equal(w.kind, "idle");
  assert.ok(w.kind === "idle" && w.canRenew && w.msLeft === WARN_BEFORE_MS - 1000);
  assert.deepEqual(sessionWarning(T0, T0, T0 + IDLE_LIMIT_MS), { kind: "expired", reason: "idle" });
});

test("the 30-minute cap warns too, and renewing cannot move it", () => {
  const lastActive = T0 + SESSION_CAP_MS - 60_000;
  const w = sessionWarning(T0, lastActive, T0 + SESSION_CAP_MS - 90_000);
  assert.equal(w.kind, "cap");
  assert.ok(w.kind === "cap" && !w.canRenew);
  assert.deepEqual(sessionWarning(T0, lastActive, T0 + SESSION_CAP_MS), { kind: "expired", reason: "cap" });
  // Unknown sign-in time (an older tab): only the idle clock.
  assert.deepEqual(sessionWarning(null, T0, T0 + 60_000), { kind: "none" });
  assert.equal(mmss(119_001), "2:00");
});

test("drafts never keep a secret", () => {
  assert.deepEqual(withoutSecrets({ amount: "5000", note: "x", password: "p", totp: "123456", invite_code: "MC-…" }), { amount: "5000", note: "x" });
});

test("the Documents card counts the real checklist and never says complete without it", () => {
  const me = readMe({ name: "P", onboarding: [
    { key: "eligibility", label: "Eligibility", plain: "We confirm you are eligible", status: "done" },
    { key: "pan", label: "PAN", plain: "A copy of your PAN card", status: "pending" },
    { key: "side_letter", label: "Side letter", plain: "A side letter, if one was agreed", status: "na" },
  ] });
  const p = onboardingProgress(me.checklist);
  assert.equal(p.settled, 2);
  assert.equal(p.total, 3);
  assert.equal(p.complete, false);
  assert.deepEqual(p.pending.map((c) => c.plain), ["A copy of your PAN card"]);
  assert.equal(onboardingProgress([]).complete, false, "no checklist is never 'complete'");
  const active = readMe({ name: "P", status: "active" });
  assert.equal(onboardingProgress(active.checklist).complete, false, "status alone never makes it complete");
});

test("codes avoid 0/O/1/I/L; recovery codes are a second factor at sign-in", () => {
  for (const c of "0O1IL") assert.ok(!CODE_ALPHABET.includes(c));
  assert.equal(normalizeRecoveryCode("abcd efgh"), "ABCD-EFGH");
  assert.equal(normalizeRecoveryCode("ABCD-EFG0"), null);
  assert.equal(normalizeSecondFactor("123 456"), "123456");
  assert.equal(normalizeSecondFactor("wxyz-2345"), "WXYZ-2345");
  assert.ok(validSecondFactor("123456") && validSecondFactor("WXYZ-2345") && !validSecondFactor("WXYZ-234"));
});

test("day one: fees are a single day's accrual, never presented as fees paid", () => {
  assert.equal(dayOneFees(1, 16.44, 0).dayOne, true);
  assert.match(dayOneFees(1, 16.44, 0).note ?? "", /one day's accrual/);
  assert.match(dayOneFees(0, 0, 0).note ?? "", /no fees have been charged/);
  assert.deepEqual(dayOneFees(30, 500, 0), { dayOne: false, note: null });
});
