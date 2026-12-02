/**
 * Mission control's figures never truncate (lib/format.ts moneyLadder, components/FitMoney.tsx): a
 * cell shows the most exact form of a rupee figure that fits, stepping to lakhs and crores.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { moneyLadder } from "../lib/format.ts";
import { MASK, setPresenting } from "../lib/presentation.ts";

test("lakhs: exact, whole rupees, then two, one and no decimals of a lakh", () => {
  const l = moneyLadder(9991325.5);
  assert.equal(l[0], "₹99,91,325.50");
  assert.equal(l[1], "₹99,91,326");
  assert.equal(l[2], "₹99.91 L");
  assert.equal(l[3], "₹99.9 L");
  // 99.91 lakh rounds to 100 lakh with no decimals: that is written in crores.
  assert.equal(l[4], "₹1 Cr");
});

test("crores, with Indian grouping above a thousand crore", () => {
  assert.deepEqual(moneyLadder(123456789), ["₹12,34,56,789.00", "₹12.35 Cr", "₹12.3 Cr", "₹12 Cr"]);
  assert.equal(moneyLadder(123456789012).at(-1), "₹12,346 Cr");
});

test("a figure that rounds to 100 lakh is a crore figure, never '₹100.00 L'", () => {
  const l = moneyLadder(9999999.6);
  assert.ok(!l.some((s) => s.includes("100.00 L")), l.join(" | "));
  assert.ok(l.includes("₹1.00 Cr"), l.join(" | "));
});

test("below a lakh only the paise go; whole figures have one form", () => {
  assert.deepEqual(moneyLadder(99913.4), ["₹99,913.40", "₹99,913"]);
  assert.deepEqual(moneyLadder(500), ["₹500.00"]);
});

test("signs: a true minus, a plus only when asked", () => {
  assert.deepEqual(moneyLadder(-2500000), ["−₹25,00,000.00", "−₹25.00 L", "−₹25.0 L", "−₹25 L"]);
  assert.deepEqual(moneyLadder(2500000, true).slice(0, 2), ["+₹25,00,000.00", "+₹25.00 L"]);
  assert.deepEqual(moneyLadder(0, true), ["₹0.00"]);
});

test("missing and masked", () => {
  assert.deepEqual(moneyLadder(null), ["—"]);
  assert.deepEqual(moneyLadder(Number.NaN), ["—"]);
  setPresenting(true);
  try {
    assert.deepEqual(moneyLadder(9991325.5), [MASK]);
  } finally {
    setPresenting(false);
  }
});

test("the capital panel and the hero figure use the fitting form, never truncate", () => {
  const charts = readFileSync("components/management/charts.tsx", "utf8");
  const meter = charts.slice(charts.indexOf("export function CapitalMeter"), charts.indexOf("export function FeeBar"));
  assert.doesNotMatch(meter, /truncate text-sm font-semibold tabular-nums/);
  assert.equal((meter.match(/<FitMoney /g) ?? []).length, 3);
  const overview = readFileSync("components/management/overview.tsx", "utf8");
  assert.match(overview, /<RollMoney value=\{f\.aum\} fit \/>/);
  assert.doesNotMatch(overview, /truncate[^"]*tabular-nums[^"]*"[^>]*>\{(signed)?[mM]oney\(/);
});
