/**
 * Chart labels do not sit on top of each other: no lightweight-charts series draws an in-pane title
 * (its box sat on the last-price tag and covered the SELL label beside it), and the trade chart
 * leaves room either side of the readings for the BUY/SELL labels.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const CHARTS = ["components/TradePathChart.tsx", "components/MarkedChart.tsx", "components/NiftyChart.tsx"];

test("no series title is drawn inside a chart pane", () => {
  for (const p of CHARTS) assert.doesNotMatch(readFileSync(p, "utf8"), /\btitle: "/, p);
});

test("the trade chart has no price lines across its labels and pads both ends", () => {
  const s = readFileSync("components/TradePathChart.tsx", "utf8");
  assert.equal((s.match(/priceLineVisible: false/g) ?? []).length, 2);
  assert.match(s, /setVisibleLogicalRange\(\{ from: -pad, to: n - 1 \+ pad \}\)/);
});
