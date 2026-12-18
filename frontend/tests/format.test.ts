/** The desk's one date format (lib/format.ts): "06 Nov 2026", "06 Nov 2026, 12:14". */
import { test } from "node:test";
import assert from "node:assert/strict";

import { dateTimeLabel, dayLabel, istDateTime, percent, pnlClass, signedPercent, tradeTime } from "../lib/format.ts";
import { calendarDay } from "../lib/holidays.ts";

test("a figure that shows as zero is neutral, never red", () => {
  assert.equal(signedPercent(-0.00001, 1), "0.0%");
  assert.equal(pnlClass(-0.00001), "text-ink-secondary");
  assert.equal(pnlClass(0), "text-ink-secondary");
  assert.equal(pnlClass(-0.002, 0.005), "text-ink-secondary", "−₹0.002 shows ₹0.00");
  assert.equal(pnlClass(-0.01), "text-loss");
  assert.equal(pnlClass(0.01), "text-profit");
});

test("a date reads day first, month in words, with the year", () => {
  assert.equal(dayLabel("2026-11-06"), "06 Nov 2026");
  assert.equal(dayLabel("2026-11-06T15:25:12"), "06 Nov 2026");
  assert.equal(dayLabel(null), "—");
});

test("a timestamp is the same date with the IST time, never re-zoned", () => {
  assert.equal(dateTimeLabel("2026-11-06T12:14:05"), "06 Nov 2026, 12:14");
  assert.equal(dateTimeLabel("2026-11-06 13:16"), "06 Nov 2026, 13:16");
  assert.equal(dateTimeLabel("2026-11-06"), "06 Nov 2026");
});

test("the blotter, version history and journal all use it", () => {
  assert.equal(tradeTime("2026-11-06 12:14"), "06 Nov 2026, 12:14");
  assert.equal(istDateTime("2026-10-21T10:45:00"), "21 Oct 2026, 10:45");
});

test("holidays keep their weekday, with the same day and month", () => {
  assert.equal(calendarDay("2026-10-02"), "Fri 02 Oct");
  assert.equal(calendarDay("2026-10-02", true), "Fri 02 Oct 2026");
});

test("a percentage too large to be a reading shows as a dash, never in scientific notation", () => {
  // The management analytics once showed a two-day CAGR as "+3.68e+23%".
  assert.equal(signedPercent(3.6828920741677e21, 2), "—");
  assert.equal(percent(-5e10), "—");
  assert.equal(signedPercent(9999.99, 0), "+999999%", "the largest figure still shown");
  assert.equal(signedPercent(0.2134, 2), "+21.34%");
});
