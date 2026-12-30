/**
 * The partners' portal figures: money and percentage formatting, reading the
 * investor API's answers, the return arithmetic over the daily NAV, and the QR
 * code drawn for authenticator enrolment (checked against an independent encoder).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

import {
  compound,
  growthIndex,
  maxDrawdown,
  monthlyReturns,
  paragraphs,
  periodReturns,
  periodStart,
  readAccount,
  readAccounts,
  readChecklist,
  readLetters,
  readMe,
  readNav,
  readStatements,
  readTransactions,
  slicePeriod,
} from "../lib/investor/data.ts";
import { dateLabel, inr, inrShort, pct, periodLabel, shareLabel, signedInr, signedPct, toneClass } from "../lib/investor/format.ts";
import { encodeQr, qrPath } from "../lib/investor/qr.ts";

// ── formatting ──────────────────────────────────────────────────────────────
test("rupees to the paisa in Indian grouping, or in lakhs and crores", () => {
  assert.equal(inr(1234567.891), "₹12,34,567.89");
  assert.equal(inr(0), "₹0.00");
  assert.equal(inr(-0.004), "₹0.00", "never minus zero");
  assert.equal(inr(-2500), "−₹2,500.00");
  assert.equal(inr(1234567.89, "lakh"), "₹12.35 L");
  assert.equal(inr(123456789, "crore"), "₹12.35 Cr");
  assert.equal(inr(-5e6, "crore"), "−₹50.00 L", "below a crore, lakhs");
  assert.equal(inr(999.95, "crore"), "₹999.95", "never ₹0.00 Cr");
  assert.equal(inr(999.95, "lakh"), "₹999.95");
  assert.equal(inr(150000, "crore"), "₹1.50 L");
  assert.equal(inr(1e7, "crore"), "₹1.00 Cr");
  assert.equal(inr(25e7, "lakh"), "₹2,500.00 L");
  assert.equal(inr(null), "—");
  assert.equal(inr(Number.NaN), "—");
  assert.equal(inr(250000000000), "₹2,50,00,00,00,000.00");
});

test("signed rupees and percentages carry a true minus and a plus", () => {
  assert.equal(signedInr(1250), "+₹1,250.00");
  assert.equal(signedInr(-1250.5), "−₹1,250.50");
  assert.equal(signedInr(0.001), "₹0.00");
  assert.equal(signedInr(150000, "lakh"), "+₹1.50 L");
  assert.equal(pct(12.345), "12.35%");
  assert.equal(pct(-3.1, 1), "−3.1%");
  assert.equal(pct(-0.001), "0.00%");
  assert.equal(signedPct(12.345), "+12.35%");
  assert.equal(signedPct(-0.5), "−0.50%");
  assert.equal(signedPct(0.0001), "0.00%");
  assert.equal(signedPct(undefined), "—");
  assert.equal(toneClass(5), "text-profit");
  assert.equal(toneClass(-5), "text-loss");
  assert.equal(toneClass(0.001), "text-ink-secondary");
});

test("short figures for axes, dates, periods and share of fund", () => {
  assert.equal(inrShort(950), "₹950");
  assert.equal(inrShort(45000), "₹45,000");
  assert.equal(inrShort(1234567), "₹12.3 L");
  assert.equal(inrShort(12500000), "₹1.25 Cr");
  assert.equal(inrShort(-200000), "−₹2 L");
  assert.equal(dateLabel("2026-11-06"), "06 Nov 2026");
  assert.equal(dateLabel("2026-11-06T10:00:00"), "06 Nov 2026");
  assert.equal(periodLabel("2026-10"), "October 2026");
  assert.equal(periodLabel("2026-Q3"), "Q3 2026");
  assert.equal(shareLabel(0.1842), "18.42%");
  assert.equal(shareLabel(0.0042), "0.420%");
});

// ── reading the API ─────────────────────────────────────────────────────────
test("an account reads every documented figure, from numbers or Decimal strings", () => {
  const a = readAccount({
    fund_id: "f1", fund_name: "Meridian Systematic Fund I", committed: "5000000.00", called: "3000000.00", contributed: 3000000,
    distributed: "250000.00", current_value: "3412345.67", pnl: 662345.67, pnl_pct: 22.08, fees: { management: "41234.50", performance: 98000 },
    perf_fee_accrued: "12000", hwm: "3300000", share_of_fund: 0.125, as_of: "2026-11-28", inception: "2025-04-01",
    terms: { mgmt_fee_pct: 2, perf_fee_pct: 20, hurdle_pct: 0, crystallization: "annual" },
  });
  assert.equal(a.fundId, "f1");
  assert.equal(a.committed, 5_000_000);
  assert.equal(a.uncalled, 2_000_000, "uncalled = committed − called");
  assert.equal(a.value, 3412345.67);
  assert.equal(a.mgmtFees, 41234.5);
  assert.equal(a.perfFees, 98000);
  assert.equal(a.perfAccrued, 12000);
  assert.equal(a.hwm, 3_300_000);
  assert.equal(a.share, 0.125);
  assert.equal(a.asOf, "2026-11-28");
  assert.equal(a.terms.perfPct, 20);
});

test("missing figures are derived as the accounting defines them, or left blank", () => {
  const a = readAccount({ fund_id: "f2", committed: 1000000, called: 400000, contributed: 400000, distributed: 50000, current_value: 420000, share_of_fund_pct: 4 });
  assert.equal(a.pnl, 70000, "value + returned − contributed");
  assert.equal(a.pnlPct, 17.5);
  assert.equal(a.share, 0.04);
  assert.equal(a.terms.mgmtPct, 2, "2 and 20 by default");
  const empty = readAccount({});
  assert.equal(empty.pnl, null);
  assert.equal(empty.uncalled, null);
  assert.deepEqual(readAccounts({ accounts: [{ fund_id: "a" }, { fund_id: "b" }] }).map((x) => x.fundId), ["a", "b"]);
  assert.deepEqual(readAccounts([{ fund_id: "a" }]).map((x) => x.fundId), ["a"]);
  assert.deepEqual(readAccounts(null), []);
});

const NAV = readNav({
  rows: [
    { date: "2025-12-30", value: 1000000, net_return_pct: 0 },
    { date: "2025-12-31", value: 1010000, net_return_pct: 1 },
    { date: "2026-01-02", value: 1030200, net_return_pct: 2 },
    { date: "2026-02-02", value: 1009596, net_return_pct: -2 },
    { date: "2026-02-03", value: 1514394, net_return_pct: 0, flows: 500000 },
    { date: "2026-02-04", value: 1529537.94, net_return_pct: 1 },
  ],
});

test("daily returns chain into month, year and since-inception returns", () => {
  assert.equal(NAV.length, 6);
  const r = periodReturns(NAV);
  assert.ok(Math.abs((r.itd ?? 0) - (1.01 * 1.02 * 0.98 * 1.01 - 1) * 100) < 1e-9);
  assert.ok(Math.abs((r.ytd ?? 0) - (1.02 * 0.98 * 1.01 - 1) * 100) < 1e-9);
  assert.ok(Math.abs((r.mtd ?? 0) - (0.98 * 1.01 - 1) * 100) < 1e-9);
  assert.equal(compound(NAV, "2026-02-04"), null);
});

test("without a return column, a day's return is value over (yesterday + today's flows)", () => {
  const nav = readNav([
    { date: "2026-03-02", value: "100000" },
    { date: "2026-03-03", value: "110000" },
    { date: "2026-03-04", value: "165000", flows: "50000" },
  ]);
  assert.equal(nav[0].ret, null);
  assert.ok(Math.abs((nav[1].ret ?? 0) - 0.1) < 1e-12);
  assert.ok(Math.abs((nav[2].ret ?? 0) - 0.03125) < 1e-12, "a deposit is not profit");
});

test("monthly returns, newest year first, with the year compounded", () => {
  const rows = monthlyReturns(NAV);
  assert.deepEqual(rows.map((r) => r.year), [2026, 2025]);
  assert.ok(Math.abs((rows[0].months[0] ?? 0) - 2) < 1e-9);
  assert.ok(Math.abs((rows[0].months[1] ?? 0) - (0.98 * 1.01 - 1) * 100) < 1e-9);
  assert.equal(rows[0].months[2], null);
  assert.ok(Math.abs((rows[0].total ?? 0) - (1.02 * 0.98 * 1.01 - 1) * 100) < 1e-9);
  assert.ok(Math.abs((rows[1].total ?? 0) - 1) < 1e-9);
});

test("chart periods slice from their start with a baseline day, and index from 100", () => {
  assert.equal(periodStart("1M", "2026-02-04"), "2026-01-04");
  assert.equal(periodStart("YTD", "2026-02-04"), "2026-01-01");
  assert.equal(periodStart("ALL", "2026-02-04"), null);
  const ytd = slicePeriod(NAV, "YTD");
  assert.equal(ytd[0].date, "2025-12-31", "the day before the period is its baseline");
  const idx = growthIndex(ytd);
  assert.equal(idx[0].index, 100);
  assert.ok(Math.abs(idx[idx.length - 1].index - 100 * 1.02 * 0.98 * 1.01) < 1e-9);
  assert.ok(Math.abs((maxDrawdown(NAV) ?? 0) - -2) < 1e-9);
  assert.deepEqual(slicePeriod([], "1M"), []);
});

test("the chart since inception says the return the figures above it say, the first day's loss included", () => {
  const nav = readNav([
    { date: "2026-11-02", value: "99500", net_return_pct: "-0.5", flows: "100000" },
    { date: "2026-11-03", value: "101490", net_return_pct: "2" },
    { date: "2026-11-04", value: "151490", net_return_pct: "0", flows: "50000" },
  ]);
  for (const period of ["ALL", "1Y", "YTD"] as const) {
    const days = slicePeriod(nav, period);
    assert.deepEqual([days.length, days[0].date, days[0].value, days[0].ret, days[0].flow], [4, "2026-11-02", 100000, null, 100000], period);
    assert.equal(days[1].flow, 0, "the money paid in is marked once, where it came in");
    assert.ok(Math.abs((compound(days.slice(1), null) ?? 0) * 100 - (periodReturns(nav).itd ?? 0)) < 1e-9, period);
    const idx = growthIndex(days);
    assert.equal(idx[0].index, 100);
    assert.ok(Math.abs(idx[3].index - 100 * 0.995 * 1.02) < 1e-9);
    assert.ok(Math.abs((maxDrawdown(days) ?? 0) - -0.5) < 1e-9, "a fall on the first day is a fall");
  }
  // A period that begins after the account did is measured from the day before it, as ever.
  assert.equal(slicePeriod(NAV, "1M")[0].date, "2026-01-02");
  // Days without a return of their own cannot be measured from the money paid in.
  assert.equal(slicePeriod(readNav([{ date: "2026-03-02", value: "100000" }, { date: "2026-03-03", value: "110000" }]), "ALL").length, 2);
});

test("capital activity reads newest first with friendly labels", () => {
  const t = readTransactions({ transactions: [
    { id: 1, type: "call", amount: "1000000", date: "2026-01-05" },
    { id: 2, type: "contribution", amount: 1000000, date: "2026-01-12", note: "Tranche 1" },
    { id: 3, type: "distribution", amount: -50000, date: "2026-06-30" },
    { id: 4, type: "fee_rebate", amount: 100, date: "2026-07-01" },
  ] });
  assert.deepEqual(t.map((x) => x.kind), ["other", "distribution", "contribution", "call"]);
  assert.equal(t[1].amount, 50000, "amounts are shown unsigned; the kind says which way");
  assert.equal(t[0].label, "Fee rebate");
  assert.equal(t[2].label, "Payment received");
});

test("statement links are built here, never taken from the answer", () => {
  const s = readStatements([
    { period: "2026-09", url: "https://evil.example/x.pdf" },
    { period: "2026-10", fund_id: "f1", issued: "2026-11-05" },
    { period: "../../admin" },
    { period: "2026-Q3", fund_id: "bad id" },
  ]);
  assert.deepEqual(s.map((x) => x.period), ["2026-Q3", "2026-10", "2026-09"]);
  assert.equal(s[1].href, "/api/investor-proxy/statements/2026-10.pdf?fund_id=f1");
  assert.equal(s[2].href, "/api/investor-proxy/statements/2026-09.pdf");
  assert.equal(s[0].href, "/api/investor-proxy/statements/2026-Q3.pdf", "an unsafe fund id is dropped");
});

test("letters read newest first, as plain paragraphs", () => {
  const l = readLetters({ updates: [{ id: 1, title: "Q2 letter", body: "Dear partners,\r\n\r\nA calm quarter.\n\n\nRegards", date: "2026-07-05" }, { id: 2, title: "Q3", body: "x", date: "2026-10-05" }] });
  assert.deepEqual(l.map((x) => x.title), ["Q3", "Q2 letter"]);
  assert.deepEqual(paragraphs(l[1].body), ["Dear partners,", "A calm quarter.", "Regards"]);
});

test("the onboarding checklist reads a list or a map, in the documented order", () => {
  const fromList = readChecklist([
    { item: "nominee", status: "pending" },
    { item: "PAN", status: "verified", date: "2026-01-02" },
    { key: "fatca_crs", status: "submitted" },
    { item: "Side letter", status: "n/a" },
  ]);
  assert.deepEqual(fromList.map((c) => [c.key, c.status]), [["pan", "complete"], ["fatca_crs", "in_review"], ["nominee", "pending"], ["side_letter", "not_applicable"]]);
  assert.equal(fromList[0].label, "PAN");
  const fromMap = readChecklist({ subscription_agreement: { status: "signed", date: "2026-02-01" }, eligibility: true });
  assert.deepEqual(fromMap.map((c) => [c.key, c.status]), [["eligibility", "complete"], ["subscription_agreement", "complete"]]);
  assert.deepEqual(readChecklist(undefined), []);
  const me = readMe({ username: "arjun", investor: { name: "Arjun Mehta", onboarding: [{ item: "pan", status: "done" }] } });
  assert.equal(me.name, "Arjun Mehta");
  assert.equal(me.checklist.length, 1);
});

// ── the QR code ─────────────────────────────────────────────────────────────
// Golden matrices from the independent Python `qrcode` package (8.2), byte mode,
// the same version, level and mask forced on both.
const GOLDEN_V1 = ["111111100101001111111", "100000100010101000001", "101110101001101011101", "101110101001101011101", "101110101111101011101", "100000101010101000001", "111111101010101111111", "000000001011100000000", "101111100000101111100", "000110011010111111101", "001011100001001001110", "111101011100000001110", "101110111011000101011", "000000001101111110100", "111111100010101000010", "100000101011111001100", "101110101000100110001", "101110101110100110000", "101110101001010001100", "100000100000000101100", "111111101001010000010"];
const URI = "otpauth://totp/Meridian%20Capital:partner?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Meridian%20Capital";
const rows = (m: boolean[][]) => m.map((r) => r.map((b) => (b ? "1" : "0")).join(""));
const sha = (m: boolean[][]) => createHash("sha256").update(rows(m).join("\n")).digest("hex");

test("the QR encoder matches an independent encoder module for module", () => {
  assert.deepEqual(rows(encodeQr("Meridian", "M", { version: 1, mask: 2, boost: false }).modules), GOLDEN_V1);
  assert.equal(sha(encodeQr(URI, "M", { version: 7, mask: 5, boost: false }).modules), "d7c8da414fe3d08688e0cbd66501d5d4903901d0d0a3c049dfc7ee9619defc68");
  assert.equal(sha(encodeQr(URI, "Q", { version: 12, mask: 3, boost: false }).modules), "e3b1cf195e255a7560390172f8d08128535cf9a22e281625eb13ffaba25f888e");
  assert.equal(sha(encodeQr(URI, "H", { version: 27, mask: 6, boost: false }).modules), "020fed343a367f2d40245a3433d6878e41c83283b4f4d0949d28dc8e396214f7");
});

test("an enrolment link picks the smallest version and draws as one path", () => {
  const qr = encodeQr(URI);
  assert.ok(qr.version >= 6 && qr.version <= 8, `version ${qr.version}`);
  assert.equal(qr.size, qr.version * 4 + 17);
  const d = qrPath(qr);
  assert.match(d, /^M\d+,\d+h1v1h-1z/);
  assert.equal((d.match(/h1v1h-1z/g) ?? []).length, qr.modules.flat().filter(Boolean).length);
  assert.throws(() => encodeQr("x".repeat(3000), "H"));
});

// ── the shapes the backend returns (docs/FUND_ACCOUNTING.md, "As built") ─────
test("an as-built account: fees_paid, share_of_fund_pct, distributed including redemptions, no terms", () => {
  const a = readAccount({
    fund_id: 3, fund_name: "Demo Fund I", as_of: "2026-11-30", committed: 2500000, called: 2000000, uncalled: 500000, contributed: 2000000,
    distributed: 300000, redeemed: 200000, capital: 1912345.5, current_value: 1900000.25, pnl: 200000.25, pnl_pct: 9.87,
    fees_paid: { management: 6543.21, performance: 1200 }, perf_fee_accrued: 12345.25, hwm: 1850000, share_of_fund_pct: 41.2,
  });
  assert.equal(a.fundId, "3");
  assert.equal(a.value, 1900000.25, "current value is after the accrued performance fee");
  assert.equal(a.mgmtFees, 6543.21);
  assert.equal(a.perfFees, 1200);
  assert.ok(Math.abs((a.share ?? 0) - 0.412) < 1e-12);
  assert.equal(a.pnlPct, 9.87);
  assert.equal(a.terms.known, false, "no terms in the answer: the defaults are shown as the standard terms");
  assert.equal(readAccount({ fund_id: 1, contributed: 100, distributed: 30, redeemed: 20, current_value: 90 }).pnl, 20, "redemptions are not counted twice");
});

test("an account as a sum, and what a payout was made of", () => {
  const a = readAccount({
    fund_id: 3, contributed: 1000, distributed: 120, paid_from_profit: 120, paid_from_capital: 0, capital_in: 1000, current_value: 1180,
    profit_in: 180, pnl: 300, realised: 300, unrealised: 0, share_of_capital_pct: 50, share_of_fund_pct: 48.4,
  });
  assert.equal(a.money.owns, 0.5);
  assert.equal(a.money.over, 180);
  assert.equal(a.share, 0.484, "still read, for the note beside it");
  assert.equal(readAccount({ fund_id: 3, contributed: 1000, current_value: 1180 }).money.capitalIn, null, "an older server: the old list stays");
  const [paid, given] = readTransactions({ transactions: [
    { id: 1, type: "contribution", amount: 1000, date: "2026-01-01" },
    { id: 2, type: "distribution", amount: 120, date: "2026-02-01", from_profit: 120, from_capital: 0 },
  ] });
  assert.deepEqual([paid.fromProfit, paid.fromCapital], [120, 0]);
  assert.deepEqual([given.fromProfit, given.fromCapital], [null, null]);
});

test("an as-built investor NAV row: flows from contributions and redemptions, the day's return_pct", () => {
  const nav = readNav({ fund_id: 3, rows: [
    { date: "2026-11-01", value: 1000000, capital: 1000000, contributions: 1000000, redemptions: 0, return_pct: 0, itd_return_pct: 0 },
    { date: "2026-11-02", value: 1010000, capital: 1010000, contributions: 0, redemptions: 0, return_pct: 1, itd_return_pct: 1 },
    { date: "2026-11-03", value: 960000, capital: 960000, contributions: 0, redemptions: 50000, return_pct: 0, itd_return_pct: 1 },
  ] });
  assert.deepEqual(nav.map((p) => p.flow), [1000000, 0, -50000]);
  assert.equal(nav[1].ret, 0.01);
  assert.ok(Math.abs((periodReturns(nav).itd ?? 0) - 1) < 1e-9);
});

test("the as-built /me (no checklist) and statements ({period, url})", () => {
  const me = readMe({ investor_id: 7, name: "Demo Investor A", username: "demo.investor", type: "individual", status: "active", funds: [{ id: 3, name: "Demo Fund I" }] });
  assert.equal(me.name, "Demo Investor A");
  assert.equal(me.username, "demo.investor");
  assert.equal(me.status, "active");
  assert.deepEqual(me.checklist, []);
  const s = readStatements({ statements: [{ period: "2026-11", url: "/api/investor/statements/2026-11.pdf" }, { period: "2026-10", url: "x" }] });
  assert.deepEqual(s.map((x) => x.href), ["/api/investor-proxy/statements/2026-11.pdf", "/api/investor-proxy/statements/2026-10.pdf"]);
});
