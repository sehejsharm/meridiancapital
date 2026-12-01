/**
 * The Journal's filters, queries, paging and windowed list (app/(desk)/journal/page.tsx), kept pure for tests.
 *
 * The server types every line (backend shared/event_types.py: trade.entry, order.rejected, config.loaded, ...)
 * and grades its severity from the type. It collapses repeats — the same type and message within an
 * algorithm's day — into one row with a count, first and last time ("signal C but no ITM contract at DTE 2-6"
 * ×212), pages with a cursor, and filters by type, severity, algorithm, dates and text.
 */
import type { EventRow } from "./types.ts";

export interface JournalFilters {
  algo?: string;
  from?: string;
  to?: string;
  types?: string[];
  severity?: string[];
  q?: string;
}

/** The areas of the taxonomy, for the type picker; a type is `<area>.<what>`. */
export const TYPE_AREAS: { id: string; label: string }[] = [
  { id: "trade", label: "Trades" },
  { id: "order", label: "Orders" },
  { id: "risk", label: "Risk controls" },
  { id: "signal", label: "Signals" },
  { id: "feed", label: "Market data" },
  { id: "broker", label: "Broker" },
  { id: "config", label: "Settings" },
  { id: "session", label: "Session" },
  { id: "program", label: "Program" },
  { id: "system", label: "Desk / other" },
];

/** Severity presets: each is the set of levels it shows. */
export const SEVERITY_PRESETS: { id: string; label: string; levels: string[] | null }[] = [
  { id: "all", label: "All", levels: null },
  { id: "activity", label: "Activity", levels: ["ok", "warn", "error", "critical"] },
  { id: "alerts", label: "Alerts", levels: ["warn", "error", "critical"] },
  { id: "errors", label: "Errors", levels: ["error", "critical"] },
];

const DATE = /^\d{4}-\d{2}-\d{2}$/;

function params(f: JournalFilters): URLSearchParams {
  const p = new URLSearchParams();
  if (f.algo) p.set("algo", f.algo);
  if (f.from && DATE.test(f.from)) p.set("date_from", f.from);
  if (f.to && DATE.test(f.to)) p.set("date_to", f.to);
  for (const t of f.types ?? []) if (t) p.append("type", t);
  for (const s of f.severity ?? []) if (s) p.append("severity", s);
  if (f.q && f.q.trim()) p.set("q", f.q.trim());
  return p;
}

/** A link to the Journal with these filters (the Reports page's "open this period"). */
export function journalHref(f: JournalFilters): string {
  const p = new URLSearchParams();
  if (f.from && DATE.test(f.from)) p.set("from", f.from);
  if (f.to && DATE.test(f.to)) p.set("to", f.to);
  if (f.algo) p.set("algo", f.algo);
  for (const t of f.types ?? []) if (t) p.append("type", t);
  for (const s of f.severity ?? []) if (s) p.append("severity", s);
  if (f.q && f.q.trim()) p.set("q", f.q.trim());
  const qs = p.toString();
  return qs ? `/journal?${qs}` : "/journal";
}

/** The filters a Journal link carries (the inverse of `journalHref`); unknown or malformed values are dropped. */
export function parseJournalParams(search: string | URLSearchParams): JournalFilters {
  const p = typeof search === "string" ? new URLSearchParams(search.replace(/^\?/, "")) : search;
  const out: JournalFilters = {};
  const from = p.get("from");
  const to = p.get("to");
  if (from && DATE.test(from)) out.from = from;
  if (to && DATE.test(to)) out.to = to;
  const algo = p.get("algo");
  if (algo && algo.length <= 80) out.algo = algo;
  const types = p.getAll("type").filter((t) => /^[a-z_]+(\.[a-z_]+)?$/.test(t));
  if (types.length) out.types = types;
  const sev = p.getAll("severity").filter((s) => ["debug", "info", "ok", "warn", "error", "critical"].includes(s));
  if (sev.length) out.severity = sev;
  const q = p.get("q");
  if (q && q.trim()) out.q = q.trim().slice(0, 200);
  return out;
}

/** The API path for one page of the Journal. */
export function eventsPath(
  f: JournalFilters,
  opts: { group?: boolean; cursor?: number | null; limit?: number; fp?: string; raw?: boolean } = {},
): string {
  const p = params(f);
  p.set("limit", String(opts.limit ?? 200));
  if (opts.group) p.set("group", "1");
  if (opts.cursor) p.set("before_id", String(opts.cursor));
  if (opts.fp) p.set("fp", opts.fp);
  if (opts.raw) p.set("raw", "1");
  return `/events?${p.toString()}`;
}

/** What identifies a collapsed group across refreshes: the newest line's id changes as repeats arrive. */
export function groupKey(e: EventRow): string {
  if (!e.fp) return `id:${e.id}`;
  return `${e.algo_id ?? ""}|${(e.ts ?? "").slice(0, 10)}|${e.type ?? ""}|${e.fp}`;
}

/** Older pages appended after what is held, without repeating a group already on screen. */
export function appendPage(held: EventRow[], page: EventRow[]): EventRow[] {
  const seen = new Set(held.map(groupKey));
  return [...held, ...page.filter((e) => !seen.has(groupKey(e)))];
}

/**
 * A fresh first page merged over what is held: groups it carries replace their older selves (a higher count,
 * a later last time), and the older pages the operator already loaded stay below. Newest first.
 */
export function mergeFirstPage(held: EventRow[], page: EventRow[]): EventRow[] {
  const fresh = new Set(page.map(groupKey));
  const rest = held.filter((e) => !fresh.has(groupKey(e)));
  return [...page, ...rest].sort((a, b) => b.id - a.id);
}

/** How many lines a row stands for. */
export function lineCount(e: EventRow): number {
  return typeof e.count === "number" && e.count > 1 ? e.count : 1;
}

/**
 * The rows of a windowed list worth rendering: those within the viewport plus `overscan` either side, from each
 * row's height. Returns the slice and the space above it, so the list keeps its full scroll height.
 */
export function windowSlice(
  heights: number[],
  scrollTop: number,
  viewport: number,
  overscan = 6,
): { start: number; end: number; offset: number; total: number } {
  let total = 0;
  let start = -1;
  let end = heights.length;
  let offset = 0;
  for (let i = 0; i < heights.length; i++) {
    const top = total;
    total += heights[i];
    if (start === -1 && total > scrollTop) {
      start = i;
      offset = top;
    }
    if (end === heights.length && top >= scrollTop + viewport) end = i;
  }
  if (start === -1) {
    start = Math.max(0, heights.length - 1);
    offset = Math.max(0, total - (heights[start] ?? 0));
  }
  const s = Math.max(0, start - overscan);
  for (let i = s; i < start; i++) offset -= heights[i];
  return { start: s, end: Math.min(heights.length, end + overscan), offset: Math.max(0, offset), total };
}

/** "×212 · 09:15–15:24" for a collapsed group, or "" for a single line. */
export function groupSpan(e: EventRow, time: (ts: string) => string): string {
  if (lineCount(e) <= 1) return "";
  const a = e.first_ts ? time(e.first_ts) : "";
  const b = e.last_ts ? time(e.last_ts) : "";
  return `×${lineCount(e).toLocaleString("en-IN")}${a && b ? ` · ${a === b ? a : `${a}–${b}`}` : ""}`;
}
