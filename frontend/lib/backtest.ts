/**
 * Imported backtests (app/backtests.py) on the Analytics page: the import's checks and the
 * day-by-day comparison with real-money trading. The figures are the owner's own backtest
 * rows; nothing here makes one up.
 */

export const MAX_IMPORT_BYTES = 1_800_000; // the server's limit; the dashboard relay takes bodies up to 2 MB

export interface BacktestMeta {
  id: number;
  name: string;
  source_note: string;
  created_ts: string;
  created_by?: string | null;
  trades_count: number;
  first_day: string | null;
  last_day: string | null;
  net: number | null;
}

export interface BacktestTrade {
  date: string;
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  qty: number;
  pnl: number;
  reason: string | null;
}

export interface ImportIssue {
  row: number;
  field?: string;
  message: string;
}

export interface BacktestPreview {
  format: "csv" | "json";
  rows: number;
  valid: number;
  ok: boolean;
  errors: ImportIssue[];
  error_count: number;
  warnings: ImportIssue[];
  warning_count: number;
  sample: BacktestTrade[];
  summary: { trades: number; days: number; first_day: string | null; last_day: string | null; net: number; wins: number; losses: number; win_rate: number | null; average: number | null };
  daily: { day: string; trades: number; net: number }[];
  duplicate_of?: { id: number; name: string } | null;
  stored: boolean;
  id?: number;
}

export interface CompareDay {
  day: string;
  live: number | null;
  live_trades: number;
  backtest: number | null;
  backtest_trades: number;
  difference: number;
  live_cumulative: number;
  backtest_cumulative: number;
}

export interface BacktestCompare {
  backtest: BacktestMeta;
  days: CompareDay[];
  overlap: { from: string; to: string } | null;
  totals: {
    live: number;
    backtest: number;
    difference: number;
    days_both: number;
    days_live_only: number;
    days_backtest_only: number;
    same_direction_days: number;
  } | null;
  note: string | null;
}

/** "csv" or "json" from the file name, else from the first character of its text. */
export function detectFormat(name: string, text: string): "csv" | "json" {
  if (/\.json$/i.test(name)) return "json";
  if (/\.(csv|txt)$/i.test(name)) return "csv";
  const head = text.trimStart().charAt(0);
  return head === "[" || head === "{" ? "json" : "csv";
}

/** Why a file cannot be sent at all, or null. Bytes, as the server counts them. */
export function fileProblem(bytes: number): string | null {
  if (bytes === 0) return "The file is empty.";
  if (bytes > MAX_IMPORT_BYTES) return `The file is ${(bytes / 1_000_000).toFixed(1)} MB; the limit is ${(MAX_IMPORT_BYTES / 1_000_000).toFixed(1)} MB. Split it into two imports.`;
  return null;
}

/** The two cumulative lines on one scale, for the chart: [min, max] over both, with zero included. */
export function cumulativeRange(days: CompareDay[]): [number, number] {
  const vals = days.flatMap((d) => [d.live_cumulative, d.backtest_cumulative, 0]);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  return lo === hi ? [lo - 1, hi + 1] : [lo, hi];
}

/** An SVG path through one cumulative series, days evenly spaced across the width. */
export function cumulativePath(days: CompareDay[], key: "live_cumulative" | "backtest_cumulative", width: number, height: number): string {
  if (!days.length) return "";
  const [lo, hi] = cumulativeRange(days);
  const x = (i: number) => (days.length < 2 ? width / 2 : (i / (days.length - 1)) * width);
  const y = (v: number) => height - ((v - lo) / (hi - lo)) * height;
  return days.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join(" ");
}
