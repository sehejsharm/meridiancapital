/** The early signs of trouble (lib/earlySigns.ts): what is said, in which order, and what presenting hides. */
import { test } from "node:test";
import assert from "node:assert/strict";

import { inOrder, overall, signText, signTone, type EarlySign, type SignState } from "../lib/earlySigns.ts";
import { MASK, setPresenting } from "../lib/presentation.ts";

const sign = (id: string, state: SignState, level: "warn" | "critical" = "warn"): EarlySign => ({
  id, title: id, state, now: "3 trades, −₹100 each", rule: "", do: "", level, private: false,
});

test("the signs that are on come first, each part in the register's order", () => {
  const got = inOrder([sign("edge", "early"), sign("quiet", "on"), sign("mismatch", "clear"), sign("own", "on")]);
  assert.deepEqual(got.map((s) => s.id), ["quiet", "own", "edge", "mismatch"]);
});

test("a sign that could not be read is never shown as clear", () => {
  assert.equal(signTone(sign("quiet", "unknown")), "neutral");
  assert.deepEqual(overall([sign("quiet", "unknown"), sign("own", "clear")]), { text: "none on, 1 not known", tone: "neutral" });
  assert.deepEqual(overall([sign("edge", "early"), sign("own", "clear")]), { text: "none on", tone: "good" });
});

test("a critical sign colours the whole card", () => {
  assert.equal(signTone(sign("mismatch", "on", "critical")), "critical");
  assert.deepEqual(overall([sign("quiet", "on"), sign("mismatch", "on", "critical")]), { text: "2 on", tone: "critical" });
  assert.deepEqual(overall([sign("quiet", "on"), sign("mismatch", "clear", "critical")]), { text: "1 on", tone: "warning" });
});

test("an amount is never split from its sign over two lines", () => {
  assert.equal(signText({ now: "31 trades: +₹8,412; 4 by hand: −₹90", private: true }), "31 trades: +\u2060₹8,412; 4 by hand: −\u2060₹90");
});

test("presenting hides rupee amounts, and results and sizes altogether", () => {
  setPresenting(true);
  try {
    assert.equal(signText({ now: "₹1.20 a unit worse", private: false }), `${MASK} a unit worse`);
    assert.equal(signText({ now: "21.4% below it on 22 Dec", private: true }), MASK);
  } finally {
    setPresenting(false);
  }
  assert.equal(signText({ now: "21.4% below it on 22 Dec", private: true }), "21.4% below it on 22 Dec");
});
