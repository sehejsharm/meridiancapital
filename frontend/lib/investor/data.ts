/**
 * The partners' API (docs/FUND_ACCOUNTING.md, "Investor") read into the shapes the
 * portal draws, and the return arithmetic over the daily NAV. Pure: the tests
 * import it.
 *
 * The contract names the endpoints and their fields but not every spelling, so the
 * readers accept the obvious variants (a list bare or wrapped, money as a number or
 * a Decimal string, `fees.management` or `mgmt_fee_paid`). Where a figure is
 * missing it is derived from the others the same way the accounting engine defines
 * it (uncalled = committed − called; P&L = value + returned − contributed), and
 * left blank when it cannot be.
 *
 * Conventions: money in rupees; *_pct fields in percent units (12.5 = 12.5 %);
 * `share_of_fund` a fraction (0.125), `share_of_fund_pct` percent; dates ISO.
 */

import { readPartnerMoney, type PartnerMoney } from "../partnerMoney.ts";

type Raw = Record<string, unknown>;

export function num(v: unknown): number | null {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim() !== "" && /^[-+]?\d*\.?\d+(e[-+]?\d+)?$/i.test(v.trim())) return Number(v);
  return null;
}

function str(v: unknown): string | null {
  if (typeof v === "string" && v.trim()) return v.trim();
  if (typeof v === "number" && Number.isFinite(v)) return String(v);
  return null;
}

function obj(v: unknown): Raw | null {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null;
}

function first(r: Raw | null, ...keys: string[]): unknown {
  if (!r) return undefined;
  for (const k of keys) if (r[k] !== undefined && r[k] !== null) return r[k];
  return undefined;
}

/** A list, bare or wrapped in an object under one of the usual keys. */
export function list(v: unknown, ...keys: string[]): Raw[] {
  const pick = (a: unknown[]) => a.filter((x): x is Raw => !!obj(x));
  if (Array.isArray(v)) return pick(v);
  const o = obj(v);
  if (!o) return [];
  for (const k of [...keys, "items", "rows", "data", "results"]) if (Array.isArray(o[k])) return pick(o[k] as unknown[]);
  return [];
}

function isoDate(v: unknown): string | null {
  const s = str(v);
  return s && /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : null;
}

// ── accounts ────────────────────────────────────────────────────────────────
/** `known` is false when the answer carried no terms and the documented defaults stand in. */
export type Terms = { mgmtPct: number; perfPct: number; hurdlePct: number; crystallization: string; hwm: boolean; basis: string; yearEndMonth: number; known: boolean };
export type Returns = { mtd: number | null; ytd: number | null; itd: number | null };

export type Account = {
  fundId: string;
  fundName: string;
  committed: number | null;
  called: number | null;
  contributed: number | null;
  uncalled: number | null;
  distributed: number | null;
  redeemed: number | null;
  value: number | null;
  pnl: number | null;
  pnlPct: number | null;
  mgmtFees: number | null;
  perfFees: number | null;
  perfAccrued: number | null;
  hwm: number | null;
  share: number | null;
  /** The account as a sum: given, made, paid out, what is there. As the desk's own pages show it (lib/partnerMoney.ts). */
  money: PartnerMoney;
  asOf: string | null;
  inception: string | null;
  terms: Terms;
  returns: Returns;
};

export const DEFAULT_TERMS: Terms = { mgmtPct: 2, perfPct: 20, hurdlePct: 0, crystallization: "annual", hwm: true, basis: "nav", yearEndMonth: 3, known: false };

function readTerms(r: Raw): Terms {
  const given = obj(first(r, "terms", "fee_terms"));
  const t = given ?? r;
  const crystal = str(first(t, "crystallization", "crystallisation", "perf_fee_period"));
  const basis = str(first(t, "mgmt_fee_basis", "basis"));
  const hwm = first(t, "hwm_enabled", "high_water_mark");
  return {
    mgmtPct: num(first(t, "mgmt_fee_pct", "management_fee_pct")) ?? DEFAULT_TERMS.mgmtPct,
    perfPct: num(first(t, "perf_fee_pct", "performance_fee_pct")) ?? DEFAULT_TERMS.perfPct,
    hurdlePct: num(first(t, "hurdle_pct", "hurdle")) ?? DEFAULT_TERMS.hurdlePct,
    crystallization: crystal === "quarterly" ? "quarterly" : DEFAULT_TERMS.crystallization,
    hwm: typeof hwm === "boolean" ? hwm : true,
    basis: basis === "committed" ? "committed" : "nav",
    yearEndMonth: Math.min(12, Math.max(1, Math.round(num(first(t, "year_end_month")) ?? DEFAULT_TERMS.yearEndMonth))),
    known: given !== null || num(first(r, "mgmt_fee_pct", "perf_fee_pct")) !== null,
  };
}

export function readAccount(r: Raw, index = 0): Account {
  const fees = obj(first(r, "fees_paid", "fees")) ?? {};
  const value = num(first(r, "current_value", "value", "capital", "capital_balance"));
  const committed = num(first(r, "committed", "commitment"));
  const called = num(first(r, "called"));
  const contributed = num(first(r, "contributed", "contributions"));
  const distributed = num(first(r, "distributed", "distributions"));
  const redeemed = num(first(r, "redeemed", "redemptions"));
  // `distributed` already includes redemptions paid (docs/FUND_ACCOUNTING.md, "As built").
  const returned = distributed ?? redeemed ?? 0;
  const pnlGiven = num(first(r, "pnl", "pnl_abs", "net_pnl", "profit"));
  const pnl = pnlGiven ?? (value !== null && contributed !== null ? value + returned - contributed : null);
  const pctGiven = num(first(r, "pnl_pct", "net_pnl_pct", "return_pct"));
  const pnlPct = pctGiven ?? (pnl !== null && contributed ? (pnl / contributed) * 100 : null);
  const shareFraction = num(first(r, "share_of_fund"));
  const sharePct = num(first(r, "share_of_fund_pct"));
  const ret = obj(first(r, "returns")) ?? r;
  const fundId = str(first(r, "fund_id", "fund", "id")) ?? `fund-${index + 1}`;
  return {
    fundId,
    fundName: str(first(r, "fund_name", "fund_title", "name")) ?? "Meridian fund",
    committed,
    called,
    contributed,
    uncalled: num(first(r, "uncalled")) ?? (committed !== null && called !== null ? Math.max(0, committed - called) : null),
    distributed,
    redeemed,
    value,
    pnl,
    pnlPct,
    mgmtFees: num(first(fees, "management", "mgmt", "mgmt_fee")) ?? num(first(r, "mgmt_fee_paid", "mgmt_fees_paid", "management_fee_paid")),
    perfFees: num(first(fees, "performance", "perf", "perf_fee")) ?? num(first(r, "perf_fee_paid", "perf_fees_paid", "performance_fee_paid")),
    perfAccrued: num(first(fees, "performance_accrued", "perf_accrued")) ?? num(first(r, "perf_fee_accrued")),
    hwm: num(first(r, "hwm", "high_water_mark")),
    share: shareFraction ?? (sharePct !== null ? sharePct / 100 : null),
    money: readPartnerMoney(r),
    asOf: isoDate(first(r, "as_of", "nav_date", "last_nav_date", "date")),
    inception: isoDate(first(r, "inception", "inception_date", "first_contribution", "since")),
    terms: readTerms(r),
    returns: {
      mtd: num(first(ret, "mtd_pct", "mtd")),
      ytd: num(first(ret, "ytd_pct", "ytd")),
      itd: num(first(ret, "itd_pct", "itd", "since_inception_pct", "since_inception")),
    },
  };
}

export function readAccounts(v: unknown): Account[] {
  return list(v, "accounts", "funds").map(readAccount);
}

// ── the daily NAV ───────────────────────────────────────────────────────────
/** A day of the partner's account: value after fees, the day's net return (a fraction) and flows. */
export type NavPoint = { date: string; value: number | null; ret: number | null; flow: number };

export function readNav(v: unknown): NavPoint[] {
  const rows = list(v, "nav", "rows", "days", "series")
    .map((r) => ({
      date: isoDate(first(r, "date", "day", "d")),
      value: num(first(r, "value", "capital", "investor_value", "current_value", "nav")),
      pct: num(first(r, "net_return_pct", "return_pct")),
      flow: num(first(r, "flows", "flow", "net_flows")) ?? (num(r.contributions) ?? 0) - (num(r.redemptions) ?? 0),
    }))
    .filter((r): r is { date: string; value: number | null; pct: number | null; flow: number } => r.date !== null)
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  const out: NavPoint[] = [];
  for (let i = 0; i < rows.length; i += 1) {
    const r = rows[i];
    if (out.length && out[out.length - 1].date === r.date) continue; // one row a day
    let ret: number | null = r.pct !== null ? r.pct / 100 : null;
    if (ret === null && i > 0) {
      // Flows are effective at the start of their day (docs/FUND_ACCOUNTING.md).
      const prev = rows[i - 1].value;
      const base = prev !== null ? prev + r.flow : null;
      if (base && base > 0 && r.value !== null) ret = r.value / base - 1;
    }
    out.push({ date: r.date, value: r.value, ret, flow: r.flow });
  }
  return out;
}

/** The compounded return (a fraction) of the days after `after` (exclusive) up to `upTo` (inclusive). */
export function compound(points: NavPoint[], after: string | null, upTo?: string): number | null {
  let growth = 1;
  let any = false;
  for (const p of points) {
    if (after !== null && p.date <= after) continue;
    if (upTo !== undefined && p.date > upTo) break;
    if (p.ret === null) continue;
    growth *= 1 + p.ret;
    any = true;
  }
  return any ? growth - 1 : null;
}

function dayBefore(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** Month-to-date, year-to-date and since-inception returns in percent, as of the last NAV date. */
export function periodReturns(points: NavPoint[], asOf?: string | null): Returns {
  const last = asOf ?? points[points.length - 1]?.date;
  if (!last) return { mtd: null, ytd: null, itd: null };
  const toPct = (r: number | null) => (r === null ? null : r * 100);
  return {
    mtd: toPct(compound(points, dayBefore(`${last.slice(0, 7)}-01`), last)),
    ytd: toPct(compound(points, dayBefore(`${last.slice(0, 4)}-01-01`), last)),
    itd: toPct(compound(points, null, last)),
  };
}

export type ChartPeriod = "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL";
export const CHART_PERIODS: ChartPeriod[] = ["1M", "3M", "6M", "YTD", "1Y", "ALL"];

/** The first date a chart period covers, as of `last`; null for everything. */
export function periodStart(period: ChartPeriod, last: string): string | null {
  if (period === "ALL") return null;
  if (period === "YTD") return `${last.slice(0, 4)}-01-01`;
  const months = { "1M": 1, "3M": 3, "6M": 6, "1Y": 12 }[period];
  const d = new Date(`${last}T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() - months);
  return d.toISOString().slice(0, 10);
}

/**
 * The days a chart period shows, after the point they are measured from: the day before, or, where the account begins
 * inside the period, the money paid in on its first day. Without that point the first day's own profit or loss was left
 * out, and the chart said another return "since inception" than the figure above it.
 */
export function slicePeriod(points: NavPoint[], period: ChartPeriod): NavPoint[] {
  const last = points[points.length - 1]?.date;
  if (!last) return [];
  const start = periodStart(period, last);
  const from = start === null ? 0 : points.findIndex((p) => p.date >= start);
  if (from === -1) return [];
  if (from > 0) return points.slice(from - 1);
  const [first, ...rest] = points;
  if (first.ret === null) return points;
  return [{ date: first.date, value: first.flow > 0 ? first.flow : null, ret: null, flow: first.flow }, { ...first, flow: 0 }, ...rest];
}

/** Growth of 100 over the given days: the first day is the base. */
export function growthIndex(points: NavPoint[]): { date: string; index: number }[] {
  let level = 100;
  return points.map((p, i) => {
    if (i > 0 && p.ret !== null) level *= 1 + p.ret;
    return { date: p.date, index: level };
  });
}

export type MonthlyRow = { year: number; months: (number | null)[]; total: number | null };

/** Monthly net returns (percent), compounded from the daily ones, newest year first. */
export function monthlyReturns(points: NavPoint[]): MonthlyRow[] {
  const byYear = new Map<number, { growth: number[]; seen: boolean[] }>();
  for (const p of points) {
    if (p.ret === null) continue;
    const y = Number(p.date.slice(0, 4));
    const m = Number(p.date.slice(5, 7)) - 1;
    if (!byYear.has(y)) byYear.set(y, { growth: Array(12).fill(1), seen: Array(12).fill(false) });
    const row = byYear.get(y)!;
    row.growth[m] *= 1 + p.ret;
    row.seen[m] = true;
  }
  return [...byYear.entries()]
    .sort((a, b) => b[0] - a[0])
    .map(([year, { growth, seen }]) => {
      const months = growth.map((g, i) => (seen[i] ? (g - 1) * 100 : null));
      const any = seen.some(Boolean);
      const total = any ? (growth.reduce((acc, g, i) => (seen[i] ? acc * g : acc), 1) - 1) * 100 : null;
      return { year, months, total };
    });
}

/** The deepest fall from a peak (percent, ≤ 0) over the given days. */
export function maxDrawdown(points: NavPoint[]): number | null {
  const idx = growthIndex(points);
  if (idx.length < 2) return null;
  let peak = idx[0].index;
  let worst = 0;
  for (const { index } of idx) {
    peak = Math.max(peak, index);
    worst = Math.min(worst, index / peak - 1);
  }
  return worst * 100;
}

// ── capital activity, statements, letters, the partner ──────────────────────
export type TxnKind = "call" | "contribution" | "redemption" | "distribution" | "other";
export type Txn = {
  id: string;
  fundId: string | null;
  fundName: string | null;
  kind: TxnKind;
  label: string;
  amount: number | null;
  date: string | null;
  note: string | null;
  /** What a payout was made of; null for any other line, and from a server that does not say. */
  fromProfit: number | null;
  fromCapital: number | null;
};

const TXN_LABELS: Record<TxnKind, string> = {
  call: "Payment requested (capital call)",
  contribution: "Payment received",
  redemption: "Withdrawal (redemption)",
  distribution: "Paid back to you (distribution)",
  other: "Activity",
};

export function readTransactions(v: unknown): Txn[] {
  return list(v, "transactions", "activity")
    .map((r, i) => {
      const t = (str(first(r, "type", "kind")) ?? "").toLowerCase();
      const kind: TxnKind = t === "call" || t === "contribution" || t === "redemption" || t === "distribution" ? t : "other";
      const amount = num(first(r, "amount", "value"));
      return {
        id: str(first(r, "id")) ?? `t${i}`,
        fundId: str(first(r, "fund_id")),
        fundName: str(first(r, "fund_name")),
        kind,
        label: kind === "other" && t ? t.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : TXN_LABELS[kind],
        amount: amount === null ? null : Math.abs(amount),
        date: isoDate(first(r, "date", "effective_date", "ts")),
        note: str(first(r, "note", "memo")),
        fromProfit: num(r.from_profit),
        fromCapital: num(r.from_capital),
      };
    })
    .sort((a, b) => ((a.date ?? "") < (b.date ?? "") ? 1 : (a.date ?? "") > (b.date ?? "") ? -1 : 0));
}

export const STATEMENT_PERIOD = /^\d{4}(?:-(?:0[1-9]|1[0-2]|Q[1-4]|H[12]))?$/;

export type Statement = { period: string; fundId: string | null; fundName: string | null; issued: string | null; href: string };

/** Statements, newest first. The download link is always built here, never taken from the answer. */
export function readStatements(v: unknown): Statement[] {
  return list(v, "statements")
    .map((r) => {
      const period = str(first(r, "period", "month"));
      const fundId = str(first(r, "fund_id"));
      if (!period || !STATEMENT_PERIOD.test(period)) return null;
      const safeFund = fundId && /^[A-Za-z0-9_-]{1,64}$/.test(fundId) ? fundId : null;
      return {
        period,
        fundId: safeFund,
        fundName: str(first(r, "fund_name")),
        issued: isoDate(first(r, "issued", "generated_at", "date", "created")),
        href: `/api/investor-proxy/statements/${period}.pdf${safeFund ? `?fund_id=${encodeURIComponent(safeFund)}` : ""}`,
      };
    })
    .filter((s): s is Statement => s !== null)
    .sort((a, b) => (a.period < b.period ? 1 : a.period > b.period ? -1 : 0));
}

export type Letter = { id: string; title: string; body: string; date: string | null; fundId: string | null; fundName: string | null };

export function readLetters(v: unknown): Letter[] {
  return list(v, "updates", "letters")
    .map((r, i) => ({
      id: str(first(r, "id")) ?? `u${i}`,
      title: str(first(r, "title", "subject")) ?? "Letter to partners",
      body: typeof r.body === "string" ? r.body : str(first(r, "text", "content")) ?? "",
      date: isoDate(first(r, "date", "published", "created")),
      fundId: str(first(r, "fund_id")),
      fundName: str(first(r, "fund_name")),
    }))
    .sort((a, b) => ((a.date ?? "") < (b.date ?? "") ? 1 : (a.date ?? "") > (b.date ?? "") ? -1 : 0));
}

/** "Dear partners,\n\nThe quarter…" into paragraphs; the text is shown as text, never as markup. */
export function paragraphs(body: string): string[] {
  return body
    .replace(/\r\n?/g, "\n")
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
}

export type CheckStatus = "complete" | "pending" | "in_review" | "not_applicable";
export type Check = { key: string; label: string; status: CheckStatus; date: string | null; plain: string | null };

/** The onboarding checklist of docs/FUND_ACCOUNTING.md, in its order. */
export const CHECKLIST: [string, string][] = [
  ["eligibility", "Eligibility and ticket size confirmed"],
  ["pan", "PAN"],
  ["identity_proof", "Identity proof"],
  ["address_proof", "Address proof"],
  ["bank_proof", "Bank account proof"],
  ["photograph", "Photograph"],
  ["fatca_crs", "FATCA / CRS self-certification"],
  ["pep_sanctions", "PEP and sanctions screening"],
  ["risk_profile", "Risk profile"],
  ["nominee", "Nominee"],
  ["fee_schedule", "Fee schedule acknowledged"],
  ["offering_document", "Offering document acknowledged"],
  ["subscription_agreement", "Subscription / contribution agreement signed"],
  ["side_letter", "Side letter"],
];

function slug(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
}

function knownKey(raw: string): string | null {
  const s = slug(raw);
  for (const [key, label] of CHECKLIST) {
    if (s === key || s === slug(label) || s.startsWith(key) || slug(label).startsWith(s)) return key;
  }
  const aliases: Record<string, string> = {
    kyc_pan: "pan", id_proof: "identity_proof", identity: "identity_proof", address: "address_proof", bank: "bank_proof",
    bank_account_proof: "bank_proof", photo: "photograph", fatca: "fatca_crs", crs: "fatca_crs", pep: "pep_sanctions",
    sanctions: "pep_sanctions", fee_schedule_acknowledged: "fee_schedule", offering_doc: "offering_document",
    subscription: "subscription_agreement", contribution_agreement: "subscription_agreement",
  };
  return aliases[s] ?? null;
}

function readStatus(v: unknown): CheckStatus {
  if (v === true) return "complete";
  const s = (str(v) ?? "").toLowerCase();
  if (["complete", "completed", "done", "verified", "received", "signed", "yes", "ok", "acknowledged", "approved"].includes(s)) return "complete";
  if (["in_review", "review", "submitted", "under_review", "in progress", "in_progress"].includes(s)) return "in_review";
  if (["n/a", "na", "not_applicable", "not applicable", "none", "waived"].includes(s)) return "not_applicable";
  return "pending";
}

/** The checklist from `/me` (a list or a map), in the documented order; unknown items keep their own label. */
export function readChecklist(v: unknown): Check[] {
  const entries: Check[] = [];
  const asMap = obj(v);
  const rows = Array.isArray(v) ? list(v) : asMap && !Array.isArray(asMap.items) ? null : list(v, "items");
  if (rows) {
    for (const r of rows) {
      const name = str(first(r, "key", "item", "name", "label")) ?? "";
      if (!name) continue;
      const key = knownKey(name) ?? slug(name);
      const label = CHECKLIST.find(([k]) => k === key)?.[1] ?? str(first(r, "label", "item", "name")) ?? name;
      entries.push({ key, label, status: readStatus(first(r, "status", "done", "complete")), date: isoDate(first(r, "date", "completed_at", "updated")), plain: str(first(r, "plain", "description")) });
    }
  } else if (asMap) {
    for (const [name, val] of Object.entries(asMap)) {
      const o = obj(val);
      const key = knownKey(name) ?? slug(name);
      const label = CHECKLIST.find(([k]) => k === key)?.[1] ?? name.replace(/_/g, " ");
      entries.push({ key, label, status: readStatus(o ? first(o, "status", "done", "complete") : val), date: o ? isoDate(first(o, "date", "completed_at")) : null, plain: o ? str(first(o, "plain", "description")) : null });
    }
  }
  const order = (k: string) => {
    const i = CHECKLIST.findIndex(([key]) => key === k);
    return i === -1 ? CHECKLIST.length : i;
  };
  return entries.sort((a, b) => order(a.key) - order(b.key));
}

export type Me = { name: string; username: string | null; type: string | null; status: string | null; since: string | null; checklist: Check[] };

/**
 * The Documents card's figures from the real checklist: an item counts once it is complete or
 * marked not needed. `complete` is true only when the server sent the checklist and every item
 * is settled: the portal never says "complete" on the strength of the investor's status alone.
 */
export function onboardingProgress(items: Check[]): { settled: number; total: number; complete: boolean; pending: Check[] } {
  const settled = items.filter((c) => c.status === "complete" || c.status === "not_applicable").length;
  const pending = items.filter((c) => c.status === "pending" || c.status === "in_review");
  return { settled, total: items.length, complete: items.length > 0 && pending.length === 0, pending };
}

export function readMe(v: unknown): Me {
  const r = obj(v) ?? {};
  const inv = obj(first(r, "investor")) ?? r;
  return {
    name: str(first(inv, "display_name", "name", "full_name")) ?? str(first(r, "username")) ?? "Partner",
    username: str(first(r, "username")) ?? str(first(inv, "username")),
    type: str(first(inv, "type", "investor_type")),
    status: str(first(inv, "status")),
    since: isoDate(first(inv, "since", "created", "onboarded")),
    checklist: readChecklist(first(inv, "onboarding", "checklist", "onboarding_checklist") ?? first(r, "onboarding", "checklist")),
  };
}

/**
 * Fees on the first day in the fund are a single day's management-fee accrual: shown as such,
 * never as "fees paid" next to a return that looks like a loss. `days` is the number of days
 * the account has been booked (its daily rows).
 */
export function dayOneFees(days: number, mgmtFees: number | null, perfFees: number | null): { dayOne: boolean; note: string | null } {
  if (days > 1) return { dayOne: false, note: null };
  const perf = perfFees ?? 0;
  const mgmt = mgmtFees ?? 0;
  if (perf > 0.005) return { dayOne: false, note: null };
  return {
    dayOne: true,
    note: mgmt > 0.005
      ? "This is your first day in the fund: the management fee so far is one day's accrual, and no performance fee has been charged."
      : "This is your first day in the fund: no fees have been charged yet. The management fee accrues a little each day from today.",
  };
}

/** A friendly greeting for the time of day in India. */
export function greeting(nowMs: number): string {
  const h = new Date(nowMs + 5.5 * 3600_000).getUTCHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
