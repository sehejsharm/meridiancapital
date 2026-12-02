/**
 * The Blotter's filters (pure, so it is tested): which rows to show. It narrows the list on
 * screen only; the headline figures above the list stay the server's, over every trade.
 */
import type { TradeRow } from "@/lib/types";
import type { TradeReview } from "./tradeReview.ts";

export interface BlotterFilters {
  mode?: "live" | "paper";
  result?: "win" | "loss" | "open";
  tag?: string;
  reviewed?: "yes" | "no";
  from?: string;
  to?: string;
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Filters from a saved view (unknown or malformed values are dropped). */
export function blotterFiltersFrom(raw: Record<string, unknown>): BlotterFilters {
  const out: BlotterFilters = {};
  if (raw.mode === "live" || raw.mode === "paper") out.mode = raw.mode;
  if (raw.result === "win" || raw.result === "loss" || raw.result === "open") out.result = raw.result;
  if (typeof raw.tag === "string" && raw.tag) out.tag = raw.tag;
  if (raw.reviewed === "yes" || raw.reviewed === "no") out.reviewed = raw.reviewed;
  if (typeof raw.from === "string" && DATE.test(raw.from)) out.from = raw.from;
  if (typeof raw.to === "string" && DATE.test(raw.to)) out.to = raw.to;
  return out;
}

export function activeCount(f: BlotterFilters): number {
  return Object.values(f).filter((v) => v !== undefined && v !== "").length;
}

type Row = Pick<TradeRow, "id" | "mode" | "exit_ts" | "net" | "net_angel" | "session_date">;

export function filterTrades<T extends Row>(trades: T[], reviews: Record<string, TradeReview>, f: BlotterFilters): T[] {
  return trades.filter((t) => {
    const open = !t.exit_ts;
    const net = t.net_angel ?? t.net ?? 0;
    const review = reviews[String(t.id)];
    if (f.mode && t.mode !== f.mode) return false;
    if (f.result === "open" && !open) return false;
    if (f.result === "win" && (open || !(net > 0))) return false;
    if (f.result === "loss" && (open || net > 0)) return false;
    if (f.tag && !(review?.tags.includes(f.tag) || review?.mistakes.includes(f.tag))) return false;
    if (f.reviewed === "yes" && !review) return false;
    if (f.reviewed === "no" && (review || open)) return false;
    if (f.from && t.session_date < f.from) return false;
    if (f.to && t.session_date > f.to) return false;
    return true;
  });
}
