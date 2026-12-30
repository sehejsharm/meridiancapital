/**
 * The arithmetic behind the control center's charts and tiles: analytics normalisation,
 * equity and drawdown series, the monthly heatmap and correlation buckets, the capital meter,
 * compact rupee labels for chart axes. No figure is invented here: series derived on the
 * client (an index, a drawdown, a monthly return) are compounded from the server's own daily
 * returns, and only when the server did not send them.
 *
 * Pure (no React, no `@/` imports): the tests import it directly.
 */

import { isObj, listOf, num, pct, pick, str } from "./fund.ts";
import { MASK, presenting } from "./presentation.ts";

// ── formatting ──────────────────────────────────────────────────────────────

/**
 * A rupee figure for a chart axis or a dense tile: ₹12.4 L, ₹3.21 Cr, ₹85.2 K. Masked while
 * presenting, like every money figure (lib/presentation.ts). Exact figures stay in tables and
 * tooltips, to the paisa (lib/format.ts money()).
 */
export function compactMoney(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (presenting()) return MASK;
  const a = Math.abs(value);
  const sign = value < 0 ? "−" : signed && value > 0 ? "+" : "";
  const fmt = (n: number, unit: string) => `${sign}₹${n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2)}${unit}`;
  if (a >= 1e7) return fmt(a / 1e7, " Cr");
  if (a >= 1e5) return fmt(a / 1e5, " L");
  if (a >= 1e3) return fmt(a / 1e3, " K");
  // Below a thousand, the paisa matter: ₹999.95 must not read "₹1000".
  const r = Math.round(a * 100) / 100;
  return `${sign}₹${Number.isInteger(r) ? r.toFixed(0) : r.toFixed(2)}`;
}

/** A ratio such as Sharpe or profit factor: two decimals, never masked (it carries no size). */
export function ratio(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (value === Infinity) return "∞";
  // Too large to be a reading, and toFixed would print it in scientific notation.
  if (Math.abs(value) > 1e6) return "—";
  return value.toFixed(digits);
}

/** A fee rate as people say it: 0.02 → "2%", 0.015 → "1.5%". */
export function feeRate(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${Math.round(value * 10000) / 100}%`;
}

/** A share of a whole (never a return): 0.4321 → "43.2%". Not masked: a share reveals no size. */
export function share(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value) || Math.abs(value * 100) > 999_999) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

// ── analytics ───────────────────────────────────────────────────────────────

export interface Metrics {
  /** Fractions for every return-like figure. */
  cagr: number | null;
  vol: number | null;
  sharpe: number | null;
  sortino: number | null;
  calmar: number | null;
  maxDd: number | null;
  maxDdDays: number | null;
  winRate: number | null;
  profitFactor: number | null;
  expectancy: number | null;
  bestDay: number | null;
  worstDay: number | null;
  totalReturn: number | null;
  days: number | null;
}

export interface DailyPoint {
  date: string;
  /** Fraction. */
  ret: number | null;
  /** NAV or equity on the day, when the server sends it. */
  value: number | null;
  pnl: number | null;
}

export interface MonthlyPoint {
  month: string;
  ret: number | null;
}

export interface RollingPoint {
  date: string;
  ret: number | null;
  vol: number | null;
}

export interface Correlation {
  ids: string[];
  names: string[];
  matrix: (number | null)[][];
}

export interface Attribution {
  id: string;
  name: string;
  pnl: number | null;
  share: number | null;
}

export interface Analytics {
  scope: string;
  /** An algorithm that has only ever run on paper: every figure is its paper account's. */
  paper: boolean;
  metrics: Metrics;
  daily: DailyPoint[];
  monthly: MonthlyPoint[];
  rolling: RollingPoint[];
  correlation: Correlation | null;
  attribution: Attribution[];
}

/**
 * A return-like figure: as built, the analytics answer fractions under plain names (`cagr`,
 * `volatility`: 0.012 = 1.2 %); a `*_pct` name is a percentage. A best or worst day arrives as
 * `{date, return, pnl}`.
 */
function fr(o: unknown, plain: string[], pctNames: string[]): number | null {
  const v = pick(o, ...plain);
  if (isObj(v)) return num(pick(v, "return", "return_pct"));
  if (v !== undefined) return num(v);
  return pct(pick(o, ...pctNames));
}

function readMetrics(raw: unknown): Metrics {
  const m = pick(raw, "metrics", "stats") ?? raw;
  const dd = fr(m, ["max_drawdown"], ["max_drawdown_pct", "max_dd_pct"]);
  return {
    cagr: fr(m, ["cagr"], ["cagr_pct"]),
    vol: fr(m, ["volatility", "vol"], ["volatility_pct", "vol_pct"]),
    sharpe: num(pick(m, "sharpe")),
    sortino: num(pick(m, "sortino")),
    calmar: num(pick(m, "calmar")),
    maxDd: dd === null ? null : -Math.abs(dd),
    maxDdDays: num(pick(m, "max_drawdown_duration_days", "max_drawdown_days", "max_dd_days", "max_drawdown_duration")),
    winRate: fr(m, ["win_rate"], ["win_rate_pct"]),
    profitFactor: num(pick(m, "profit_factor")),
    expectancy: num(pick(m, "expectancy", "expectancy_inr")),
    bestDay: fr(m, ["best_day"], ["best_day_pct"]),
    worstDay: fr(m, ["worst_day"], ["worst_day_pct"]),
    totalReturn: fr(m, ["total_return"], ["total_return_pct", "return_pct"]),
    days: num(pick(m, "days", "n_days")),
  };
}

function readCorrelation(raw: unknown): Correlation | null {
  const c = pick(raw, "correlation", "correlations");
  if (!c) return null;
  // {algos|ids: [...], names?: [...], matrix: [[...]]}
  const matrix = pick(c, "matrix");
  if (Array.isArray(matrix)) {
    const idsRaw = listOf(pick(c, "algos", "ids", "labels"));
    const ids = idsRaw.map((x) => (isObj(x) ? str(pick(x, "algo_id", "id")) : str(x)) ?? "");
    const namesRaw = pick(c, "names");
    const names = Array.isArray(namesRaw)
      ? namesRaw.map((x) => str(x) ?? "")
      : idsRaw.map((x, i) => (isObj(x) ? str(pick(x, "name")) : null) ?? ids[i]);
    return { ids, names, matrix: matrix.map((row) => (Array.isArray(row) ? row.map(num) : [])) };
  }
  // [{a, b, rho}] pairs
  const pairs = listOf(c, "pairs");
  if (!pairs.length) return null;
  const ids: string[] = [];
  for (const p of pairs) {
    for (const k of [str(pick(p, "a", "x", "algo_a")), str(pick(p, "b", "y", "algo_b"))]) if (k && !ids.includes(k)) ids.push(k);
  }
  const m: (number | null)[][] = ids.map((_, i) => ids.map((__, j) => (i === j ? 1 : null)));
  for (const p of pairs) {
    const i = ids.indexOf(str(pick(p, "a", "x", "algo_a")) ?? "");
    const j = ids.indexOf(str(pick(p, "b", "y", "algo_b")) ?? "");
    const v = num(pick(p, "rho", "value", "corr", "correlation"));
    if (i >= 0 && j >= 0) {
      m[i][j] = v;
      m[j][i] = v;
    }
  }
  return { ids, names: ids, matrix: m };
}

export function readAnalytics(raw: unknown, scope = ""): Analytics {
  const daily = listOf(pick(raw, "daily", "daily_returns", "days"))
    .map((o) => ({
      date: str(pick(o, "date", "day")) ?? "",
      ret: fr(o, ["return"], ["return_pct", "ret_pct", "net_return_pct"]),
      value: num(pick(o, "value", "nav", "equity")),
      pnl: num(pick(o, "pnl", "gross_pnl")),
    }))
    .filter((d) => d.date)
    .sort((a, b) => a.date.localeCompare(b.date));
  const monthlyRaw = listOf(pick(raw, "monthly", "monthly_returns", "months")).map((o) => ({
    month: (str(pick(o, "month", "period", "date")) ?? "").slice(0, 7),
    ret: fr(o, ["return"], ["return_pct", "ret_pct"]),
  }));
  const rolling = listOf(pick(raw, "rolling", "rolling_30d", "rolling30"))
    .map((o) => ({
      date: str(pick(o, "date")) ?? "",
      ret: fr(o, ["return"], ["return_pct", "ret_pct", "return_30d_pct"]),
      vol: fr(o, ["volatility"], ["vol_pct", "volatility_pct", "vol_30d_pct"]),
    }))
    .filter((r) => r.date)
    .sort((a, b) => a.date.localeCompare(b.date));
  const attribution = listOf(pick(raw, "attribution", "pnl_attribution"))
    .map((o) => ({
      id: str(pick(o, "algo_id", "id")) ?? "",
      name: str(pick(o, "name", "display_name")) ?? str(pick(o, "algo_id", "id")) ?? "",
      pnl: num(pick(o, "pnl", "amount")),
      share: fr(o, ["share"], ["share_pct", "pct"]),
    }))
    .sort((a, b) => (b.pnl ?? 0) - (a.pnl ?? 0));
  return {
    scope: str(pick(raw, "scope")) ?? scope,
    paper: pick(raw, "paper") === true,
    metrics: readMetrics(raw),
    daily,
    monthly: monthlyRaw.filter((m) => m.month).length ? monthlyRaw.filter((m) => m.month) : monthlyFromDaily(daily),
    rolling,
    correlation: readCorrelation(raw),
    attribution,
  };
}

// ── series ──────────────────────────────────────────────────────────────────

/** Growth of 100 compounded from daily returns (a missing return is a flat day). */
export function equityIndex(rets: (number | null)[], base = 100): number[] {
  let v = base;
  return rets.map((r) => {
    v *= 1 + (r ?? 0);
    return v;
  });
}

/** Each value's fall from the running peak, as a fraction (0 at a new high, negative below it). */
export function drawdownSeries(values: number[]): number[] {
  let peak = -Infinity;
  return values.map((v) => {
    peak = Math.max(peak, v);
    return peak > 0 ? v / peak - 1 : 0;
  });
}

/** The longest stretch, in points, spent below a previous peak. */
export function longestUnderwater(dd: number[]): number {
  let best = 0;
  let run = 0;
  for (const d of dd) {
    run = d < -1e-12 ? run + 1 : 0;
    best = Math.max(best, run);
  }
  return best;
}

/** A series rebased so its first value is 100: curves of different size compared on one axis. */
export function rebase(values: number[]): number[] {
  const first = values.find((v) => v !== 0 && Number.isFinite(v));
  if (first === undefined) return values.map(() => 100);
  return values.map((v) => (v / first) * 100);
}

/** Monthly returns compounded from daily ones. */
export function monthlyFromDaily(daily: DailyPoint[]): MonthlyPoint[] {
  const by = new Map<string, number>();
  const seen = new Set<string>();
  for (const d of daily) {
    const m = d.date.slice(0, 7);
    if (d.ret === null) continue;
    seen.add(m);
    by.set(m, (by.get(m) ?? 1) * (1 + d.ret));
  }
  return [...seen].sort().map((month) => ({ month, ret: (by.get(month) ?? 1) - 1 }));
}

// ── heatmaps ────────────────────────────────────────────────────────────────

/**
 * A diverging bucket from -4 (deep loss) to +4 (strong gain); 0 is flat. `scale` is the move
 * that reaches the strongest bucket (the largest absolute value on the grid, by default).
 */
export function heatBucket(value: number | null | undefined, scale: number): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  if (!(scale > 0)) return 0;
  const r = Math.max(-1, Math.min(1, value / scale));
  if (Math.abs(r) < 0.05) return 0;
  return Math.sign(r) * Math.max(1, Math.min(4, Math.ceil(Math.abs(r) * 4)));
}

export interface HeatYear {
  year: string;
  /** Twelve cells, January first; null where the month has no return. */
  months: (number | null)[];
  /** The year compounded from the months it has. */
  total: number | null;
}

/** Monthly returns laid out a year a row, newest year first. */
export function heatGrid(monthly: MonthlyPoint[]): { years: HeatYear[]; scale: number } {
  const years = new Map<string, (number | null)[]>();
  for (const m of monthly) {
    const match = /^(\d{4})-(\d{2})$/.exec(m.month);
    if (!match) continue;
    const row = years.get(match[1]) ?? Array<number | null>(12).fill(null);
    row[Number(match[2]) - 1] = m.ret;
    years.set(match[1], row);
  }
  let scale = 0;
  const out = [...years.entries()]
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([year, months]) => {
      const have = months.filter((v): v is number => v !== null);
      for (const v of have) scale = Math.max(scale, Math.abs(v));
      return { year, months, total: have.length ? have.reduce((acc, v) => acc * (1 + v), 1) - 1 : null };
    });
  return { years: out, scale };
}

/** Correlation buckets: -4..4 over -1..1, the same diverging ramp as the heatmap. */
export function corrBucket(rho: number | null | undefined): number | null {
  return heatBucket(rho, 1);
}

// ── the capital meter ───────────────────────────────────────────────────────

export interface MeterSegments {
  /** Fractions of the commitment, each 0..1, summing to at most 1. */
  contributed: number;
  /** Called but not yet received. */
  outstanding: number;
  uncalled: number;
  /** Contributions beyond what was called (paid ahead), as a fraction of the commitment. */
  overpaid: number;
}

/**
 * Committed is the whole bar; called is what was asked for, contributed what arrived, and
 * uncalled is the rest of the promise. Bad or missing figures give an empty bar, never NaN.
 */
export function meterSegments(committed: number | null, called: number | null, contributed: number | null): MeterSegments {
  const empty = { contributed: 0, outstanding: 0, uncalled: 0, overpaid: 0 };
  if (!committed || committed <= 0) return empty;
  const clamp = (v: number) => Math.max(0, Math.min(1, v));
  const cl = clamp((called ?? 0) / committed);
  const co = clamp((contributed ?? 0) / committed);
  const paid = Math.min(co, cl);
  const r = (v: number) => Math.round(v * 1e9) / 1e9;
  return {
    contributed: r(paid),
    outstanding: r(cl - paid),
    uncalled: r(clamp(1 - Math.max(cl, co))),
    overpaid: r(Math.max(0, co - cl)),
  };
}

// ── axes ────────────────────────────────────────────────────────────────────

/** Round gridline values (1, 2, 2.5 or 5 times a power of ten) inside [min, max]. */
export function niceTicks(min: number, max: number, target = 4): number[] {
  const span = max - min;
  if (!(span > 0) || !Number.isFinite(span)) return [];
  const pow = 10 ** Math.floor(Math.log10(span / target));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => span / s <= target + 1) ?? 10 * pow;
  const out: number[] = [];
  for (let k = Math.ceil(min / step); k * step <= max + step * 1e-9; k++) out.push(k * step + 0);
  return out;
}

/** "YYYY-MM-DD" a number of days before `iso` (calendar days, no time zone involved). */
export function daysBefore(iso: string, days: number): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d) - days * 86_400_000);
  return t.toISOString().slice(0, 10);
}

/**
 * Several dated series on one date axis (the union of their dates), each carried forward over
 * days it has no value for (weekends and holidays carry the previous close: no P&L), null
 * before its first value. `total` is the sum across series where at least one has a value.
 */
export function alignSeries(list: { date: string; value: number | null }[][]): {
  dates: string[];
  values: (number | null)[][];
  total: (number | null)[];
} {
  const dates = [...new Set(list.flatMap((s) => s.map((p) => p.date)))].filter(Boolean).sort();
  const values = list.map((s) => {
    const by = new Map(s.filter((p) => p.value !== null).map((p) => [p.date, p.value as number]));
    let last: number | null = null;
    return dates.map((d) => {
      if (by.has(d)) last = by.get(d) as number;
      return last;
    });
  });
  const total = dates.map((_, i) => {
    const have = values.map((v) => v[i]).filter((v): v is number => v !== null);
    return have.length ? have.reduce((a, b) => a + b, 0) : null;
  });
  return { dates, values, total };
}

/**
 * Trailing-window return (compounded) and annualised volatility (sample standard deviation
 * × √252) over the last `window` daily returns, from the first day a full window exists.
 */
export function rollingFromDaily(daily: DailyPoint[], window = 30): RollingPoint[] {
  const out: RollingPoint[] = [];
  const rets = daily.map((d) => d.ret ?? 0);
  for (let i = window - 1; i < daily.length; i++) {
    const w = rets.slice(i - window + 1, i + 1);
    const growth = w.reduce((acc, r) => acc * (1 + r), 1) - 1;
    const mean = w.reduce((a, b) => a + b, 0) / window;
    const variance = w.reduce((a, r) => a + (r - mean) ** 2, 0) / (window - 1);
    out.push({ date: daily[i].date, ret: growth, vol: Math.sqrt(variance) * Math.sqrt(252) });
  }
  return out;
}

/**
 * Figures the server left out that its own daily returns settle exactly: total return, the
 * deepest drawdown and how long it lasted, the best and worst day. Never a ratio that depends
 * on a convention (risk-free rate, trade-level win rate): those come from the server or not at all.
 */
export function withFallbacks(m: Metrics, daily: DailyPoint[]): Metrics {
  const rets = daily.map((d) => d.ret).filter((r): r is number => r !== null);
  if (!rets.length) return m;
  const idx = equityIndex(daily.map((d) => d.ret));
  const dd = drawdownSeries([100, ...idx]);
  return {
    ...m,
    totalReturn: m.totalReturn ?? idx[idx.length - 1] / 100 - 1,
    maxDd: m.maxDd ?? Math.min(0, ...dd),
    maxDdDays: m.maxDdDays ?? longestUnderwater(dd),
    bestDay: m.bestDay ?? Math.max(...rets),
    worstDay: m.worstDay ?? Math.min(...rets),
    days: m.days ?? rets.length,
  };
}

/** The start date for a range button, from today (IST date). */
export function rangeStart(range: "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL", today: string): string | undefined {
  if (range === "ALL") return undefined;
  if (range === "YTD") return `${today.slice(0, 4)}-01-01`;
  return daysBefore(today, { "1M": 30, "3M": 91, "6M": 182, "1Y": 365 }[range]);
}
