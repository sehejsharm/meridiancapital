/** The pre-market checklist and the week ahead (shapes and small helpers; pure, so it is tested). */
export interface Hint {
  tone: "ok" | "warn" | "info";
  text: string;
}

export interface CheckItem {
  id: string;
  label: string;
  help: string;
  hint: Hint | null;
  checked: boolean;
  by: string | null;
  ts: number | null;
  note: string;
  late: boolean;
}

export interface Checklist {
  day: string;
  items: CheckItem[];
  done: number;
  total: number;
  /** A session day (weekday, not an NSE holiday, or a special session). */
  trading_day?: boolean;
  before_open: boolean;
  editable: boolean;
}

export interface PlanDay {
  day: string;
  weekday: string;
  weekend: boolean;
  holiday: string | null;
  special: { label: string; open: string; close: string } | null;
  trading: boolean;
  expiry: boolean;
  today: boolean;
  note: { text: string; by: string; ts: number } | null;
}

export interface Week {
  start: string;
  end: string;
  days: PlanDay[];
}

/** The day IST is on now, YYYY-MM-DD. */
export function istDay(now: number = Date.now()): string {
  return new Date(now + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
}

export function addDays(day: string, n: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** The checklist's state in a few words. */
export function checklistLine(c: Pick<Checklist, "done" | "total" | "before_open">): string {
  if (c.done >= c.total) return "All checked";
  const left = c.total - c.done;
  if (c.before_open) return `${left} of ${c.total} left before 09:15`;
  // After the open there is no "left" any more: it is a record of what was not ticked today.
  return `${left} of ${c.total} not ticked before the open`;
}

/** What kind of day it is, in one word for the planner. */
export function dayKind(d: PlanDay): "special" | "holiday" | "weekend" | "expiry" | "session" {
  if (d.special) return "special";
  if (d.holiday) return "holiday";
  if (d.weekend) return "weekend";
  if (d.expiry) return "expiry";
  return "session";
}

/** An epoch-seconds time as HH:MM IST. */
export function istClock(ts: number | null): string {
  if (ts == null) return "";
  return new Date(ts * 1000 + 5.5 * 3600 * 1000).toISOString().slice(11, 16);
}
