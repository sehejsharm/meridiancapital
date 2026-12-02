/** Reconciliation in words (lib/reconciliation.ts): one wording for the Blotter, Reports and Reliability. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { headline, latestLine, overallTone, rowMatchTitle, sourceLines, type ReconciliationSummary } from "../lib/reconciliation.ts";

const base: ReconciliationSummary = {
  trades: 3, matched: 1, provisional: 1, fund_transfer: 1,
  source: "recorded", source_label: "recorded only (the program's own figure)", scope: "trade",
  last_read_at: null, not_read_reason: "Angel's ledger for 2026-10-13 is read when the next session opens",
  state: "provisional",
  sources: [
    { key: "angel_ledger", label: "Angel ledger balance (each session's opening to the next)", scope: "day", state: "read",
      last_read_at: "2026-10-13T09:05:12", day: "2026-10-13", detail: "latest opening balance read for 2026-10-13", trades: 1 },
    { key: "money_log", label: "Angel trading balance after the trade (the program's money log)", scope: "trade", state: "not_read",
      last_read_at: null, day: null, detail: "no money log from the program (programs from v8 write one)", trades: 0 },
    { key: "angel_trade_book", label: "Angel order and trade book (after-close check)", scope: "day", state: "could_not_read",
      last_read_at: null, day: "2026-10-13", detail: "Angel did not answer within 240 seconds" },
  ],
};

test("the counts sum to the trades and say each category once", () => {
  assert.equal(headline(base), "1 of 3 matched to Angel · 1 on fund-transfer days · 1 provisional");
  assert.equal(headline({ ...base, trades: 0, state: "no_trades" }), "No real-money trade closed yet: nothing to match.");
});

test("the newest trade says what it is matched against and when, or why not yet", () => {
  assert.equal(latestLine(base), "Newest trade is provisional: Angel's ledger for 2026-10-13 is read when the next session opens.");
  const matched = { ...base, source: "angel_ledger" as const, source_label: "Angel ledger balance (each session's opening to the next)", scope: "day" as const, last_read_at: "2026-10-14T09:05:01" };
  assert.equal(latestLine(matched), "Newest trade matched per day against the Angel ledger balance (each session's opening to the next), read 14 Oct 2026, 09:05.");
});

test("each source is read, not read yet or could not read: never a contradiction", () => {
  const lines = sourceLines(base);
  assert.deepEqual(lines.map((l) => [l.key, l.state, l.tone]), [
    ["angel_ledger", "read", "good"], ["money_log", "not read yet", "muted"], ["angel_trade_book", "could not read", "critical"],
  ]);
  assert.equal(lines[0].text, "read 13 Oct 2026, 09:05 · matches each day — latest opening balance read for 2026-10-13");
  assert.equal(overallTone(base), "critical", "a source that failed outranks a provisional trade");
  assert.equal(overallTone({ ...base, sources: base.sources.slice(0, 2) }), "warning");
  assert.equal(overallTone({ ...base, provisional: 0, fund_transfer: 0, sources: base.sources.slice(0, 2) }), "good");
});

test("a row's mark says what was matched, against which balance, and between which days", () => {
  assert.equal(rowMatchTitle({ reconciled: "Angel ledger", session_date: "2026-10-12", reconciled_on: "2026-10-13" }),
    "Matched per day against the Angel ledger balance: 12 Oct 2026 opening to the 13 Oct 2026 opening, to the paisa.");
  assert.match(rowMatchTitle({ reconciled: "Angel balance" }), /^Matched per trade against the Angel trading balance/);
  assert.match(rowMatchTitle({ reconciled: "recorded" }), /^Provisional:/);
  assert.match(rowMatchTitle({ reconciled: "Angel balance", ledger_gap: -47841 }), /^Fund transfer: .*money log/);
});
