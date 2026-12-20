import assert from "node:assert/strict";
import { test } from "node:test";

import { SLIP_GROUPS, SLIP_LABEL, ageText, contractName, groupLine, perUnit, type SlipGroup } from "../lib/slippage.ts";

const group = (over: Partial<SlipGroup> = {}): SlipGroup => ({
  fills: 2, average_per_unit: -0.41, worst_per_unit: -0.62, best_per_unit: -0.2, total_rupees: -93.6,
  average_rupees: -46.8, over_limit: 1, median_age_sec: 2.15, ...over,
});

test("per unit: the desk's sign, to the paisa", () => {
  assert.equal(perUnit(-0.62), "−₹0.62 a unit");
  assert.equal(perUnit(0.1), "+₹0.10 a unit");
  assert.equal(perUnit(0), "₹0.00 a unit");
  assert.equal(perUnit(null), "—");
});

test("a group in one line: count, worst, and the fills past the ceiling", () => {
  assert.equal(groupLine(group(), 0.5), "2 fills · worst −₹0.62 a unit · 1 worse than ₹0.50");
  assert.equal(groupLine(group({ fills: 1, over_limit: 0, worst_per_unit: -0.05 }), 0.5),
    "1 fill · worst −₹0.05 a unit · none worse than ₹0.50");
  assert.equal(groupLine(group({ fills: 0 }), 0.5), "None measured yet");
});

test("the contract: the symbol, else strike and side (an entry of a program before v22)", () => {
  assert.equal(contractName({ tsym: "NIFTY22DEC2625550CE", strike: null, side: "CE" }), "NIFTY22DEC2625550CE");
  assert.equal(contractName({ tsym: null, strike: 25600, side: "CE" }), "25600 CE");
  assert.equal(contractName({ tsym: null, strike: null, side: null }), "—");
});

test("the three kinds of fill, in order, each with a label", () => {
  assert.deepEqual(SLIP_GROUPS.map((g) => g.key), ["entry", "bot", "exchange"]);
  assert.equal(SLIP_LABEL.bot, "Program's sell");
  assert.equal(ageText(2.4), "2.4 s after the price was read");
  assert.equal(ageText(null), null);
});
