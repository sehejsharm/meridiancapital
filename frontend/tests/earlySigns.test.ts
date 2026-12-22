import assert from "node:assert/strict";
import { test } from "node:test";

import { closerLine, signsHeadline, type Sign } from "../lib/earlySigns.ts";

const sign = (state: Sign["state"]): Sign => ({ key: state, label: state, value: null, state, text: "" });

test("the headline counts only the signs that are showing", () => {
  assert.equal(signsHeadline([sign("ok"), sign("waiting")]), "none showing");
  assert.equal(signsHeadline([sign("watch"), sign("ok"), sign("watch")]), "2 showing");
});

test("a group of trades is one plain line", () => {
  assert.equal(closerLine({ trades: 0, net: 0, win_rate: null, profit_factor: null, average_per_lot: null }), "no trades yet");
  assert.equal(
    closerLine({ trades: 3, net: 800, win_rate: 0.6667, profit_factor: 2.3333, average_per_lot: 200 }),
    "3 trades · 67% won · profit factor 2.33 · +₹200.00 a trade per lot",
  );
  // No losing trade: no profit factor to give.
  assert.equal(
    closerLine({ trades: 1, net: 50, win_rate: 1, profit_factor: null, average_per_lot: 50 }),
    "1 trade · 100% won · +₹50.00 a trade per lot",
  );
});
