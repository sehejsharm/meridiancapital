/** Stored trade paths as chart series (lib/tradePathSeries.ts) and the backtest import helpers (lib/backtest.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { chartSeconds, describePath, toSeries, type TradePath } from "../lib/tradePathSeries.ts";
import { cumulativePath, cumulativeRange, detectFormat, fileProblem, MAX_IMPORT_BYTES, type CompareDay } from "../lib/backtest.ts";

test("a stored time lands on the IST wall-clock axis", () => {
  assert.equal(chartSeconds("2026-11-10", "11:20"), Date.UTC(2026, 10, 10, 11, 20) / 1000);
  assert.equal(chartSeconds("2026-11-10", "11:20:05"), Date.UTC(2026, 10, 10, 11, 20, 5) / 1000);
  assert.ok(Number.isNaN(chartSeconds("2026-11-10", "")));
});

test("series are in time order with no repeated time, the last reading kept", () => {
  const s = toSeries("2026-11-10", [["11:21", 104], ["11:20:05", 100], ["11:20:05", 101], ["bad", 1]]);
  assert.deepEqual(s.map((p) => p.value), [101, 104]);
  assert.ok(s[0].time < s[1].time);
  assert.deepEqual(toSeries("2026-11-10", null), []);
});

test("the path says where each line came from, and says so when nothing was kept", () => {
  const p: TradePath = {
    trade_id: 1, session_date: "2026-11-10", entry: "11:20:05", exit: "11:24:40",
    option: [["11:20:05", 100]], spot: [], option_source: "the program's own readings", option_resolution: "tick",
    option_coverage: 1, spot_source: null,
  };
  const d = describePath(p);
  assert.match(d.option, /program's own readings \(every few seconds\), 100% of its minutes/);
  assert.match(d.spot, /no index level/);
  assert.equal(d.empty, false);
  assert.equal(describePath(null).empty, true);
});

test("an import's format comes from the file name, else its first character", () => {
  assert.equal(detectFormat("study7.JSON", "date,x"), "json");
  assert.equal(detectFormat("trades.csv", "[1]"), "csv");
  assert.equal(detectFormat("paste", '  [{"date": 1}]'), "json");
  assert.equal(detectFormat("paste", "date,entry_time"), "csv");
  assert.equal(fileProblem(0), "The file is empty.");
  assert.match(fileProblem(MAX_IMPORT_BYTES + 1) ?? "", /Split it/);
  assert.equal(fileProblem(1000), null);
});

test("both cumulative lines share one scale with zero on it", () => {
  const days: CompareDay[] = [
    { day: "2026-11-02", live: 900, live_trades: 1, backtest: 620.3, backtest_trades: 2, difference: 279.7, live_cumulative: 900, backtest_cumulative: 620.3 },
    { day: "2026-11-03", live: null, live_trades: 0, backtest: -20, backtest_trades: 1, difference: 20, live_cumulative: 900, backtest_cumulative: 600.3 },
  ];
  assert.deepEqual(cumulativeRange(days), [0, 900]);
  assert.equal(cumulativePath(days, "live_cumulative", 100, 50), "M0.0,0.0 L100.0,0.0");
  assert.equal(cumulativePath([], "live_cumulative", 100, 50), "");
});
