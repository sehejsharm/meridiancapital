/**
 * Slippage on real fills, as the server reads it from the program's own SLIPPAGE lines
 * (backend/app/slippage.py). Every figure is the fill's effect on P&L: negative is worse
 * than the price the program acted on (paid more on a buy, received less on a sell).
 */
import { signedMoney } from "./format.ts";

export type SlipType = "entry" | "bot" | "exchange";

export interface SlipRow {
  ts: string;
  algo_id: string | null;
  type: SlipType;
  kind: "entry" | "exit";
  /** The exit's reason (EOD, STOPPED, SL@EXCH…); null for an entry. */
  reason: string | null;
  tsym: string | null;
  side: string | null;
  strike?: number | null;
  /** What the fill is measured against: "decision LTP", "stop trigger", "LTP before the order"… */
  reference: string;
  ref: number;
  fill: number;
  per_unit: number;
  qty: number | null;
  rupees: number | null;
  /** Seconds from reading the reference price to the fill, when the program logged it. */
  age_sec: number | null;
  over_limit: boolean;
  /** "entry line": an entry of a program before v22, read from its ENTER BUY line. */
  source: "slippage line" | "entry line";
  trade_id: number | null;
  mode: string | null;
}

export interface SlipGroup {
  fills: number;
  average_per_unit: number | null;
  worst_per_unit: number | null;
  best_per_unit: number | null;
  total_rupees: number;
  average_rupees: number | null;
  over_limit: number;
  median_age_sec: number | null;
}

export interface SlipSummary {
  limit_per_unit: number;
  all: SlipGroup;
  entry: SlipGroup;
  bot: SlipGroup;
  exchange: SlipGroup;
  from_entry_lines: number;
}

export interface SlippageReport {
  /** On the Reports page the newest 100; `rows_total` is how many there are. */
  rows: SlipRow[];
  rows_total?: number;
  summary: SlipSummary;
}

export const SLIP_LABEL: Record<SlipType, string> = {
  entry: "Entry",
  bot: "Program's sell",
  exchange: "Angel's resting order",
};

/** The three kinds of fill, in the order the card shows them. */
export const SLIP_GROUPS: { key: SlipType; label: string; note: string }[] = [
  { key: "entry", label: "Entries", note: "against the LTP read before the order" },
  { key: "bot", label: "Program's own sells", note: "against the LTP it decided on" },
  { key: "exchange", label: "Angel's resting stop", note: "against its trigger" },
];

/** "−₹0.62 a unit"; "—" when there is none. */
export function perUnit(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${signedMoney(v)} a unit`;
}

/** The contract as the blotter names it: the trading symbol, else strike and side. */
export function contractName(r: Pick<SlipRow, "tsym" | "strike" | "side">): string {
  return r.tsym ?? ([r.strike, r.side].filter((v) => v !== null && v !== undefined).join(" ") || "—");
}

/** One line for a group: "3 fills · worst −₹0.62 a unit · 1 worse than ₹0.50". */
export function groupLine(g: SlipGroup, limit: number): string {
  if (!g.fills) return "None measured yet";
  const parts = [`${g.fills} fill${g.fills === 1 ? "" : "s"}`, `worst ${perUnit(g.worst_per_unit)}`];
  parts.push(g.over_limit ? `${g.over_limit} worse than ₹${limit.toFixed(2)}` : `none worse than ₹${limit.toFixed(2)}`);
  return parts.join(" · ");
}

/** "2.4 s after the price was read" when logged. */
export function ageText(sec: number | null | undefined): string | null {
  if (sec === null || sec === undefined || !Number.isFinite(sec)) return null;
  return `${sec.toFixed(1)} s after the price was read`;
}
