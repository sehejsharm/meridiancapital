/** Presentation mode masks every money, P&L and size figure at the formatter (lib/format.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { dayLabel, istTime, money, percent, points, qty, signedMoney, signedPercent } from "../lib/format.ts";
import { formatParam } from "../lib/programConfig.ts";
import { MASK, maskMoneyText, presenting, sensitive, setPresenting } from "../lib/presentation.ts";

function presentingWhile(run: () => void): void {
  setPresenting(true);
  try {
    run();
  } finally {
    setPresenting(false);
  }
}

test("off by default: figures read as before", () => {
  assert.equal(presenting(), false);
  assert.equal(money(1234.5), "₹1,234.50");
  assert.equal(signedMoney(-80), "−₹80.00");
  assert.equal(signedPercent(0.125), "+12.5%");
  assert.equal(qty(75), "75");
  assert.equal(sensitive("Main account"), "Main account");
  assert.equal(maskMoneyText("Exit at ₹212.40, net +₹1,234.50"), "Exit at ₹212.40, net +₹1,234.50");
});

test("presenting: money, signed money, P&L percentages and sizes are masked", () => {
  presentingWhile(() => {
    assert.equal(money(1234.5), MASK);
    assert.equal(money(1234.5, true), MASK);
    assert.equal(signedMoney(3847.64), MASK);
    assert.equal(signedMoney(-80), MASK);
    assert.equal(signedMoney(0), MASK);
    assert.equal(signedPercent(0.125), MASK);
    assert.equal(qty(75), MASK);
    assert.equal(sensitive("Main account"), MASK);
    assert.equal(formatParam("money", 50000), MASK);
  });
});

test("presenting: a missing figure still reads as missing, not as hidden", () => {
  presentingWhile(() => {
    assert.equal(money(null), "—");
    assert.equal(signedMoney(undefined), "—");
    assert.equal(qty(null), "—");
  });
});

test("presenting: what reveals nothing stays — NIFTY, times, dates, plain ratios", () => {
  presentingWhile(() => {
    assert.equal(points(24512.35), "24,512.4");
    assert.equal(istTime("2026-11-06T12:14:05"), "12:14:05");
    assert.equal(dayLabel("2026-11-06"), "06 Nov 2026");
    assert.equal(percent(0.6), "60.0%");
    assert.equal(formatParam("pct", 0.25), "25%");
  });
});

test("presenting: rupee amounts written into engine text are masked, the words kept", () => {
  presentingWhile(() => {
    assert.equal(
      maskMoneyText("SELL NIFTY 24500 CE, net +₹1,234.50 after ₹42.10 charges"),
      `SELL NIFTY 24500 CE, net ${MASK} after ${MASK} charges`,
    );
    assert.equal(maskMoneyText("equity Rs. 50,000 · INR 1200"), `equity ${MASK} · ${MASK}`);
    assert.equal(maskMoneyText("halted at 15:10"), "halted at 15:10");
  });
});

test("switching back shows the figures again", () => {
  presentingWhile(() => assert.equal(money(10), MASK));
  assert.equal(money(10), "₹10.00");
});
