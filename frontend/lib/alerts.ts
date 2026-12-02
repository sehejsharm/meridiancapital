/** The alert centre's shapes and words (pure, so it is tested). An acknowledgement is a note only. */
export type AlertSource = "reliability" | "upkeep" | "journal" | "reconciliation" | "reminders";

export interface AlertItem {
  key: string;
  source: AlertSource;
  kind: string;
  level: "critical" | "warn";
  title: string;
  detail: string;
  ts: string;
  algo_id: string | null;
  link: string | null;
  reopened?: boolean;
  ack: { by: string | null; ts: number | null; note: string } | null;
}

export interface AlertList {
  days: number;
  alerts: AlertItem[];
  counts: { open: number; acked: number; by_source: Record<AlertSource, number> };
}

export interface AlertCount {
  open: number;
  critical: number;
  days: number;
}

export const SOURCES: { id: AlertSource; label: string; hint: string }[] = [
  { id: "reliability", label: "Crashes", hint: "an algorithm exiting on its own, and crash loops" },
  { id: "upkeep", label: "Server and backups", hint: "disk, memory or load, and the nightly backup" },
  { id: "journal", label: "Journal", hint: "error and critical lines, repeats collapsed" },
  { id: "reconciliation", label: "Reconciliation", hint: "the after-close check against Angel's books" },
  { id: "reminders", label: "Reminders", hint: "critical alerts re-sent until someone acknowledges them" },
];

export function sourceLabel(s: string): string {
  return SOURCES.find((x) => x.id === s)?.label ?? s;
}

/** The header badge's text: nothing at zero, "9+" past nine so it never widens the header. */
export function badgeText(n: number | null | undefined): string | null {
  if (!n || n < 0) return null;
  return n > 9 ? "9+" : String(n);
}

export function badgeTitle(c: AlertCount | null): string {
  if (!c) return "Alert centre";
  if (!c.open) return `Alert centre: nothing unacknowledged in the last ${c.days} days`;
  return `Alert centre: ${c.open} unacknowledged${c.critical ? `, ${c.critical} critical` : ""} in the last ${c.days} days`;
}
