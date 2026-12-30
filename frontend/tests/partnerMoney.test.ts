import assert from "node:assert/strict";
import { test } from "node:test";

import { moneyLines, payoutParts, readPartnerMoney, readPartners, shareNote, sumPartnerMoney, type PartnerMoney } from "../lib/partnerMoney.ts";

/** As app/fund/views.py `money_of` writes it (invented figures): 1,000 given, 300 made, 120 of the profit paid out. */
const SENT = {
  contributed: 1000, distributed: 120, paid_from_profit: 120, paid_from_capital: 0, capital_in: 1000, current_value: 1180, profit_in: 180,
  pnl: 300, realised: 260, unrealised: 40, share_of_capital_pct: 50, share_of_fund_pct: 48.4,
};
const rs = (v: number) => `₹${v}`;
const pc = (v: number) => `${(v * 100).toFixed(2)}%`;

/** The lines whose sign makes the sum: given ± profit − taken out. */
function total(m: PartnerMoney): number {
  return moneyLines(m).reduce((sum, l) => (l.sign === "given" ? sum + l.value : l.key === "profit" ? sum + l.value : l.sign === "−" ? sum - l.value : sum), 0);
}

test("the figures are the server's, and percentages become fractions", () => {
  const m = readPartnerMoney(SENT);
  assert.equal(m.given, 1000);
  assert.equal(m.owns, 0.5);
  assert.equal(m.ofFund, 0.484);
  assert.equal(m.over, 180);
});

test("an older server's missing figures stay missing", () => {
  const m = readPartnerMoney({ contributed: 1000, current_value: 1180, pnl: 300, share_of_fund_pct: 48.4 });
  assert.equal(m.owns, null);
  assert.equal(m.takenProfit, null);
  assert.deepEqual(moneyLines(m).map((l) => l.key), ["given", "profit", "now"]);
  assert.deepEqual(moneyLines(readPartnerMoney(null)), []);
});

test("the statement adds up line by line", () => {
  const m = readPartnerMoney(SENT);
  assert.equal(total(m), m.now);
  assert.equal((m.capitalIn ?? 0) + (m.over ?? 0), m.now);
  assert.deepEqual(moneyLines(m).map((l) => `${l.sign}|${l.label}`), [
    "given|Capital given",
    "+|Profit so far",
    "|realised: closed trades, after charges and fees",
    "|unrealised: the trade that is open now",
    "−|Taken out",
    "|of it profit",
    "|of it capital",
    "=|In the fund now",
    "|capital still in",
    "|profit still in, over the capital",
  ]);
});

test("a loss is called a loss, and money below the capital is said to be below it", () => {
  const m = readPartnerMoney({ ...SENT, distributed: 0, paid_from_profit: 0, pnl: -200, realised: -200, unrealised: 0, current_value: 800, profit_in: -200 });
  assert.equal(total(m), 800);
  const lines = moneyLines(m);
  assert.equal(lines.find((l) => l.key === "profit")?.label, "Loss so far");
  assert.equal(lines.find((l) => l.key === "profit")?.sign, "−");
  assert.equal(lines.find((l) => l.key === "over")?.label, "below the capital");
  assert.equal(lines.find((l) => l.key === "unrealised")?.label, "unrealised: no trade is open");
  // Nothing was ever paid out: one line says so, without parts.
  assert.deepEqual(lines.filter((l) => l.key.startsWith("taken")).map((l) => l.key), ["takenOut"]);
});

test("the partner is spoken to as you", () => {
  const words = moneyLines(readPartnerMoney(SENT), true).map((l) => l.label);
  assert.ok(words.includes("Capital you gave"));
  assert.ok(words.includes("Paid out to you"));
  assert.ok(!words.includes("Capital given"));
});

test("what a payout was made of", () => {
  assert.equal(payoutParts(120, 0, rs), "all of it profit");
  assert.equal(payoutParts(0, 120, rs), "all of it capital");
  assert.equal(payoutParts(20, 100, rs), "₹20 profit, ₹100 capital");
  assert.equal(payoutParts(null, null, rs), null, "a server that does not say");
  assert.equal(payoutParts(0, 0, rs), null);
});

test("why the part of the money is not the part of the capital, said only when they differ on screen", () => {
  assert.match(shareNote(readPartnerMoney(SENT), pc) ?? "", /profit included, theirs is 48\.40%/);
  assert.match(shareNote(readPartnerMoney(SENT), pc, true) ?? "", /profit included, yours is 48\.40%/);
  assert.equal(shareNote(readPartnerMoney({ ...SENT, share_of_fund_pct: 50.001 }), pc), null);
  assert.equal(shareNote(readPartnerMoney({ ...SENT, share_of_capital_pct: null }), pc), null);
});

test("accounts in two funds add up, but a part of one fund is not a part of both", () => {
  const one = readPartnerMoney(SENT);
  assert.equal(sumPartnerMoney([one]).owns, 0.5);
  const two = sumPartnerMoney([one, one]);
  assert.equal(two.now, 2360);
  assert.equal(two.owns, null);
  // One of them unknown: the total is unknown, not too small.
  assert.equal(sumPartnerMoney([one, readPartnerMoney({ contributed: 5 })]).now, null);
  assert.equal(sumPartnerMoney([]).now, null);
});

test("a fund's partners, their total and the fees kept in the fund", () => {
  const p = readPartners({
    rows: [{ investor_id: 1, name: "A", fee_exempt: true, ...SENT }, { investor_id: 2, name: "", ...SENT }],
    total: { ...SENT, contributed: 2000, current_value: 2360 }, nav: 2365, as_of: "2026-06-01", fees_in_fund: 5, open_trade: true,
  });
  assert.equal(p?.rows[0].investorId, "1");
  assert.equal(p?.rows[0].feeExempt, true);
  assert.equal(p?.rows[1].name, "Unnamed partner");
  assert.equal(p?.nav, (p?.total.now ?? 0) + (p?.feesInFund ?? 0));
  assert.equal(p?.openTrade, true);
  assert.equal(readPartners(undefined), null, "an older server");
  assert.equal(readPartners({}), null);
});
