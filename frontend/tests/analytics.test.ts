/** Performance analytics (lib/analytics.ts), checked by hand against small blotters. */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  byDaysToExpiry, byEntryHour, byWeekday, calendarWeeks, closedTrades, dailyPnl, kelly, monteCarlo, prng,
  realCapital, rollingWinRate, underwater,
} from "../lib/analytics.ts";
import type { TradeRow } from "../lib/types.ts";

const row = (day: string, time: string, net: number, mode: "live" | "paper" = "live"): TradeRow =>
  ({ session_date: day, entry_ts: `${day} ${time}`, exit_ts: `${day} 15:00`, mode, net, net_angel: net } as unknown as TradeRow);

// 6 Nov 2026 was a Friday; 2 Nov a Monday.
const T = closedTrades([
  row("2026-11-02", "10:20", 1000),
  row("2026-11-03", "11:05", -500),
  row("2026-11-04", "10:45", -800),
  row("2026-11-06", "12:14", 3847.64),
  row("2026-11-06", "13:00", -100, "paper"),
]);

test("only real-money closed trades, oldest first", () => {
  assert.equal(T.length, 4);
  assert.deepEqual(T.map((t) => t.weekday), [0, 1, 2, 4]);
  assert.deepEqual(T.map((t) => t.hour), [10, 11, 10, 12]);
});

test("the underwater curve is the drawdown from the running peak", () => {
  const u = underwater(T);
  assert.deepEqual(u.map((p) => p.cum), [1000, 500, -300, 3547.64]);
  assert.deepEqual(u.map((p) => p.drawdown), [0, -500, -1300, 0]);
});

test("results by entry hour and by weekday", () => {
  const h = byEntryHour(T);
  assert.deepEqual(h.map((b) => [b.key, b.n, b.net]), [["10:00", 2, 200], ["11:00", 1, -500], ["12:00", 1, 3847.64]]);
  const w = byWeekday(T);
  assert.deepEqual(w.map((b) => b.key), ["Mon", "Tue", "Wed", "Fri"]);
  assert.equal(w.find((b) => b.key === "Fri")?.winRate, 1);
});

test("the calendar grid runs Monday to Friday and leaves no-trade days empty", () => {
  const weeks = calendarWeeks(dailyPnl(T));
  assert.equal(weeks.length, 1);
  assert.deepEqual(weeks[0].map((c) => c.day), ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]);
  assert.equal(weeks[0][3].net, null, "Thursday had no trade");
  assert.equal(weeks[0][4].net, 3847.64);
});

test("rolling win rate needs a full window", () => {
  assert.deepEqual(rollingWinRate(T, 2), [null, 0.5, 0, 0.5]);
});

test("kelly from the trailing trades, a reference only", () => {
  const many = closedTrades(Array.from({ length: 20 }, (_, i) =>
    row(`2026-10-${String(i + 1).padStart(2, "0")}`, "10:30", i % 2 ? 2000 : -1000)));
  const k = kelly(many)!;
  assert.equal(k.winRate, 0.5);
  assert.equal(k.payoff, 2);
  assert.equal(k.kelly, 0.25);   // 0.5 − 0.5 / 2
  assert.equal(k.half, 0.125);
  assert.equal(kelly(T), null, "too few trades to say");
});

test("the simulation is deterministic and counts kill switches", () => {
  const r1 = prng(7)(), r2 = prng(7)();
  assert.equal(r1, r2);
  const nets = [-13000, 2000, 2000, 2000, 2000, 2000, 2000, 2000, 2000, 2000];
  const a = monteCarlo(nets, { horizon: 20, paths: 500, dailyKill: 12000, weeklyKill: 25000, capital: 45000, seed: 1 })!;
  const b = monteCarlo(nets, { horizon: 20, paths: 500, dailyKill: 12000, weeklyKill: 25000, capital: 45000, seed: 1 })!;
  assert.deepEqual(a, b);
  // A -13,000 day is 1 in 10: over 20 sessions most paths see one (1 - 0.9^20 ≈ 88%).
  assert.ok(a.pDailyKill > 0.8 && a.pDailyKill < 0.95, String(a.pDailyKill));
  assert.ok(a.final.p50 > 0);
  assert.equal(monteCarlo([1, 2], { dailyKill: 1, weeklyKill: 1, capital: 1 }), null);
});

test("results by days to expiry, fewest days first; trades without an expiry are left out", () => {
  const mk = (day: string, expiry: string | null, net: number) =>
    ({ session_date: day, entry_ts: `${day} 10:20`, exit_ts: `${day} 15:00`, mode: "live", net, net_angel: net, expiry } as unknown as TradeRow);
  const t = closedTrades([
    mk("2026-11-02", "2026-11-10", -700),   // Monday, 8 days
    mk("2026-11-04", "2026-11-10", -1300),  // Wednesday, 6 days
    mk("2026-11-05", "2026-11-10", 2100),   // Thursday, 5 days
    mk("2026-11-06", "2026-11-10", 900),    // Friday, 4 days
    mk("2026-10-29", "2026-11-03", 400),    // Thursday, 5 days
    mk("2026-10-30", null, 9999),
  ]);
  assert.deepEqual(t.map((x) => x.dte), [5, null, 8, 6, 5, 4]);
  const b = byDaysToExpiry(t);
  assert.deepEqual(b.map((x) => [x.key, x.n, x.net]), [["4 days", 1, 900], ["5 days", 2, 2500], ["6 days", 1, -1300], ["8 days", 1, -700]]);
});

test("the risk figures stand on the real-money account, never on a paper balance", () => {
  const closes = [{ equity: 50000 }, { equity: 51600.5 }];
  const at = (mode: string | null, balance: number | null, equity: number | null = null) =>
    ({ engine: { mode }, account: { equity, money: balance === null ? null : { balance } } });
  assert.equal(realCapital(at("live", 51234.5), closes), 51234.5);
  assert.equal(realCapital(at("live", null, 50999), closes), 50999);
  assert.equal(realCapital(at("paper", 100000000), closes), 51600.5, "a paper program holds the desk: the last real close");
  assert.equal(realCapital(null, closes), 51600.5);
  assert.equal(realCapital(at("paper", 100000000), []), 0, "no real balance known: no figure is made up");
});
