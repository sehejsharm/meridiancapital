/** The fund books as the management control center reads them (lib/fund.ts, lib/fundMath.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  CHECKLIST,
  alertCounts,
  capitalTimeline,
  checklistProgress,
  feeTermsLabel,
  isBooksMissing,
  num,
  readAlert,
  readChecklist,
  readFund,
  readInvestor,
  readNavRows,
  readOverview,
  readTerms,
  sortAlerts,
  statementPeriods,
  termsPayload,
  type Txn,
} from "../lib/fund.ts";
import {
  alignSeries,
  compactMoney,
  corrBucket,
  rangeStart,
  rollingFromDaily,
  withFallbacks,
  drawdownSeries,
  equityIndex,
  feeRate,
  heatBucket,
  heatGrid,
  longestUnderwater,
  meterSegments,
  monthlyFromDaily,
  niceTicks,
  readAnalytics,
  rebase,
} from "../lib/fundMath.ts";
import { money, signedPercent } from "../lib/format.ts";
import { MASK, setPresenting } from "../lib/presentation.ts";

function presentingWhile(run: () => void): void {
  setPresenting(true);
  try {
    run();
  } finally {
    setPresenting(false);
  }
}

test("money reads from numbers and Decimal strings alike", () => {
  assert.equal(num("1234.56"), 1234.56);
  assert.equal(num(12), 12);
  assert.equal(num(""), null);
  assert.equal(num("abc"), null);
  assert.equal(num(Number.NaN), null);
});

test("fee terms: percent on the wire, fractions inside, '2 / 20' on screen", () => {
  const t = readTerms({ terms: { mgmt_fee_pct: 2, perf_fee_pct: "20", hurdle_pct: 6, crystallization: "quarterly", hwm: false } });
  assert.equal(t.mgmtFee, 0.02);
  assert.equal(t.perfFee, 0.2);
  assert.equal(t.hurdle, 0.06);
  assert.equal(t.crystallization, "quarterly");
  assert.equal(t.hwm, false);
  assert.equal(feeTermsLabel(t), "2 / 20");
  assert.equal(feeTermsLabel({ mgmtFee: 0.015, perfFee: 0.175 }), "1.5 / 17.5");
  assert.equal(feeRate(0.015), "1.5%");
  // And back to the server's units without float noise.
  assert.deepEqual(termsPayload(t), {
    mgmt_fee_pct: 2,
    perf_fee_pct: 20,
    hurdle_pct: 6,
    hwm: false,
    crystallization: "quarterly",
    mgmt_fee_basis: "nav",
  });
  // Missing terms: HWM on and annual, as the contract's defaults.
  const d = readTerms({});
  assert.equal(d.hwm, true);
  assert.equal(d.crystallization, "annual");
});

test("the overview reads flat and nested period figures, and derives uncalled", () => {
  const flat = readOverview({
    firm: { aum: "1000.50", committed: 5000, called: 2000, contributed: 1800, day_pnl: 12.5, day_return_pct: 1.25 },
  });
  assert.equal(flat.firm.aum, 1000.5);
  assert.equal(flat.firm.uncalled, 3000);
  assert.equal(flat.firm.periods.day.pnl, 12.5);
  assert.equal(flat.firm.periods.day.ret, 0.0125);
  const nested = readOverview({ firm: { returns: { ytd: { pnl: 99, return_pct: 4 } }, fees: { management: { accrued: 7, collected: 3 } } } });
  assert.equal(nested.firm.periods.ytd.pnl, 99);
  assert.equal(nested.firm.periods.ytd.ret, 0.04);
  assert.equal(nested.firm.fees.mgmtAccrued, 7);
  assert.equal(nested.firm.fees.mgmtCollected, 3);
  // Nothing at all: dashes, not a crash.
  const none = readOverview(null);
  assert.equal(none.firm.aum, null);
  assert.deepEqual(none.funds, []);
});

test("a fund's algorithms read from ids or objects", () => {
  const f = readFund({ id: 1, name: "Alpha", algos: ["a", { algo_id: "b" }], committed: 10, called: 4 });
  assert.equal(f.id, "1");
  assert.deepEqual(f.algoIds, ["a", "b"]);
  assert.equal(f.uncalled, 6);
});

test("alerts: worst first, newest first within a severity, severities normalised", () => {
  const alerts = [
    readAlert({ kind: "stale_nav", severity: "info", date: "2026-11-30", message: "b" }, 0),
    readAlert({ kind: "unexplained_balance_move", severity: "error", date: "2026-11-01", message: "a" }, 1),
    readAlert({ kind: "overdue_call", severity: "warning", date: "2026-11-20", message: "c" }, 2),
    readAlert({ kind: "kyc_expiring", level: "warn", date: "2026-11-25", message: "d" }, 3),
    readAlert({ kind: "mystery" }, 4),
  ];
  const sorted = sortAlerts(alerts).map((a) => a.message);
  assert.deepEqual(sorted, ["a", "d", "c", "Mystery", "b"]);
  assert.deepEqual(alertCounts(alerts), { critical: 1, warning: 3, info: 1 });
});

test("the onboarding checklist always lists every contract item, in order", () => {
  const items = readChecklist([
    { key: "pan", status: "verified", date: "2026-11-01", by: "owner" },
    { item: "Photograph", status: "received" },
    { key: "side_letter", status: "n/a" },
    { key: "custom_doc", status: "pending", label: "Board resolution" },
  ]);
  assert.equal(items.length, CHECKLIST.length + 1);
  assert.equal(items[0].key, "eligibility");
  assert.equal(items[0].status, "pending");
  assert.equal(items[1].status, "verified");
  assert.equal(items[1].by, "owner");
  assert.equal(items.find((i) => i.key === "photograph")?.status, "received");
  assert.equal(items.find((i) => i.key === "side_letter")?.status, "not_applicable");
  assert.equal(items[items.length - 1].label, "Board resolution");
  assert.deepEqual(checklistProgress(items), { done: 2, total: 15, ratio: 2 / 15 });
  // An object keyed by item works too.
  assert.equal(readChecklist({ pan: "done" })[1].status, "verified");
});

test("an investor without top-level totals adds up its capital accounts", () => {
  const inv = readInvestor({
    id: 7,
    name: "A. Investor",
    contact: { email: "x@y", phone: "1" },
    accounts: [
      { fund_id: "f1", committed: 100, contributed: 50, pnl: 5, fees_paid: { mgmt: 1, perf: 2 } },
      { fund_id: "f2", committed: 200, contributed: 150, pnl: 15, fees_paid: { mgmt: 3, perf: 0 } },
    ],
  });
  assert.equal(inv.committed, 300);
  assert.equal(inv.contributed, 200);
  assert.equal(inv.pnl, 20);
  assert.equal(inv.pnlPct, 0.1);
  assert.equal(inv.mgmtFeesPaid, 4);
  assert.equal(inv.contact, "x@y · 1");
});

test("the capital timeline runs oldest first with net invested", () => {
  const txns: Txn[] = [
    { id: "2", investorId: "i", investorName: null, fundId: "f", type: "contribution", amount: 600, date: "2026-02-01", note: "" },
    { id: "3", investorId: "i", investorName: null, fundId: "f", type: "redemption", amount: 100, date: "2026-06-01", note: "" },
    { id: "1", investorId: "i", investorName: null, fundId: "f", type: "call", amount: 600, date: "2026-02-01", note: "" },
  ];
  const tl = capitalTimeline(txns, [{ fundId: "f", amount: 1000, date: "2026-01-15" }]);
  assert.deepEqual(tl.map((e) => e.type), ["commitment", "call", "contribution", "redemption"]);
  assert.deepEqual(tl.map((e) => e.netInvested), [0, 0, 600, 500]);
});

test("NAV rows sort by date and read percent returns as fractions", () => {
  const rows = readNavRows({ nav: [{ date: "2026-11-02", nav: 2, net_return_pct: 1 }, { date: "2026-11-01", nav: 1 }] });
  assert.deepEqual(rows.map((r) => r.date), ["2026-11-01", "2026-11-02"]);
  assert.equal(rows[1].netReturn, 0.01);
});

test("statement periods run newest first back to the first month", () => {
  assert.deepEqual(statementPeriods("2026-10-15", "2026-12-01"), ["2026-12", "2026-11", "2026-10"]);
  assert.deepEqual(statementPeriods("2025-12-31", "2026-01-05"), ["2026-01", "2025-12"]);
  assert.equal(statementPeriods(null, "2026-12-01").length, 12);
});

test("a missing route is the books not deployed; a missing investor is not", () => {
  assert.equal(isBooksMissing(404, "Not Found"), true);
  assert.equal(isBooksMissing(404, undefined), true);
  assert.equal(isBooksMissing(404, "investor not found"), false);
  assert.equal(isBooksMissing(403, "Not Found"), false);
});

test("heatmap buckets diverge from flat, capped at four steps each way", () => {
  assert.equal(heatBucket(0, 0.1), 0);
  assert.equal(heatBucket(0.001, 0.1), 0);
  assert.equal(heatBucket(0.1, 0.1), 4);
  assert.equal(heatBucket(-0.1, 0.1), -4);
  assert.equal(heatBucket(0.03, 0.1), 2);
  assert.equal(heatBucket(-0.5, 0.1), -4);
  assert.equal(heatBucket(null, 0.1), null);
  assert.equal(heatBucket(0.02, 0), 0);
  assert.equal(corrBucket(1), 4);
  assert.equal(corrBucket(-0.3), -2);
});

test("the heatmap grid compounds each year and finds the scale", () => {
  const { years, scale } = heatGrid([
    { month: "2025-12", ret: 0.1 },
    { month: "2026-01", ret: 0.1 },
    { month: "2026-02", ret: -0.05 },
  ]);
  assert.deepEqual(years.map((y) => y.year), ["2026", "2025"]);
  assert.equal(years[0].months[0], 0.1);
  assert.equal(years[0].months[2], null);
  assert.ok(Math.abs((years[0].total ?? 0) - (1.1 * 0.95 - 1)) < 1e-12);
  assert.equal(scale, 0.1);
});

test("monthly returns compound from daily ones when the server sends none", () => {
  const m = monthlyFromDaily([
    { date: "2026-10-30", ret: 0.01, value: null, pnl: null },
    { date: "2026-11-02", ret: 0.1, value: null, pnl: null },
    { date: "2026-11-03", ret: -0.1, value: null, pnl: null },
  ]);
  assert.equal(m[0].month, "2026-10");
  assert.ok(Math.abs((m[1].ret ?? 0) - (1.1 * 0.9 - 1)) < 1e-12);
});

test("equity index, drawdown and time underwater", () => {
  const idx = equityIndex([0.1, -0.5, 0.2, null]);
  assert.deepEqual(idx.map((v) => Math.round(v * 100) / 100), [110, 55, 66, 66]);
  const dd = drawdownSeries([100, 120, 90, 120, 130]);
  assert.deepEqual(dd.map((v) => Math.round(v * 1000) / 1000), [0, 0, -0.25, 0, 0]);
  assert.equal(longestUnderwater([0, -0.1, -0.2, 0, -0.1]), 2);
  assert.deepEqual(rebase([50, 75, 100]), [100, 150, 200]);
});

test("the capital meter splits the commitment and never overflows", () => {
  assert.deepEqual(meterSegments(1000, 400, 300), { contributed: 0.3, outstanding: 0.1, uncalled: 0.6, overpaid: 0 });
  assert.deepEqual(meterSegments(1000, 400, 500), { contributed: 0.4, outstanding: 0, uncalled: 0.5, overpaid: 0.1 });
  assert.deepEqual(meterSegments(0, 400, 500), { contributed: 0, outstanding: 0, uncalled: 0, overpaid: 0 });
  assert.deepEqual(meterSegments(100, 900, null), { contributed: 0, outstanding: 1, uncalled: 0, overpaid: 0 });
});

test("compact rupees for axes, in lakh and crore", () => {
  assert.equal(compactMoney(12_40_000), "₹12.4 L");
  assert.equal(compactMoney(3_21_00_000), "₹3.21 Cr");
  assert.equal(compactMoney(-85_200), "−₹85.2 K");
  assert.equal(compactMoney(420, true), "+₹420");
  assert.equal(compactMoney(null), "—");
});

test("analytics: metrics as fractions, correlation from pairs, attribution by P&L", () => {
  const a = readAnalytics({
    metrics: { cagr_pct: 24, max_drawdown_pct: 8, sharpe: "1.9", win_rate_pct: 55 },
    daily: [{ date: "2026-11-02", return_pct: 1 }, { date: "2026-11-01", return_pct: -1 }],
    correlation: { pairs: [{ a: "x", b: "y", rho: 0.4 }] },
    attribution: [{ algo_id: "x", pnl: 5 }, { algo_id: "y", pnl: 9 }],
  });
  assert.equal(a.metrics.cagr, 0.24);
  assert.equal(a.metrics.maxDd, -0.08);
  assert.equal(a.metrics.sharpe, 1.9);
  assert.equal(a.daily[0].date, "2026-11-01");
  assert.equal(a.monthly.length, 1);
  assert.deepEqual(a.correlation?.ids, ["x", "y"]);
  assert.deepEqual(a.correlation?.matrix, [[1, 0.4], [0.4, 1]]);
  assert.deepEqual(a.attribution.map((r) => r.id), ["y", "x"]);
});

test("series align on one date axis, carrying each close forward", () => {
  const a = alignSeries([
    [{ date: "2026-11-02", value: 10 }, { date: "2026-11-04", value: 12 }],
    [{ date: "2026-11-03", value: 5 }],
  ]);
  assert.deepEqual(a.dates, ["2026-11-02", "2026-11-03", "2026-11-04"]);
  assert.deepEqual(a.values, [[10, 10, 12], [null, 5, 5]]);
  assert.deepEqual(a.total, [10, 15, 17]);
});

test("rolling windows and metric fallbacks come from the server's own daily returns", () => {
  const daily = [0.01, -0.02, 0.03, 0.0].map((ret, i) => ({ date: `2026-11-0${i + 1}`, ret, value: null, pnl: null }));
  const roll = rollingFromDaily(daily, 3);
  assert.equal(roll.length, 2);
  assert.equal(roll[0].date, "2026-11-03");
  assert.ok(Math.abs((roll[0].ret ?? 0) - (1.01 * 0.98 * 1.03 - 1)) < 1e-12);
  const empty = readAnalytics({}).metrics;
  const m = withFallbacks(empty, daily);
  assert.equal(m.bestDay, 0.03);
  assert.equal(m.worstDay, -0.02);
  assert.ok(Math.abs((m.maxDd ?? 0) - -0.02) < 1e-12);
  assert.equal(m.maxDdDays, 1);
  assert.equal(m.sharpe, null);
  // A figure the server sent is never replaced.
  assert.equal(withFallbacks({ ...empty, bestDay: 0.5 }, daily).bestDay, 0.5);
});

test("range buttons start where they say", () => {
  assert.equal(rangeStart("YTD", "2026-12-01"), "2026-01-01");
  assert.equal(rangeStart("1M", "2026-12-01"), "2026-11-01");
  assert.equal(rangeStart("ALL", "2026-12-01"), undefined);
});

test("niceTicks lands on round values", () => {
  assert.deepEqual(niceTicks(0, 100), [0, 20, 40, 60, 80, 100]);
  assert.deepEqual(niceTicks(5, 5), []);
});

test("presenting: every money and return figure in the control center is masked", () => {
  presentingWhile(() => {
    assert.equal(compactMoney(12_40_000), MASK);
    assert.equal(money(1234.5), MASK);
    assert.equal(signedPercent(0.04), MASK);
    // Fee rates and terms carry no size: they stay readable.
    assert.equal(feeRate(0.02), "2%");
  });
  assert.equal(compactMoney(1000), "₹1.00 K");
});
