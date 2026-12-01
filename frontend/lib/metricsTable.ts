/**
 * The Reports page's "Selected period / Since inception" table. The rows come
 * from the server (summary.metric_rows, the list the CSV and PDF print), so the
 * page, the CSV and the PDF show the same figures in the same order.
 */
import { dayLabel, money } from "./format.ts";

export type MetricKind = "money" | "pct" | "ratio" | "int";

export function metricCell(v: unknown, kind: MetricKind): string {
  if (v == null || typeof v !== "number" || !Number.isFinite(v)) return "—";
  if (kind === "money") return money(v);
  if (kind === "pct") return `${v.toFixed(2)}%`;
  if (kind === "ratio") return v.toFixed(2);
  return String(v);
}

/** The column heading's dates: "10 Sep 2026 – 01 Dec 2026", or a dash when the column is empty. */
export function spanLabel(start: string | null | undefined, end: string | null | undefined): string {
  if (!start && !end) return "no trades";
  return `${dayLabel(start)} – ${dayLabel(end)}`;
}

/** How a return figure is worked out, said under the table. */
export function basisNote(b: { opening_capital: number | null; opening_capital_date: string | null } | null | undefined): string {
  if (!b || b.opening_capital == null) return "No Angel opening balance is on record for the start, so no return is shown.";
  return `Return = net P&L ÷ opening capital: Angel's opening balance of ${money(b.opening_capital)} on ${dayLabel(b.opening_capital_date)}, the first session in the column.`;
}
