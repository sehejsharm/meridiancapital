/** Saved views, the Blotter's filters, trade tags, the alert badge and the planner's helpers. */
import { test } from "node:test";
import assert from "node:assert/strict";

import { badgeText, badgeTitle, sourceLabel } from "../lib/alerts.ts";
import { activeCount, blotterFiltersFrom, filterTrades } from "../lib/blotterFilter.ts";
import { addDays, checklistLine, dayKind, istClock, istDay, type PlanDay } from "../lib/premarket.ts";
import { compact, matchingView, sameFilters, type SavedView } from "../lib/savedViews.ts";
import { parseTags, reviewSummary, tagProblem, type TradeReview } from "../lib/tradeReview.ts";

const review = (id: number, tags: string[], extra: Partial<TradeReview> = {}): TradeReview => ({
  trade_id: id, note: "", tags, followed_plan: null, exit_per_rules: null, mistakes: [], author: "asha",
  created_ts: 0, updated_by: "asha", updated_ts: 0, version: 1, ...extra,
});

const trades = [
  { id: 1, mode: "live" as const, exit_ts: "2026-11-20T10:00:00", net: 500, net_angel: 480, session_date: "2026-11-20" },
  { id: 2, mode: "live" as const, exit_ts: "2026-11-21T10:00:00", net: -200, net_angel: null, session_date: "2026-11-21" },
  { id: 3, mode: "paper" as const, exit_ts: "2026-11-22T10:00:00", net: 50, net_angel: null, session_date: "2026-11-22" },
  { id: 4, mode: "live" as const, exit_ts: null, net: null, net_angel: null, session_date: "2026-11-23" },
];
const reviews = { "1": review(1, ["breakout"]), "2": review(2, ["fomo"], { mistakes: ["chased"] }) };

test("the Blotter filters by tag, mistake, result, mode, review and dates", () => {
  const ids = (f: Parameters<typeof filterTrades>[2]) => filterTrades(trades, reviews, f).map((t) => t.id);
  assert.deepEqual(ids({}), [1, 2, 3, 4]);
  assert.deepEqual(ids({ tag: "breakout" }), [1]);
  assert.deepEqual(ids({ tag: "chased" }), [2]);
  assert.deepEqual(ids({ result: "win" }), [1, 3]);
  assert.deepEqual(ids({ result: "loss" }), [2]);
  assert.deepEqual(ids({ result: "open" }), [4]);
  assert.deepEqual(ids({ mode: "paper" }), [3]);
  // Not reviewed: closed trades without a review (an open trade cannot be reviewed yet).
  assert.deepEqual(ids({ reviewed: "no" }), [3]);
  assert.deepEqual(ids({ reviewed: "yes" }), [1, 2]);
  assert.deepEqual(ids({ from: "2026-11-21", to: "2026-11-22" }), [2, 3]);
});

test("filters from a saved view keep only what the Blotter knows", () => {
  const f = blotterFiltersFrom({ mode: "live", result: "boom", tag: "fomo", from: "not a date", extra: "x" });
  assert.deepEqual(f, { mode: "live", tag: "fomo" });
  assert.equal(activeCount(f), 2);
});

test("tags are lowercased, hyphenated, unique, and checked as the server does", () => {
  assert.deepEqual(parseTags("Good entry, FOMO, fomo, ,"), ["good-entry", "fomo"]);
  assert.equal(tagProblem(["ok-tag"]), null);
  assert.match(tagProblem(["bad!"]) ?? "", /letters/);
  assert.match(tagProblem(Array.from({ length: 11 }, (_, i) => `t${i}`)) ?? "", /at most 10/);
  assert.equal(reviewSummary(review(1, [], { followed_plan: false, mistakes: ["chased", "oversized"] })),
    "off plan · 2 mistakes");
  assert.equal(reviewSummary(review(1, [], { followed_plan: true, exit_per_rules: true })), "to plan");
  assert.equal(reviewSummary(null), "");
});

test("saved views compare by their non-empty filters", () => {
  assert.deepEqual(compact({ a: "", b: [], c: "x", d: ["y"], e: false, f: null }), { c: "x", d: ["y"], e: false });
  assert.ok(sameFilters({ tag: "fomo", to: "" }, { tag: "fomo" }));
  assert.ok(!sameFilters({ types: ["a", "b"] }, { types: ["b", "a"] }));
  const v = { id: 1, operator: "asha", page: "blotter", name: "Fomo", filters: { tag: "fomo" }, created_ts: 0, updated_ts: 0 } as SavedView;
  assert.equal(matchingView([v], { tag: "fomo", mode: undefined })?.id, 1);
  assert.equal(matchingView([v], { tag: "breakout" }), null);
});

test("the alert badge never widens the header", () => {
  assert.equal(badgeText(0), null);
  assert.equal(badgeText(undefined), null);
  assert.equal(badgeText(3), "3");
  assert.equal(badgeText(42), "9+");
  assert.match(badgeTitle({ open: 4, critical: 1, days: 7 }), /4 unacknowledged, 1 critical in the last 7 days/);
  assert.match(badgeTitle({ open: 0, critical: 0, days: 7 }), /nothing unacknowledged/);
  assert.equal(sourceLabel("reconciliation"), "Reconciliation");
});

test("the planner's helpers", () => {
  assert.equal(istDay(Date.UTC(2026, 11, 1, 19, 0)), "2026-12-02");   // 00:30 IST on the 2nd
  assert.equal(addDays("2026-12-30", 3), "2027-01-02");
  assert.equal(checklistLine({ done: 2, total: 6, before_open: true }), "4 of 6 left before 09:15");
  assert.equal(checklistLine({ done: 6, total: 6, before_open: false }), "All checked");
  assert.equal(checklistLine({ done: 0, total: 6, before_open: false }), "6 of 6 not ticked before the open", "no 'left' at 14:00");
  assert.equal(istClock(Date.UTC(2026, 11, 2, 3, 30) / 1000), "09:00");
  const d = (x: Partial<PlanDay>): PlanDay => ({ day: "2026-12-01", weekday: "Tuesday", weekend: false, holiday: null,
    special: null, trading: true, expiry: false, today: false, note: null, ...x });
  assert.equal(dayKind(d({ expiry: true })), "expiry");
  assert.equal(dayKind(d({ holiday: "X", expiry: true })), "holiday");
  assert.equal(dayKind(d({ weekend: true, special: { label: "Muhurat", open: "18:00", close: "19:00" } })), "special");
  assert.equal(dayKind(d({})), "session");
});
