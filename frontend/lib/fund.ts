/**
 * The fund books (docs/FUND_ACCOUNTING.md), as the management control center reads them.
 *
 * Every answer from /api/fund/* is normalised here, at the point it arrives, the same way
 * lib/algos.ts treats the algorithm registry: the dashboard redeploys on every push while the
 * VM moves only when the owner updates it, so for a while the two can disagree on a field's
 * name or nesting. A reader that tolerates both shapes degrades to a dash instead of a blank page.
 *
 * Units. Fields the contract names `*_pct` are percentages (2 means 2 %); everything below is
 * kept as a fraction (0.02) so lib/format.ts's percent() and signedPercent() read it directly.
 * Money arrives as a number or as a Decimal string ("1234.56"); both read as a number.
 *
 * Pure (no React, no `@/` imports): the tests import it directly.
 */

import { readPartnerMoney, readPartners, sumPartnerMoney, type PartnerMoney, type Partners } from "./partnerMoney.ts";

// ── readers ─────────────────────────────────────────────────────────────────

type Raw = Record<string, unknown>;

export function isObj(v: unknown): v is Raw {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** A number from a number or a numeric string (Decimals often travel as strings); otherwise null. */
export function num(v: unknown): number | null {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
  return null;
}

/** A `*_pct` value (percent) as a fraction. */
export function pct(v: unknown): number | null {
  const n = num(v);
  return n === null ? null : n / 100;
}

export function str(v: unknown): string | null {
  if (typeof v === "string") return v;
  if (typeof v === "number" && Number.isFinite(v)) return String(v);
  return null;
}

/** The first of `keys` that is present on `o`. */
export function pick(o: unknown, ...keys: string[]): unknown {
  if (!isObj(o)) return undefined;
  for (const k of keys) if (o[k] !== undefined && o[k] !== null) return o[k];
  return undefined;
}

/** A list that may come bare or wrapped (`[...]` or `{funds: [...]}`). */
export function listOf(raw: unknown, ...keys: string[]): unknown[] {
  if (Array.isArray(raw)) return raw;
  for (const k of [...keys, "items", "rows", "data"]) {
    const v = pick(raw, k);
    if (Array.isArray(v)) return v;
  }
  return [];
}

// ── shared shapes ───────────────────────────────────────────────────────────

export interface PeriodFigure {
  pnl: number | null;
  /** Fraction (0.012 = 1.2 %). */
  ret: number | null;
}

export interface Periods {
  day: PeriodFigure;
  mtd: PeriodFigure;
  ytd: PeriodFigure;
  itd: PeriodFigure;
}

export const PERIOD_KEYS = ["day", "mtd", "ytd", "itd"] as const;
export type PeriodKey = (typeof PERIOD_KEYS)[number];
export const PERIOD_LABEL: Record<PeriodKey, string> = { day: "Today", mtd: "MTD", ytd: "YTD", itd: "Since inception" };

function readPeriod(o: unknown, key: PeriodKey): PeriodFigure {
  const nested = pick(o, key) ?? pick(pick(o, "returns", "periods"), key);
  if (isObj(nested)) {
    return { pnl: num(pick(nested, "pnl", "pnl_abs", "amount")), ret: pct(pick(nested, "return_pct", "ret_pct", "pct")) };
  }
  return {
    pnl: num(pick(o, `${key}_pnl`)),
    ret: pct(pick(o, `${key}_return_pct`, `${key}_ret_pct`, `${key}_pct`)),
  };
}

export function readPeriods(o: unknown): Periods {
  return { day: readPeriod(o, "day"), mtd: readPeriod(o, "mtd"), ytd: readPeriod(o, "ytd"), itd: readPeriod(o, "itd") };
}

/** The investors' returns after every fee (`net_returns`), when the server sends them. */
export function readNetPeriods(o: unknown): Periods | null {
  const n = pick(o, "net_returns");
  return isObj(n) ? readPeriods(n) : null;
}

export interface FeeSplit {
  /** Management fee is taken daily on the books, so it has no "accrued" balance as built. */
  mgmtAccrued: number | null;
  mgmtCollected: number | null;
  mgmtYtd: number | null;
  perfAccrued: number | null;
  perfCollected: number | null;
  perfYtd: number | null;
  /** Fees collected and kept in the fund until paid out with a fee payment. */
  managerBalance: number | null;
  paidOut: number | null;
}

export function readFees(o: unknown): FeeSplit {
  const f = pick(o, "fees") ?? o;
  const mg = pick(f, "management", "mgmt");
  const pf = pick(f, "performance", "perf");
  return {
    mgmtAccrued: num(pick(f, "mgmt_accrued", "mgmt_fee_accrued", "management_accrued") ?? pick(mg, "accrued")),
    mgmtCollected: num(pick(f, "mgmt_collected", "mgmt_fee_collected", "management_collected") ?? pick(mg, "collected_itd", "collected")),
    mgmtYtd: num(pick(mg, "collected_ytd")),
    perfAccrued: num(pick(f, "perf_accrued", "perf_fee_accrued", "performance_accrued") ?? pick(pf, "accrued")),
    perfCollected: num(
      pick(f, "perf_collected", "perf_fee_collected", "perf_crystallized", "performance_collected") ??
        pick(pf, "collected_itd", "collected", "crystallized"),
    ),
    perfYtd: num(pick(pf, "collected_ytd")),
    managerBalance: num(pick(f, "manager_balance")),
    paidOut: num(pick(f, "paid_out")),
  };
}

// ── funds ───────────────────────────────────────────────────────────────────

export type Crystallization = "annual" | "quarterly";
export type FeeBasis = "nav" | "committed";

export interface FundTerms {
  /** Fractions: 0.02 is 2 %. */
  mgmtFee: number | null;
  perfFee: number | null;
  hurdle: number | null;
  hwm: boolean;
  crystallization: Crystallization;
  mgmtFeeBasis: FeeBasis;
  /** Annual periods end with this month (3: the Indian financial year, March). */
  yearEndMonth: number;
}

export const DEFAULT_TERMS: FundTerms = {
  mgmtFee: 0.02,
  perfFee: 0.2,
  hurdle: 0,
  hwm: true,
  crystallization: "annual",
  mgmtFeeBasis: "nav",
  yearEndMonth: 3,
};

export function readTerms(o: unknown): FundTerms {
  const t = pick(o, "terms") ?? o;
  const cr = str(pick(t, "crystallization", "crystallisation"));
  const basis = str(pick(t, "mgmt_fee_basis", "fee_basis", "basis"));
  const hwm = pick(t, "hwm", "high_water_mark", "hwm_enabled");
  return {
    mgmtFee: pct(pick(t, "mgmt_fee_pct", "management_fee_pct")),
    perfFee: pct(pick(t, "perf_fee_pct", "performance_fee_pct")),
    hurdle: pct(pick(t, "hurdle_pct", "hurdle")),
    hwm: hwm === undefined ? true : Boolean(hwm),
    crystallization: cr === "quarterly" ? "quarterly" : "annual",
    mgmtFeeBasis: basis === "committed" ? "committed" : "nav",
    yearEndMonth: num(pick(t, "year_end_month")) ?? 3,
  };
}

/** The terms as the backend takes them (percent units). */
export function termsPayload(t: FundTerms): Raw {
  const p = (v: number | null) => (v === null ? null : Math.round(v * 1e8) / 1e6);
  return {
    mgmt_fee_pct: p(t.mgmtFee),
    perf_fee_pct: p(t.perfFee),
    hurdle_pct: p(t.hurdle),
    hwm: t.hwm,
    crystallization: t.crystallization,
    mgmt_fee_basis: t.mgmtFeeBasis,
    year_end_month: t.yearEndMonth,
  };
}

/** "2 / 20": the management and performance fees the way the industry says them. */
export function feeTermsLabel(t: Pick<FundTerms, "mgmtFee" | "perfFee">): string {
  const f = (v: number | null) => (v === null ? "—" : String(Math.round(v * 10000) / 100));
  return `${f(t.mgmtFee)} / ${f(t.perfFee)}`;
}

export interface FundSummary {
  id: string;
  name: string;
  status: string;
  inception: string | null;
  terms: FundTerms;
  nav: number | null;
  committed: number | null;
  called: number | null;
  contributed: number | null;
  uncalled: number | null;
  distributed: number | null;
  periods: Periods;
  /** After every fee (the investors' value), when the server sends it. */
  net: Periods | null;
  fees: FeeSplit;
  algoIds: string[];
  investorCount: number | null;
  /** The investors' capital and the manager's balance inside the NAV. */
  investorCapital: number | null;
  managerBalance: number | null;
  asOf: string | null;
  /** Recent NAV closes, oldest first, when the server sends them (for a sparkline). */
  spark: number[];
  /** Test data: badged TEST, never in any firm total. */
  isTest: boolean;
  /** Of its algorithms, the ones that have only ever run on paper: nothing of them is in the figures. */
  paperAlgoIds: string[];
  /** Who has what in it; null from a server that does not send it. */
  partners: Partners | null;
}

/** Every algorithm of this fund runs on paper and no money was ever booked to it: there is nothing real in it. */
export function paperOnly(f: Pick<FundSummary, "algoIds" | "paperAlgoIds" | "nav">): boolean {
  return f.algoIds.length > 0 && f.algoIds.every((a) => f.paperAlgoIds.includes(a)) && !f.nav;
}

function readIds(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v
    .map((x) => (isObj(x) ? str(pick(x, "algo_id", "id")) : str(x)))
    .filter((x): x is string => Boolean(x));
}

function readSpark(v: unknown): number[] {
  if (!Array.isArray(v)) return [];
  return v.map((x) => (isObj(x) ? num(pick(x, "nav", "value", "equity")) : num(x))).filter((x): x is number => x !== null);
}

function countOf(v: unknown): number | null {
  return Array.isArray(v) ? v.length : num(v);
}

/** GET /fund/funds/{id} answers {fund, summary}; the list answers summaries. */
export function readFundDetail(raw: unknown): FundSummary {
  const f = pick(raw, "fund");
  const s = pick(raw, "summary");
  const partners = pick(raw, "partners");
  return readFund(isObj(f) || isObj(s) ? { ...(isObj(f) ? f : {}), ...(isObj(s) ? s : {}), ...(isObj(partners) ? { partners } : {}) } : raw);
}

export function readFund(o: unknown): FundSummary {
  const committed = num(pick(o, "committed"));
  const called = num(pick(o, "called"));
  return {
    id: str(pick(o, "id", "fund_id")) ?? "",
    name: str(pick(o, "name")) ?? "Unnamed fund",
    status: str(pick(o, "status")) ?? "active",
    inception: str(pick(o, "inception", "inception_date")),
    terms: readTerms(o),
    nav: num(pick(o, "nav", "aum", "value")),
    committed,
    called,
    contributed: num(pick(o, "contributed")),
    uncalled: num(pick(o, "uncalled")) ?? (committed !== null && called !== null ? committed - called : null),
    distributed: num(pick(o, "distributed")),
    periods: readPeriods(o),
    net: readNetPeriods(o),
    fees: readFees(o),
    algoIds: readIds(pick(o, "algos", "algo_ids")),
    investorCount: countOf(pick(o, "investors", "investor_count", "n_investors")),
    investorCapital: num(pick(o, "investor_capital")),
    isTest: Boolean(pick(o, "is_test")),
    managerBalance: num(pick(o, "manager_balance")),
    asOf: str(pick(o, "as_of")),
    spark: readSpark(pick(o, "spark", "nav_spark", "sparkline", "nav_series")),
    paperAlgoIds: readIds(pick(o, "paper_algos")),
    partners: readPartners(pick(o, "partners")),
  };
}

// ── overview ────────────────────────────────────────────────────────────────

export interface FirmTotals {
  asOf: string | null;
  aum: number | null;
  committed: number | null;
  called: number | null;
  contributed: number | null;
  uncalled: number | null;
  distributed: number | null;
  periods: Periods;
  net: Periods | null;
  fees: FeeSplit;
  investorCount: number | null;
  investorCapital: number | null;
  /** The fee-exempt house account's share of investor capital. */
  houseCapital: number | null;
  /** Equity of algorithms in no fund: the firm's own trading money, never part of AUM. */
  proprietaryCapital: number | null;
  proprietaryAlgos: number | null;
  /** How many algorithms have only ever run on paper: their money is in no figure here. Null from a server that does
   *  not say, whose figures may still hold paper money. */
  paperAlgos: number | null;
}

export interface AlgoSummary {
  algoId: string;
  name: string | null;
  fundId: string | null;
  equity: number | null;
  dayPnl: number | null;
  /** Fraction. */
  dayRet: number | null;
  /** Current drawdown from the peak, a fraction (negative or zero). */
  drawdown: number | null;
  maxDrawdown: number | null;
  spark: number[];
  itdRet: number | null;
  lastSession: string | null;
  /** It has only ever run on paper: these are its paper account's figures. Null from a server that does not say. */
  paper: boolean | null;
}

export type Severity = "critical" | "warning" | "info";

export interface FundAlert {
  id: string;
  kind: string;
  severity: Severity;
  message: string;
  date: string | null;
  fundId: string | null;
  investorId: string | null;
  algoId: string | null;
  amount: number | null;
}

export interface Overview {
  firm: FirmTotals;
  funds: FundSummary[];
  algos: AlgoSummary[];
  alerts: FundAlert[];
}

function negDrawdown(v: number | null): number | null {
  // A drawdown is a fall: shown as a negative fraction whichever sign the server used.
  return v === null ? null : -Math.abs(v);
}

export function readAlgoSummary(o: unknown): AlgoSummary {
  const dd = pick(o, "drawdown_pct", "dd_pct", "current_drawdown_pct");
  return {
    algoId: str(pick(o, "algo_id", "id")) ?? "",
    name: str(pick(o, "name", "display_name")),
    fundId: str(pick(o, "fund_id")),
    equity: num(pick(o, "equity", "nav", "balance")),
    dayPnl: num(pick(o, "day_pnl", "today_pnl", "pnl_today")) ?? readPeriod(o, "day").pnl,
    dayRet: pct(pick(o, "day_return_pct", "today_return_pct")) ?? readPeriod(o, "day").ret,
    drawdown: negDrawdown(dd !== undefined ? pct(dd) : num(pick(o, "drawdown"))),
    maxDrawdown: negDrawdown(pct(pick(o, "max_drawdown_pct", "max_dd_pct"))),
    spark: readSpark(pick(o, "spark", "equity_spark", "sparkline")),
    itdRet: readPeriod(o, "itd").ret,
    lastSession: str(pick(o, "last_session")),
    paper: typeof pick(o, "paper") === "boolean" ? Boolean(pick(o, "paper")) : null,
  };
}

const SEVERITY_ALIASES: Record<string, Severity> = {
  critical: "critical",
  error: "critical",
  high: "critical",
  warning: "warning",
  warn: "warning",
  medium: "warning",
  info: "info",
  low: "info",
  notice: "info",
};

/** The alert kinds the contract names, in words. Unknown kinds show their own name. */
export const ALERT_KIND_LABEL: Record<string, string> = {
  unexplained_balance_move: "Unexplained balance move",
  ledger_gap: "Unexplained balance move",
  stale_nav: "Stale NAV",
  overdue_call: "Overdue capital call",
  kyc_expiring: "KYC expiring",
  books: "Books problem",
};

export function alertKindLabel(kind: string): string {
  return ALERT_KIND_LABEL[kind] ?? kind.replace(/[_-]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function readAlert(o: unknown, i: number): FundAlert {
  const sev = (str(pick(o, "severity", "level", "state")) ?? "").toLowerCase();
  const kind = str(pick(o, "kind", "type", "code")) ?? "alert";
  return {
    id: str(pick(o, "id")) ?? `${kind}-${i}`,
    kind,
    severity: SEVERITY_ALIASES[sev] ?? "warning",
    message: str(pick(o, "message", "detail", "text", "title")) ?? alertKindLabel(kind),
    date: str(pick(o, "date", "ts", "since", "due")),
    fundId: str(pick(o, "fund_id")),
    investorId: str(pick(o, "investor_id")),
    algoId: str(pick(o, "algo_id")),
    amount: num(pick(o, "amount", "gap")),
  };
}

const SEVERITY_RANK: Record<Severity, number> = { critical: 0, warning: 1, info: 2 };

/** Worst first; within a severity, the newest first; then by message so the order is stable. */
export function sortAlerts(alerts: FundAlert[]): FundAlert[] {
  return [...alerts].sort(
    (a, b) =>
      SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] ||
      (b.date ?? "").localeCompare(a.date ?? "") ||
      a.message.localeCompare(b.message),
  );
}

export function alertCounts(alerts: FundAlert[]): Record<Severity, number> {
  const out: Record<Severity, number> = { critical: 0, warning: 0, info: 0 };
  for (const a of alerts) out[a.severity] += 1;
  return out;
}

/** Alerts about money the books cannot explain: the reconciliation light on the system strip. */
export function isReconciliationAlert(a: FundAlert): boolean {
  return /balance|ledger|reconcil|unexplained/i.test(a.kind);
}

export function readOverview(raw: unknown): Overview {
  const firmRaw = pick(raw, "firm", "totals") ?? raw;
  const committed = num(pick(firmRaw, "committed"));
  const called = num(pick(firmRaw, "called"));
  return {
    firm: {
      asOf: str(pick(raw, "as_of", "date") ?? pick(firmRaw, "as_of", "date")),
      aum: num(pick(firmRaw, "aum", "nav")),
      committed,
      called,
      contributed: num(pick(firmRaw, "contributed")),
      uncalled: num(pick(firmRaw, "uncalled")) ?? (committed !== null && called !== null ? committed - called : null),
      distributed: num(pick(firmRaw, "distributed")),
      periods: readPeriods(firmRaw),
      net: readNetPeriods(firmRaw),
      fees: readFees(firmRaw),
      investorCount: countOf(pick(firmRaw, "investors", "investor_count")),
      investorCapital: num(pick(firmRaw, "investor_capital")),
      houseCapital: num(pick(firmRaw, "house_capital")),
      proprietaryCapital: num(pick(firmRaw, "proprietary_capital")),
      proprietaryAlgos: countOf(pick(firmRaw, "proprietary_algos")),
      paperAlgos: countOf(pick(firmRaw, "paper_algos")),
    },
    funds: listOf(pick(raw, "funds")).map(readFund),
    algos: listOf(pick(raw, "algos", "algorithms")).map(readAlgoSummary),
    alerts: sortAlerts(listOf(pick(raw, "alerts")).map(readAlert)),
  };
}

// ── NAV ─────────────────────────────────────────────────────────────────────

export interface NavRow {
  date: string;
  nav: number | null;
  flows: number | null;
  grossPnl: number | null;
  mgmtFee: number | null;
  perfFeeAccrued: number | null;
  perfFeeCrystallized: number | null;
  /** Fraction. */
  netReturn: number | null;
}

export function readNavRows(raw: unknown): NavRow[] {
  return listOf(raw, "nav", "days")
    .map((o) => ({
      date: str(pick(o, "date", "day")) ?? "",
      nav: num(pick(o, "nav", "value")),
      flows: num(pick(o, "flows", "net_flows")),
      grossPnl: num(pick(o, "gross_pnl")),
      mgmtFee: num(pick(o, "mgmt_fee")),
      perfFeeAccrued: num(pick(o, "perf_fee_accrued")),
      perfFeeCrystallized: num(pick(o, "perf_fee_crystallized")),
      netReturn: pct(pick(o, "net_return_pct", "return_pct")),
    }))
    .filter((r) => r.date)
    .sort((a, b) => a.date.localeCompare(b.date));
}

// ── investors ───────────────────────────────────────────────────────────────

export const INVESTOR_TYPES = ["individual", "HUF", "company", "trust", "LLP"] as const;
export const INVESTOR_STATUSES = ["prospect", "onboarding", "active", "redeemed"] as const;
export type InvestorStatus = (typeof INVESTOR_STATUSES)[number];

export const STATUS_TONE: Record<string, "neutral" | "brand" | "good" | "warning"> = {
  prospect: "neutral",
  onboarding: "warning",
  active: "good",
  redeemed: "neutral",
};

/** The onboarding checklist, in the contract's order, with the server's keys (app/fund/models.py). */
export const CHECKLIST: { key: string; label: string }[] = [
  { key: "eligibility", label: "Eligibility and ticket size confirmed" },
  { key: "pan", label: "PAN" },
  { key: "identity", label: "Identity proof" },
  { key: "address", label: "Address proof" },
  { key: "bank", label: "Bank account proof" },
  { key: "photo", label: "Photograph" },
  { key: "fatca_crs", label: "FATCA/CRS self-certification" },
  { key: "pep_sanctions", label: "PEP and sanctions screening" },
  { key: "risk_profile", label: "Risk profile" },
  { key: "nominee", label: "Nominee" },
  { key: "fee_schedule", label: "Fee schedule acknowledged" },
  { key: "offering_document", label: "Offering document acknowledged" },
  { key: "subscription_agreement", label: "Subscription / contribution agreement signed" },
  { key: "side_letter", label: "Side letter (if any)" },
];

export const CHECKLIST_STATUSES = ["pending", "done", "na"] as const;
export type ChecklistStatus = (typeof CHECKLIST_STATUSES)[number];
export const CHECKLIST_STATUS_LABEL: Record<ChecklistStatus, string> = {
  pending: "Pending",
  done: "Done",
  na: "N/A",
};

export interface ChecklistItem {
  key: string;
  label: string;
  status: ChecklistStatus;
  date: string | null;
  by: string | null;
  /** When the document stops being valid (KYC expiring alerts come from this). */
  expires: string | null;
}

function normStatus(v: unknown): ChecklistStatus {
  const s = (str(v) ?? "").toLowerCase().replace(/[\s/-]+/g, "_");
  if (s === "done" || s === "verified" || s === "complete" || s === "completed" || s === "ok") return "done";
  if (s === "na" || s === "n_a" || s === "not_applicable") return "na";
  return "pending";
}

const squash = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

/**
 * The checklist with every contract item present, in order, whatever the server holds: a list of
 * `{key, label, status, date, by, expires}` (as built) or an object keyed by item. Items the
 * server added beyond the contract follow at the end.
 */
export function readChecklist(raw: unknown): ChecklistItem[] {
  const entries: { ids: string[]; v: unknown }[] = Array.isArray(raw)
    ? raw.map((v) => ({ ids: [str(pick(v, "key", "item", "id")), str(pick(v, "label", "name"))].filter((x): x is string => Boolean(x)), v }))
    : isObj(raw)
      ? Object.entries(raw).map(([id, v]) => ({ ids: [id], v }))
      : [];
  const used = new Set<number>();
  const find = (key: string, label: string) => {
    const i = entries.findIndex((e, j) => !used.has(j) && e.ids.some((id) => squash(id) === squash(key) || squash(id) === squash(label)));
    if (i >= 0) used.add(i);
    return i >= 0 ? entries[i].v : undefined;
  };
  const toItem = (key: string, label: string, v: unknown): ChecklistItem => ({
    key,
    label,
    status: normStatus(isObj(v) ? pick(v, "status", "state") : v),
    date: isObj(v) ? str(pick(v, "date", "at", "ts")) : null,
    by: isObj(v) ? str(pick(v, "by", "who", "checked_by")) : null,
    expires: isObj(v) ? str(pick(v, "expires", "expiry")) : null,
  });
  const known = CHECKLIST.map(({ key, label }) => toItem(key, label, find(key, label)));
  const extra = entries
    .filter((_, j) => !used.has(j))
    .filter((e) => e.ids.length)
    .map((e) => toItem(e.ids[0], e.ids[1] ?? e.ids[0], e.v));
  return [...known, ...extra];
}

/** Done or not applicable: the share of the checklist that no longer needs anything. */
export function checklistProgress(items: ChecklistItem[]): { done: number; total: number; ratio: number } {
  const total = items.length;
  const done = items.filter((i) => i.status === "done" || i.status === "na").length;
  return { done, total, ratio: total ? done / total : 0 };
}

/** One item's change as PATCH /fund/investors/{id} takes it: `{onboarding: {key: {status, expires?}}}`. */
export function checklistPatch(key: string, status: ChecklistStatus, expires?: string | null): Raw {
  return { onboarding: { [key]: { status, ...(expires ? { expires } : {}) } } };
}

export interface InvestorAccount {
  fundId: string;
  fundName: string | null;
  committed: number | null;
  called: number | null;
  contributed: number | null;
  distributed: number | null;
  /** Current value: capital less the accrued performance fee. */
  value: number | null;
  capital: number | null;
  pnl: number | null;
  /** Fraction; time-weighted since inception, after fees. */
  pnlPct: number | null;
  mgmtFeesPaid: number | null;
  perfFeesPaid: number | null;
  perfFeeAccrued: number | null;
  hwm: number | null;
  /** What the partner gave, took out, has and made, and what part of the fund that is (lib/partnerMoney.ts). */
  money: PartnerMoney;
}

function readFeesPaid(o: unknown): { mgmt: number | null; perf: number | null } {
  const fp = pick(o, "fees_paid");
  if (isObj(fp)) {
    return { mgmt: num(pick(fp, "mgmt", "management")), perf: num(pick(fp, "perf", "performance")) };
  }
  return { mgmt: num(pick(o, "mgmt_fees_paid", "mgmt_fee_paid")), perf: num(pick(o, "perf_fees_paid", "perf_fee_paid")) };
}

export function readAccount(o: unknown): InvestorAccount {
  const fees = readFeesPaid(o);
  return {
    fundId: str(pick(o, "fund_id", "id")) ?? "",
    fundName: str(pick(o, "fund_name", "fund", "name")),
    committed: num(pick(o, "committed")),
    called: num(pick(o, "called")),
    contributed: num(pick(o, "contributed")),
    distributed: num(pick(o, "distributed")),
    value: num(pick(o, "current_value", "value", "capital")),
    capital: num(pick(o, "capital")),
    pnl: num(pick(o, "pnl", "pnl_abs")),
    pnlPct: pct(pick(o, "pnl_pct", "return_pct")),
    mgmtFeesPaid: fees.mgmt,
    perfFeesPaid: fees.perf,
    perfFeeAccrued: num(pick(o, "perf_fee_accrued")),
    hwm: num(pick(o, "hwm", "high_water_mark")),
    money: readPartnerMoney(o),
  };
}

export interface Portal {
  active: boolean;
  username: string | null;
  lastLoginMs: number | null;
  invitePendingUntilMs: number | null;
}

export function readPortal(o: unknown): Portal | null {
  if (!isObj(o)) return null;
  return {
    active: Boolean(pick(o, "active")),
    username: str(pick(o, "username")),
    lastLoginMs: num(pick(o, "last_login_ms")),
    invitePendingUntilMs: num(pick(o, "invite_pending_until_ms")),
  };
}

/** Contact as the server keeps it: short named text fields. Null for an operator (owner only). */
export type Contact = Record<string, string>;

export interface Investor {
  id: string;
  name: string;
  type: string;
  status: string;
  feeExempt: boolean;
  /** One line for display ("email · phone"), null when hidden or empty. */
  contact: string | null;
  contactFields: Contact | null;
  notes: string;
  checklist: ChecklistItem[];
  committed: number | null;
  called: number | null;
  contributed: number | null;
  distributed: number | null;
  value: number | null;
  pnl: number | null;
  pnlPct: number | null;
  mgmtFeesPaid: number | null;
  perfFeesPaid: number | null;
  accounts: InvestorAccount[];
  /** Every account together; the shares only with one account (they are of one fund). */
  money: PartnerMoney;
  portal: Portal | null;
  createdAt: string | null;
  /** Test data: shown with a TEST badge, never in any total. */
  isTest: boolean;
  kyc: KycState | null;
}

/** The KYC gate (app/fund/governance.py): Active and the first contribution need `clear`. */
export interface KycState {
  complete: boolean;
  clear: boolean;
  pendingItems: string[];
  override: KycOverride | null;
  overrideRequested: KycOverride | null;
}

export interface KycOverride {
  id: string;
  reason: string;
  requestedBy: string;
  requestedAt: string;
  approvedBy: string | null;
  approvedAt: string | null;
  revokedAt: string | null;
}

export function readOverride(o: unknown): KycOverride | null {
  if (!isObj(o)) return null;
  return {
    id: str(pick(o, "id")) ?? "",
    reason: str(pick(o, "reason")) ?? "",
    requestedBy: str(pick(o, "requested_by")) ?? "",
    requestedAt: str(pick(o, "requested_ts")) ?? "",
    approvedBy: str(pick(o, "approved_by")),
    approvedAt: str(pick(o, "approved_ts")),
    revokedAt: str(pick(o, "revoked_ts")),
  };
}

function readKyc(o: unknown): KycState | null {
  if (!isObj(o)) return null;
  return {
    complete: Boolean(pick(o, "complete")),
    clear: Boolean(pick(o, "clear")),
    pendingItems: listOf(pick(o, "pending_items")).map((x) => str(x) ?? "").filter(Boolean),
    override: readOverride(pick(o, "override")),
    overrideRequested: readOverride(pick(o, "override_requested")),
  };
}

function sumOf(xs: (number | null)[]): number | null {
  const ns = xs.filter((x): x is number => x !== null);
  return ns.length ? ns.reduce((a, b) => a + b, 0) : null;
}

function contactFields(v: unknown): Contact | null {
  if (typeof v === "string") return v ? { note: v } : null;
  if (!isObj(v)) return null;
  const out: Contact = {};
  for (const [k, x] of Object.entries(v)) {
    const s = str(x);
    if (s) out[k] = s;
  }
  return Object.keys(out).length ? out : null;
}

export function readInvestor(o: unknown): Investor {
  const accounts = listOf(pick(o, "accounts", "capital_accounts")).map(readAccount);
  const agg = (k: keyof InvestorAccount, ...keys: string[]) =>
    num(pick(o, ...keys)) ?? sumOf(accounts.map((a) => a[k] as number | null));
  const fees = readFeesPaid(o);
  const contributed = agg("contributed", "contributed");
  const pnl = agg("pnl", "pnl", "pnl_abs");
  // One account: its own time-weighted return. Several: P&L over money put in.
  const ownPct = pct(pick(o, "pnl_pct", "return_pct")) ?? (accounts.length === 1 ? accounts[0].pnlPct : null);
  const cf = contactFields(pick(o, "contact"));
  return {
    id: str(pick(o, "id", "investor_id")) ?? "",
    name: str(pick(o, "name")) ?? "Unnamed investor",
    type: str(pick(o, "type", "investor_type")) ?? "individual",
    status: str(pick(o, "status")) ?? "prospect",
    feeExempt: Boolean(pick(o, "fee_exempt")),
    contact: cf ? Object.values(cf).join(" · ") : null,
    contactFields: cf,
    notes: str(pick(o, "notes")) ?? "",
    checklist: readChecklist(pick(o, "onboarding", "checklist", "onboarding_checklist")),
    committed: agg("committed", "committed"),
    called: agg("called", "called"),
    contributed,
    distributed: agg("distributed", "distributed"),
    value: agg("value", "value", "current_value"),
    pnl,
    pnlPct: ownPct ?? (pnl !== null && contributed ? pnl / contributed : null),
    mgmtFeesPaid: fees.mgmt ?? sumOf(accounts.map((a) => a.mgmtFeesPaid)),
    perfFeesPaid: fees.perf ?? sumOf(accounts.map((a) => a.perfFeesPaid)),
    accounts,
    money: sumPartnerMoney(accounts.map((a) => a.money)),
    portal: readPortal(pick(o, "portal")),
    createdAt: str(pick(o, "created", "created_at", "created_ts")),
    isTest: Boolean(pick(o, "is_test")),
    kyc: readKyc(pick(o, "kyc")),
  };
}

// ── transactions, commitments, fees, updates ────────────────────────────────

/** An investor's flows. A fee payment (the manager's balance paid out) names no investor. */
export const TXN_TYPES = ["call", "contribution", "redemption", "distribution"] as const;
export type TxnType = (typeof TXN_TYPES)[number] | "fee_payment";
/** Flows that move cash in an algorithm's account: they name the account (algo_id). */
export const CASH_TYPES = ["contribution", "redemption", "distribution", "fee_payment"];
export const TXN_LABEL: Record<string, string> = {
  fee_payment: "Fee payment to the manager",
  call: "Capital call",
  contribution: "Contribution",
  redemption: "Redemption",
  distribution: "Distribution",
  commitment: "Commitment",
  mgmt_fee: "Management fee",
  perf_fee: "Performance fee",
};

/** Money in (+1), out (-1) or neither (0, a call is a request, a commitment a promise). */
export function txnDirection(type: string): -1 | 0 | 1 {
  if (type === "contribution") return 1;
  if (type === "redemption" || type === "distribution" || type === "fee_payment" || type === "mgmt_fee" || type === "perf_fee") return -1;
  return 0;
}

export interface Txn {
  id: string;
  investorId: string | null;
  investorName: string | null;
  fundId: string | null;
  type: string;
  amount: number | null;
  date: string;
  note: string;
  algoId: string | null;
  /** Voided rows stay on the record, struck through, and count for nothing. */
  voided: boolean;
  voidReason: string | null;
  voidedBy: string | null;
  /** A payout: how much of it was profit and how much capital. Null when the server does not say. */
  fromProfit: number | null;
  fromCapital: number | null;
  /** The investor's capital in the fund after this line. */
  capitalIn: number | null;
}

export function readTxns(raw: unknown): Txn[] {
  return listOf(raw, "transactions")
    .map((o, i) => ({
      id: str(pick(o, "id")) ?? `t${i}`,
      investorId: str(pick(o, "investor_id")),
      investorName: str(pick(o, "investor_name", "investor")),
      fundId: str(pick(o, "fund_id")),
      type: str(pick(o, "type", "kind")) ?? "contribution",
      amount: num(pick(o, "amount")),
      date: str(pick(o, "date", "ts")) ?? "",
      note: str(pick(o, "note", "notes")) ?? "",
      algoId: str(pick(o, "algo_id")),
      voided: Boolean(pick(o, "voided")),
      voidReason: str(pick(o, "void_reason")),
      voidedBy: str(pick(o, "voided_by")),
      fromProfit: num(pick(o, "from_profit")),
      fromCapital: num(pick(o, "from_capital")),
      capitalIn: num(pick(o, "capital_in")),
    }))
    .sort((a, b) => b.date.localeCompare(a.date));
}

/** Sums over the live rows only: a voided transaction counts for nothing. */
export function liveTotal(txns: Txn[], type: string): number {
  return txns.filter((t) => !t.voided && t.type === type).reduce((a, t) => a + Math.abs(t.amount ?? 0), 0);
}

export interface Commitment {
  id: string | null;
  fundId: string | null;
  amount: number | null;
  date: string;
  voided: boolean;
  voidReason: string | null;
}

export function readCommitments(raw: unknown): Commitment[] {
  return listOf(raw, "commitments").map((o) => ({
    id: str(pick(o, "id")),
    fundId: str(pick(o, "fund_id")),
    amount: num(pick(o, "amount")),
    date: str(pick(o, "date")) ?? "",
    voided: Boolean(pick(o, "voided")),
    voidReason: str(pick(o, "void_reason")),
  }));
}

export interface TimelineEntry {
  date: string;
  type: string;
  amount: number | null;
  fundId: string | null;
  note: string;
  fromProfit: number | null;
  fromCapital: number | null;
  /** The capital that is in after this entry, every fund together. */
  capitalIn: number;
}

/**
 * The capital account as a story, oldest first: commitments, calls, contributions and money returned, with the capital
 * that was in after each. That is the server's figure: a payout is profit first, so one of profit alone leaves the
 * capital as it was. A server that does not send it: contributions minus everything paid out, as before.
 */
export function capitalTimeline(txns: Txn[], commitments: Commitment[]): TimelineEntry[] {
  const none = { fromProfit: null, fromCapital: null, after: null };
  const all = [
    ...commitments.filter((c) => !c.voided).map((c) => ({ date: c.date, type: "commitment", amount: c.amount, fundId: c.fundId, note: "", ...none })),
    ...txns.filter((t) => !t.voided).map((t) => ({
      date: t.date, type: t.type, amount: t.amount, fundId: t.fundId, note: t.note,
      fromProfit: t.fromProfit, fromCapital: t.fromCapital, after: t.capitalIn,
    })),
  ].sort((a, b) => a.date.localeCompare(b.date) || order(a.type) - order(b.type));
  const inFund = new Map<string | null, number>();
  return all.map(({ after, ...e }) => {
    const d = txnDirection(e.type);
    const flow = d !== 0 && e.type !== "mgmt_fee" && e.type !== "perf_fee" ? d * Math.abs(e.amount ?? 0) : 0;
    inFund.set(e.fundId, after ?? (inFund.get(e.fundId) ?? 0) + flow);
    return { ...e, capitalIn: Math.round([...inFund.values()].reduce((a, b) => a + b, 0) * 100) / 100 };
  });
}

function order(type: string): number {
  return ["commitment", "call", "contribution", "redemption", "distribution"].indexOf(type);
}

export interface FeeInvestor {
  investorId: string;
  name: string;
  feeExempt: boolean;
  mgmtItd: number | null;
  perfCrystallizedItd: number | null;
  perfAccrued: number | null;
  hwm: number | null;
}

export interface CrystallizationEvent {
  date: string;
  investorId: string | null;
  name: string | null;
  amount: number | null;
  /** period_end | redemption | distribution | manual */
  reason: string;
}

export interface FeeBook {
  fundId: string;
  name: string;
  fees: FeeSplit;
  investors: FeeInvestor[];
  crystallizations: CrystallizationEvent[];
}

/** GET /fund/fees → {funds: [{fund_id, name, terms, management, performance, manager_balance, paid_out, investors, crystallizations}]}. */
export function readFeeBooks(raw: unknown): FeeBook[] {
  return listOf(raw, "funds").map((f) => ({
    fundId: str(pick(f, "fund_id", "id")) ?? "",
    name: str(pick(f, "name")) ?? "",
    fees: readFees(f),
    investors: listOf(pick(f, "investors")).map((o) => ({
      investorId: str(pick(o, "investor_id", "id")) ?? "",
      name: str(pick(o, "name")) ?? "",
      feeExempt: Boolean(pick(o, "fee_exempt")),
      mgmtItd: num(pick(o, "mgmt_fee_itd")),
      perfCrystallizedItd: num(pick(o, "perf_fee_crystallized_itd")),
      perfAccrued: num(pick(o, "perf_fee_accrued")),
      hwm: num(pick(o, "hwm")),
    })),
    crystallizations: listOf(pick(f, "crystallizations"))
      .map((o) => ({
        date: str(pick(o, "date")) ?? "",
        investorId: str(pick(o, "investor_id")),
        name: str(pick(o, "name")),
        amount: num(pick(o, "amount")),
        reason: str(pick(o, "reason")) ?? "period_end",
      }))
      .sort((a, b) => b.date.localeCompare(a.date)),
  }));
}

export const CRYSTALLIZATION_REASON: Record<string, string> = {
  period_end: "Period end",
  redemption: "Redemption",
  distribution: "Distribution",
  manual: "Booked by the owner",
};

export type LetterStatus = "draft" | "pending_approval" | "published" | "unpublished";
export const LETTER_STATUS_LABEL: Record<LetterStatus, string> = {
  draft: "Draft",
  pending_approval: "Awaiting compliance",
  published: "Published",
  unpublished: "Withdrawn",
};

export interface Letter {
  id: string;
  title: string;
  body: string;
  fundId: string | null;
  investorId: string | null;
  date: string;
  author: string | null;
  /** Letters from before the approval step were published when written. */
  status: LetterStatus;
  editor: string | null;
  approvedBy: string | null;
}

export function readLetters(raw: unknown): Letter[] {
  return listOf(raw, "updates", "letters")
    .map((o, i) => {
      const st = str(pick(o, "status"));
      return {
        id: str(pick(o, "id")) ?? `u${i}`,
        title: str(pick(o, "title")) ?? "Untitled",
        body: str(pick(o, "body", "text")) ?? "",
        fundId: str(pick(o, "fund_id", "fund")),
        investorId: str(pick(o, "investor_id")),
        date: str(pick(o, "date", "created", "ts")) ?? "",
        author: str(pick(o, "author", "by", "created_by")),
        status: (st && st in LETTER_STATUS_LABEL ? st : "published") as LetterStatus,
        editor: str(pick(o, "updated_by")),
        approvedBy: str(pick(o, "approved_by")),
      };
    })
    .sort((a, b) => b.date.localeCompare(a.date));
}

// ── list readers (module-level, so a hook keeps one function object) ───────

export function readFunds(raw: unknown): FundSummary[] {
  return listOf(raw, "funds").map(readFund);
}

export function readInvestors(raw: unknown): Investor[] {
  return listOf(raw, "investors").map(readInvestor);
}

/** One investor's detail: the investor plus whatever the server nests beside it. */
export function readInvestorDetail(raw: unknown): {
  investor: Investor;
  commitments: Commitment[];
  transactions: Txn[];
  statements: string[] | null;
  overrides: KycOverride[];
  securityRequests: { id: string; status: string; createdMs: number | null; decidedBy: string | null }[];
} {
  const inv = pick(raw, "investor") ?? raw;
  // As built, accounts and portal sit beside the investor, not inside it.
  const merged = isObj(inv)
    ? { ...inv, accounts: pick(raw, "accounts") ?? pick(inv, "accounts"), portal: pick(raw, "portal") ?? pick(inv, "portal") }
    : inv;
  const st = pick(raw, "statements");
  return {
    investor: readInvestor(merged),
    commitments: readCommitments(pick(raw, "commitments") ?? pick(inv, "commitments") ?? []),
    transactions: readTxns(pick(raw, "transactions") ?? pick(inv, "transactions") ?? []),
    statements: Array.isArray(st)
      ? st.map((x) => (isObj(x) ? str(pick(x, "period")) : str(x))).filter((x): x is string => Boolean(x && /^\d{4}-\d{2}$/.test(x)))
      : null,
    overrides: listOf(pick(raw, "kyc_overrides")).map(readOverride).filter((x): x is KycOverride => x !== null),
    securityRequests: listOf(pick(raw, "security_requests")).map((r) => ({
      id: str(pick(r, "id")) ?? "",
      status: str(pick(r, "status")) ?? "pending",
      createdMs: num(pick(r, "created_ms")),
      decidedBy: str(pick(r, "decided_by")),
    })),
  };
}

// ── statements ──────────────────────────────────────────────────────────────

/** Every month from `first` (YYYY-MM-DD or YYYY-MM) to `today`, newest first, as YYYY-MM. */
export function statementPeriods(first: string | null, today: string, max = 36): string[] {
  const m = /^(\d{4})-(\d{2})/.exec(today);
  if (!m) return [];
  const f = first ? /^(\d{4})-(\d{2})/.exec(first) : null;
  let y = Number(m[1]);
  let mo = Number(m[2]);
  const stop = f ? Number(f[1]) * 12 + Number(f[2]) : y * 12 + mo - 11;
  const out: string[] = [];
  while (y * 12 + mo >= stop && out.length < max) {
    out.push(`${y}-${String(mo).padStart(2, "0")}`);
    mo -= 1;
    if (mo === 0) {
      mo = 12;
      y -= 1;
    }
  }
  return out;
}

const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function periodLabel(period: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(period);
  return m ? `${MONTH_NAMES[Number(m[2]) - 1]} ${m[1]}` : period;
}

// ── paths ───────────────────────────────────────────────────────────────────

const enc = encodeURIComponent;

export const fundPaths = {
  overview: "/fund/overview",
  funds: "/fund/funds",
  fund: (id: string) => `/fund/funds/${enc(id)}`,
  txn: (id: string) => `/fund/transactions/${enc(id)}`,
  txnRecord: (id: string) => `/fund/transactions/${enc(id)}/record`,
  commitment: (id: string) => `/fund/commitments/${enc(id)}`,
  me: "/fund/me",
  roles: "/fund/roles",
  role: (subject: string) => `/fund/roles/${enc(subject)}`,
  audit: "/fund/audit",
  securityRequests: "/fund/security-requests",
  securityRequest: (id: string) => `/fund/security-requests/${enc(id)}`,
  statementsRoster: (period: string) => `/fund/statements?period=${enc(period)}`,
  kycOverride: (investorId: string) => `/fund/investors/${enc(investorId)}/kyc-override`,
  kycApprove: (investorId: string, overrideId: string) => `/fund/investors/${enc(investorId)}/kyc-override/${enc(overrideId)}/approve`,
  purgeInvestor: (id: string) => `/fund/investors/${enc(id)}/purge`,
  purgeFund: (id: string) => `/fund/funds/${enc(id)}/purge`,
  letter: (id: string) => `/fund/updates/${enc(id)}`,
  letterAction: (id: string, action: "submit" | "approve" | "unpublish") => `/fund/updates/${enc(id)}/${action}`,
  login: (investorId: string) => `/fund/investors/${enc(investorId)}/login`,
  fundAlgos: (id: string) => `/fund/funds/${enc(id)}/algos`,
  fundAlgo: (id: string, algoId: string) => `/fund/funds/${enc(id)}/algos/${enc(algoId)}`,
  nav: (id: string, from?: string, to?: string) => {
    const q = new URLSearchParams();
    if (from) q.set("from", from);
    if (to) q.set("to", to);
    const s = q.toString();
    return `/fund/funds/${enc(id)}/nav${s ? `?${s}` : ""}`;
  },
  crystallize: (id: string) => `/fund/funds/${enc(id)}/crystallize`,
  fees: (fundId?: string) => `/fund/fees${fundId ? `?fund_id=${enc(fundId)}` : ""}`,
  investors: "/fund/investors",
  investor: (id: string) => `/fund/investors/${enc(id)}`,
  commitments: (id: string) => `/fund/investors/${enc(id)}/commitments`,
  invite: (id: string) => `/fund/investors/${enc(id)}/invite`,
  transactions: (filter?: { investorId?: string; fundId?: string; voided?: boolean }) => {
    const q = new URLSearchParams();
    if (filter?.voided) q.set("include_voided", "1");
    if (filter?.investorId) q.set("investor_id", filter.investorId);
    if (filter?.fundId) q.set("fund_id", filter.fundId);
    const s = q.toString();
    return `/fund/transactions${s ? `?${s}` : ""}`;
  },
  updates: "/fund/updates",
  /** `rf`: the annual risk-free rate as a fraction; `basis` net is for the firm and fund scopes. */
  analytics: (scope: string, from?: string, to?: string, opts?: { rf?: number; basis?: "gross" | "net" }) => {
    const q = new URLSearchParams({ scope });
    if (from) q.set("from", from);
    if (to) q.set("to", to);
    if (opts?.rf) q.set("rf", String(opts.rf));
    if (opts?.basis === "net") q.set("basis", "net");
    return `/fund/analytics?${q.toString()}`;
  },
  /** A browser link (the relay), not an apiGet path: the PDF downloads under its own name. */
  statementHref: (id: string, period: string) => `/api/proxy/fund/investors/${enc(id)}/statement?period=${enc(period)}`,
};

/**
 * A 404 that means the VM has no fund books at all (it predates them), not a missing fund or
 * investor. FastAPI answers an unknown route with the bare detail "Not Found"; the books' own
 * 404s name what was not found ("investor not found").
 */
export function isBooksMissing(status: number, detail: string | undefined): boolean {
  return status === 404 && (!detail || detail === "Not Found");
}
