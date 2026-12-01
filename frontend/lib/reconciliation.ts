/**
 * Reconciliation in words: what the real-money figures were matched against,
 * per day or per trade, and when that source was last read. One set of words
 * for the Blotter, Reports and Reliability (backend: ledger.reconciliation_summary),
 * so no page says "matched" while another says "provisional" for the same trade.
 */
import { dateTimeLabel, dayLabel, signedMoney } from "./format.ts";

export type SourceState = "read" | "not_read" | "could_not_read";
export type SourceKey = "angel_ledger" | "money_log" | "angel_trade_book" | "recorded";

export interface ReconciliationSource {
  key: SourceKey;
  label: string;
  scope: "day" | "trade";
  state: SourceState;
  last_read_at: string | null;
  day: string | null;
  detail?: string | null;
  trades?: number;
  status?: "ok" | "check" | "problem";
  checked_at?: string | null;
}

export interface ReconciliationSummary {
  trades: number;
  matched: number;
  provisional: number;
  fund_transfer: number;
  source: SourceKey | null;
  source_label: string | null;
  scope: "day" | "trade" | null;
  last_read_at: string | null;
  not_read_reason: string | null;
  state: "no_trades" | "matched" | "provisional";
  sources: ReconciliationSource[];
}

export type Tone = "good" | "warning" | "critical" | "muted";

const STATE_WORD: Record<SourceState, string> = { read: "read", not_read: "not read yet", could_not_read: "could not read" };

/** The one-line count: "26 of 27 matched to Angel · 1 provisional", summing to the trades. */
export function headline(r: ReconciliationSummary): string {
  if (r.state === "no_trades" || !r.trades) return "No real-money trade closed yet: nothing to match.";
  const parts = [`${r.matched} of ${r.trades} matched to Angel`];
  if (r.fund_transfer) parts.push(`${r.fund_transfer} on fund-transfer days`);
  if (r.provisional) parts.push(`${r.provisional} provisional`);
  return parts.join(" · ");
}

/** What the newest trade is matched against, and when that was read; or why it is not matched yet. */
export function latestLine(r: ReconciliationSummary): string | null {
  if (r.state === "no_trades") return null;
  if (r.source && r.source !== "recorded") {
    const when = r.last_read_at ? `, read ${dateTimeLabel(r.last_read_at)}` : "";
    return `Newest trade matched per ${r.scope ?? "day"} against the ${r.source_label ?? r.source}${when}.`;
  }
  return r.not_read_reason ? `Newest trade is provisional: ${r.not_read_reason}.` : "Newest trade is the program's own figure.";
}

export function overallTone(r: ReconciliationSummary): Tone {
  if (r.state === "no_trades") return "muted";
  if (r.sources.some((s) => s.state === "could_not_read") || r.sources.some((s) => s.status === "problem")) return "critical";
  if (r.provisional || r.fund_transfer) return "warning";
  return "good";
}

/** One line per broker source: what it matches, whether it was read, when, and the detail. */
export function sourceLines(r: ReconciliationSummary): { key: string; label: string; state: string; tone: Tone; text: string }[] {
  return r.sources.map((s) => {
    const tone: Tone =
      s.state === "could_not_read" ? "critical"
        : s.state === "not_read" ? "muted"
          : s.status === "problem" ? "critical"
            : s.status === "check" ? "warning"
              : "good";
    const when = s.last_read_at ? ` ${dateTimeLabel(s.last_read_at)}` : "";
    const per = `matches each ${s.scope}`;
    const detail = s.detail ? ` — ${s.detail}` : "";
    return { key: s.key, label: s.label, state: STATE_WORD[s.state] ?? s.state, tone, text: `${STATE_WORD[s.state] ?? s.state}${when} · ${per}${detail}` };
  });
}

/** A trade row's mark explained: what was matched (its day or itself), against what, and when. */
export function rowMatchTitle(t: {
  reconciled?: string | null; reconciled_on?: string | null; session_date?: string | null; ledger_gap?: number | null; match?: string | null;
}): string {
  const gap = t.ledger_gap != null && Math.abs(t.ledger_gap) >= 0.01;
  if (gap || t.match === "fund_transfer") {
    return (
      `Fund transfer: the Angel balance moved ${signedMoney(t.ledger_gap ?? null)} more than this session's trades and charges explain (a deposit or a withdrawal). ` +
      (t.reconciled === "Angel balance"
        ? "Charges and net are matched per trade against the Angel trading balance after the trade (the program's money log)."
        : "The program's own figure is kept.")
    );
  }
  if (t.reconciled === "Angel ledger") {
    return `Matched per day against the Angel ledger balance: ${dayLabel(t.session_date)} opening to the ${t.reconciled_on ? dayLabel(t.reconciled_on) : "next session's"} opening, to the paisa.`;
  }
  if (t.reconciled === "Angel balance") {
    return "Matched per trade against the Angel trading balance right after the trade (the program's money log).";
  }
  return "Provisional: the program's own figure, matched once the next session's Angel opening balance is read.";
}
