import { MASK, presenting } from "./presentation.ts";

// Every rupee figure to the paisa, as Angel One shows it: a figure rounded to
// whole rupees can never be checked against the Angel app.
const INR = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const INR_PRECISE = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

export function money(value: number | null | undefined, precise = false): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  // Presentation mode: no rupee figure leaves the formatter (lib/presentation.ts).
  if (presenting()) return MASK;
  return (precise ? INR_PRECISE : INR).format(value);
}

export function signedMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (presenting()) return MASK;
  const formatted = money(Math.abs(value));
  if (value > 0) return `+${formatted}`;
  if (value < 0) return `−${formatted}`;
  return formatted;
}

/**
 * Past this a percentage is an artefact (a figure annualised over two days), not a reading, and
 * toFixed turns it into scientific notation ("3.68e+23%"). Shown as "—" instead.
 */
export const PERCENT_LIMIT = 999_999;

/** A fraction whose percentage is too large to be a real reading. */
export function absurdPercent(value: number): boolean {
  return Math.abs(value * 100) > PERCENT_LIMIT;
}

export function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value) || absurdPercent(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

/** A signed change, nearly always a P&L return: masked while presenting. */
export function signedPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value) || absurdPercent(value)) return "—";
  if (presenting()) return MASK;
  // Rounded first: a tiny negative that rounds to zero is "0.0%", not "−0.0%".
  const shown = Math.abs(value * 100).toFixed(digits);
  const zero = Number(shown) === 0;
  const sign = zero ? "" : value > 0 ? "+" : "−";
  return `${sign}${shown}%`;
}

/** A quantity or lot count, which reveals the size of the account: masked while presenting. */
export function qty(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (presenting()) return MASK;
  return String(value);
}

export function points(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "—";
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s % 60}s`;
  return `${s}s`;
}

export function minutes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return duration(value * 60);
}

/** Engine timestamps are naive IST strings; render them as-is, never re-zoned. */
export function istTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const time = iso.split("T")[1] ?? iso;
  return time.slice(0, 8);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/**
 * The desk's one date format: "06 Nov 2026" — day first, month in words, so it
 * cannot be misread the way 07/10/2026 can. The blotter said "6 Nov 12:14", the
 * equity table and event log "2026-11-06", version history "21 Oct 10:45".
 * Timestamps are naive IST strings and are never re-zoned.
 */
export function dayLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${m[3]} ${MONTHS[Number(m[2]) - 1] ?? m[2]} ${m[1]}`;
}

/** "06 Nov 2026, 12:14" from "2026-11-06T12:14:05" or "2026-11-06 12:14"; the date alone if there is no time. */
export function dateTimeLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?/.exec(iso);
  if (!m) return iso;
  return m[2] ? `${dayLabel(m[1])}, ${m[2]}` : dayLabel(m[1]);
}

/** Kept for its callers: the standard date and time. */
export function istDateTime(iso: string | null | undefined): string {
  return dateTimeLabel(iso);
}

/** A trade time, in the standard format. */
export function tradeTime(ts: string | null | undefined): string {
  return dateTimeLabel(ts);
}

/**
 * Green, red or neutral for a signed figure. A figure that shows as zero ("0.0%", "₹0.00") is
 * neutral, never red: `epsilon` is half the smallest step shown (0.00005 for a fraction shown to
 * two decimals of a percent; pass 0.005 for rupees).
 */
export function pnlClass(value: number | null | undefined, epsilon = 0.00005): string {
  if (value === null || value === undefined || !Number.isFinite(value) || Math.abs(value) < epsilon) return "text-ink-secondary";
  return value > 0 ? "text-profit" : "text-loss";
}

const GROUPED = (digits: number) =>
  new Intl.NumberFormat("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/**
 * A rupee figure in every form it may take in a tight space, most exact first:
 *
 *   ₹99,91,325.50 → ₹99,91,326 → ₹99.91 L → ₹99.9 L → ₹100 L
 *   ₹12,34,56,789.00 → ₹12,34,56,789 → ₹12.35 Cr → ₹12.3 Cr → ₹12 Cr
 *
 * A figure must never be cut ("₹99,913…" read as a different number): a cell shows the first
 * form that fits its width (components/FitMoney.tsx) and keeps the exact one in its title and for
 * a screen reader. Lakhs from ₹1 lakh, crores from ₹1 crore; a figure that rounds up to 100 lakh
 * is written in crores. Below a lakh only the paise are dropped. Masked while presenting.
 */
export function moneyLadder(value: number | null | undefined, signed = false): string[] {
  if (value === null || value === undefined || !Number.isFinite(value)) return ["—"];
  if (presenting()) return [MASK];
  const a = Math.abs(value);
  const sign = value < 0 ? "−" : signed && value > 0 ? "+" : "";
  const exact = signed ? signedMoney(value) : value < 0 ? `−${money(a)}` : money(a);
  const out = [exact];
  const add = (s: string) => {
    if (!out.includes(s)) out.push(s);
  };
  if (Math.round(a * 100) % 100 !== 0) add(`${sign}₹${GROUPED(0).format(Math.round(a))}`);
  if (a >= 1e5) {
    for (const d of [2, 1, 0]) {
      const lakh = Number((a / 1e5).toFixed(d));
      if (a >= 1e7 || lakh >= 100) add(`${sign}₹${GROUPED(d).format(Number((a / 1e7).toFixed(d)))} Cr`);
      else add(`${sign}₹${GROUPED(d).format(lakh)} L`);
    }
  }
  return out;
}
