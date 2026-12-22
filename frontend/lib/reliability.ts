import type { ReliabilityReport, SloGroup } from "@/lib/types";

/** "up 40% on last week", "down 12%…", "flat", or why there is no comparison. */
export function trendText(trend: ReliabilityReport["api"]["trend"]): string {
  if (!trend) return "not enough history for a week-on-week comparison";
  if (trend.change_pct === null) return `${trend.this_week} this week, none last week`;
  if (trend.change_pct === 0) return `${trend.this_week} this week, the same as last week`;
  const dir = trend.change_pct > 0 ? "up" : "down";
  return `${trend.this_week} this week, ${dir} ${Math.abs(trend.change_pct).toFixed(0)}% on last week's ${trend.last_week}`;
}

/** Good at or above 98% of market hours, a warning below, critical below 90%. */
export function uptimeTone(pct: number | null | undefined): "good" | "warning" | "critical" | "neutral" {
  if (pct == null) return "neutral";
  if (pct >= 98) return "good";
  if (pct >= 90) return "warning";
  return "critical";
}

/** The kinds of Angel API trouble, in the order the chart stacks them. */
export const API_KINDS = [
  { key: "timeouts", label: "Timeouts", className: "bg-warning" },
  { key: "rate_limits", label: "Rate limits", className: "bg-serious" },
  { key: "upstream", label: "Upstream errors", className: "bg-critical" },
  { key: "connection", label: "Angel not answering", className: "bg-ink-muted" },
  { key: "other_errors", label: "Other errors", className: "bg-series" },
] as const;

/** A feed check after the 15:10 close touches no trade: the program is flat by then. */
export function isAfterClose(e: { ts: string; after_close?: boolean }): boolean {
  if (typeof e.after_close === "boolean") return e.after_close;
  return String(e.ts ?? "").slice(11, 16) >= "15:10";
}

/** The stream-vs-candle disagreements split into those inside trading hours and those after the close. */
export function splitDivergences(events: { ts: string; pts: number; after_close?: boolean }[]) {
  const live = events.filter((e) => !isAfterClose(e));
  const after = events.filter((e) => isAfterClose(e));
  return {
    live,
    after,
    liveMax: live.length ? Math.max(...live.map((e) => e.pts)) : null,
  };
}

/** A share against its target: good at or above it, a warning within a point, critical below that. */
export function targetTone(pct: number | null | undefined, target: number): "good" | "warning" | "critical" | "neutral" {
  if (pct == null) return "neutral";
  if (pct >= target) return "good";
  if (pct >= target - 1) return "warning";
  return "critical";
}

/** A latency against its target: good at or under it, a warning up to twice it, critical beyond. */
export function latencyTone(ms: number | null | undefined, target: number): "good" | "warning" | "critical" | "neutral" {
  if (ms == null) return "neutral";
  if (ms <= target) return "good";
  if (ms <= target * 2) return "warning";
  return "critical";
}

export function msText(ms: number | null | undefined): string {
  if (ms == null) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

/** How often the server had more reads at once than it takes: the first sign of too much load. */
export function queueText(q: { waited: number; turned_away: number; longest_ms: number | null }): string {
  if (!q.waited) return "no read had to queue";
  const queued = `${q.waited} read${q.waited === 1 ? "" : "s"} queued, ${msText(q.longest_ms)} at most`;
  return q.turned_away ? `${queued}, ${q.turned_away} turned away` : queued;
}

/** The busiest route groups first, at most `n`. */
export function topGroups(groups: SloGroup[], n = 8): SloGroup[] {
  return [...groups].sort((a, b) => b.requests - a.requests || a.group.localeCompare(b.group)).slice(0, n);
}

/** "2 of 8 reminders sent · escalated · next at 10:45 IST" for an open critical alert. */
export function reminderText(a: { renotified: number; escalated: boolean; next_reminder_ts?: string | null },
                             policy: { renotify_min: number; max_renotify: number }): string {
  if (!policy.renotify_min) return "reminders off";
  const parts = [`${a.renotified} of ${policy.max_renotify} reminders sent`];
  if (a.escalated) parts.push("escalated");
  parts.push(a.next_reminder_ts ? `next at ${a.next_reminder_ts.slice(11, 16)} IST` : "no more reminders");
  return parts.join(" · ");
}
