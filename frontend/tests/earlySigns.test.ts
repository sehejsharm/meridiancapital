import assert from "node:assert/strict";
import { test } from "node:test";

import { closerLine, signText, signsHeadline, type Sign } from "../lib/earlySigns.ts";
import { MASK, setPresenting } from "../lib/presentation.ts";

const sign = (state: Sign["state"]): Sign => ({ key: state, label: state, value: null, state, text: "" });

test("the headline counts only the signs that are showing", () => {
  assert.equal(signsHeadline([sign("ok"), sign("waiting")]), "none showing");
  assert.equal(signsHeadline([sign("watch"), sign("ok"), sign("watch")]), "2 showing");
});

test("a group of trades is one plain line", () => {
  assert.equal(closerLine({ trades: 0, net: 0, win_rate: null, profit_factor: null, average_per_lot: null }), "no trades yet");
  assert.equal(
    closerLine({ trades: 3, net: 800, win_rate: 0.6667, profit_factor: 2.3333, average_per_lot: 200 }),
    "3 trades · 67% won · profit factor 2.33 · +\u2060₹200.00 a trade per lot",
  );
  // No losing trade: no profit factor to give.
  assert.equal(
    closerLine({ trades: 1, net: 50, win_rate: 1, profit_factor: null, average_per_lot: 50 }),
    "1 trade · 100% won · +\u2060₹50.00 a trade per lot",
  );
});

test("a sign never parts from its amount at the end of a line", () => {
  assert.equal(signText("trades average Rs -45 a lot. The sign is Rs 1 worse."), "trades average −\u2060₹45 a lot. The sign is ₹1 worse.");
  assert.equal(signText("Rs 0.12 a unit"), "₹0.12 a unit");
});

test("the amounts are hidden while the desk is shown to someone", () => {
  setPresenting(true);
  try {
    assert.equal(signText("The 31 trades the program closed itself come to Rs -8,412 in all."),
      `The 31 trades the program closed itself come to ${MASK} in all.`);
  } finally {
    setPresenting(false);
  }
});
