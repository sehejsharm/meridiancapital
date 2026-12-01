/**
 * Money, percentages and dates for the partners' portal. Pure: the tests import it.
 *
 * Every rupee figure is shown in Indian grouping (₹12,34,567.89) to the paisa by
 * default; the partner may switch the portal to lakhs or crores, which show two
 * decimals of the unit (₹12.35 L, ₹1.23 Cr). Negative figures carry a true minus
 * sign. Percentages arrive in percent units (12.5 means 12.5 %), as the API's
 * *_pct fields are.
 */

export type MoneyUnit = "full" | "lakh" | "crore";

export const UNIT_LABELS: Record<MoneyUnit, string> = { full: "₹", lakh: "Lakh", crore: "Crore" };

const FULL = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const WHOLE = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const TWO = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const MINUS = "−";

function finite(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

/** Rounded to the paisa, and never "-0.00". */
function paisa(v: number): number {
  const r = Math.round(v * 100) / 100;
  return Object.is(r, -0) ? 0 : r;
}

/**
 * "₹12,34,567.89", "₹12.35 L", "₹1.23 Cr"; "—" for a missing figure.
 *
 * In lakhs or crores the unit never makes a figure vanish: a figure smaller than the chosen
 * unit steps down to the next one that shows it with at least three significant digits
 * (₹999.95 stays "₹999.95", never "₹0.00 Cr"; ₹50 lakh in crore mode reads "₹50.00 L").
 */
export function inr(value: number | null | undefined, unit: MoneyUnit = "full"): string {
  if (!finite(value)) return "—";
  const v = paisa(value);
  const sign = v < 0 ? MINUS : "";
  const a = Math.abs(v);
  const use = adaptiveUnit(a, unit);
  if (use === "lakh") return `${sign}₹${TWO.format(a / 1e5)} L`;
  if (use === "crore") return `${sign}₹${TWO.format(a / 1e7)} Cr`;
  return `${sign}₹${FULL.format(a)}`;
}

/** The unit a figure is shown in: the chosen one, or a smaller one when the figure is below it. */
export function adaptiveUnit(abs: number, chosen: MoneyUnit): MoneyUnit {
  if (chosen === "crore" && abs >= 1e7) return "crore";
  if ((chosen === "crore" || chosen === "lakh") && abs >= 1e5) return "lakh";
  return "full";
}

/** "+₹1,250.00" / "−₹1,250.00" / "₹0.00". */
export function signedInr(value: number | null | undefined, unit: MoneyUnit = "full"): string {
  if (!finite(value)) return "—";
  const v = paisa(value);
  const body = inr(Math.abs(v), unit);
  return v > 0 ? `+${body}` : v < 0 ? `${MINUS}${body}` : body;
}

/** A short figure for a chart axis or a tight cell: ₹950, ₹45,000, ₹12.3 L, ₹1.25 Cr. */
export function inrShort(value: number | null | undefined): string {
  if (!finite(value)) return "—";
  const sign = value < 0 ? MINUS : "";
  const a = Math.abs(value);
  if (a >= 1e7) return `${sign}₹${trim(a / 1e7, a >= 1e9 ? 0 : 2)} Cr`;
  if (a >= 1e5) return `${sign}₹${trim(a / 1e5, a >= 1e7 ? 0 : 1)} L`;
  return `${sign}₹${WHOLE.format(Math.round(a))}`;
}

function trim(n: number, digits: number): string {
  return n.toFixed(digits).replace(/\.0+$/, "").replace(/(\.\d*?)0+$/, "$1");
}

/** "12.34%" from 12.34. */
export function pct(value: number | null | undefined, digits = 2): string {
  if (!finite(value)) return "—";
  const r = Number(value.toFixed(digits));
  const v = Object.is(r, -0) ? 0 : r;
  return `${v < 0 ? MINUS : ""}${Math.abs(v).toFixed(digits)}%`;
}

/** "+12.34%" / "−3.10%" / "0.00%". */
export function signedPct(value: number | null | undefined, digits = 2): string {
  if (!finite(value)) return "—";
  const r = Number(value.toFixed(digits));
  if (r > 0) return `+${r.toFixed(digits)}%`;
  if (r < 0) return `${MINUS}${Math.abs(r).toFixed(digits)}%`;
  return `${(0).toFixed(digits)}%`;
}

/** "text-profit" / "text-loss" / neutral, for a signed figure. */
export function toneClass(value: number | null | undefined): string {
  if (!finite(value) || Math.abs(value) < 0.005) return "text-ink-secondary";
  return value > 0 ? "text-profit" : "text-loss";
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function monthShort(index: number): string {
  return (MONTHS[index] ?? "").slice(0, 3);
}

/** "06 Nov 2026" from "2026-11-06…"; the input itself if it is not a date. */
export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${m[3]} ${monthShort(Number(m[2]) - 1) || m[2]} ${m[1]}`;
}

/** "October 2026" from "2026-10", "Q3 2026" from "2026-Q3", "2026" from "2026". */
export function periodLabel(period: string | null | undefined): string {
  if (!period) return "—";
  const month = /^(\d{4})-(\d{2})$/.exec(period);
  if (month) return `${MONTHS[Number(month[2]) - 1] ?? month[2]} ${month[1]}`;
  const part = /^(\d{4})-([QH][1-4])$/.exec(period);
  if (part) return `${part[2]} ${part[1]}`;
  return period;
}

/** "18.42%" share of fund from a fraction (0.1842). */
export function shareLabel(fraction: number | null | undefined): string {
  if (!finite(fraction)) return "—";
  return pct(fraction * 100, fraction * 100 < 1 ? 3 : 2);
}
