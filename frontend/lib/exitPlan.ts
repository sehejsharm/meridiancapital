import type { ExitPlan, NiftyExits } from "./types";

/** "₹1,234.50" without importing the formatter (this file is imported by tests). */
function rupees(v: number): string {
  return `₹${v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function pct(v: number): string {
  const n = Math.round(v * 1000) / 10;
  return `${n > 0 ? "+" : ""}${Number.isInteger(n) ? n.toFixed(0) : n.toFixed(1)}%`;
}

export interface ExitPlanView {
  stage: string;
  stop: string;
  stopNote: string;
  next: string | null;
  nextDistance: string | null;
  late: string | null;
  close: string;
  /** Whether a stop order is waiting at Angel, which works with the program or this server down. Null: not known. */
  exchange: { text: string; ok: boolean } | null;
}

/**
 * The exit plan in sentences. `live` is the premium right now and `currentStop` the stop the program reports;
 * when that differs from the rule's level, the program's is what is shown, because it is what will act.
 * `onExchange`: whether that stop is an order at Angel (undefined from a server older than the field).
 */
export function describePlan(plan: ExitPlan, live: number | null, currentStop: number | null,
  onExchange?: boolean | null): ExitPlanView {
  const useCurrent = currentStop != null && currentStop > 0 && Math.abs(currentStop - plan.stop_price) > 0.05;
  const stopPrice = useCurrent ? (currentStop as number) : plan.stop_price;
  const where = onExchange === true || onExchange === undefined ? "resting at Angel" : "held by the program";
  const stopNote = useCurrent
    ? `${where}; the rules put it at ${rupees(plan.stop_price)}`
    : plan.stop_gain > 0
      ? `locks in ${pct(plan.locked_in)}`
      : plan.stop_gain === 0
        ? "at the entry price"
        : `${pct(plan.stop_gain)} from entry`;
  let next: string | null = null;
  let nextDistance: string | null = null;
  if (plan.next) {
    next = `${plan.next.label} at ${rupees(plan.next.at_price)} (${pct(plan.next.at_gain)}): ${plan.next.effect}`;
    if (live != null && live > 0) {
      const away = plan.next.at_price - live;
      nextDistance = away > 0 ? `${rupees(away)} away (${pct(away / live)})` : "reached";
    }
  }
  let late: string | null = null;
  if (plan.late_tp) {
    const t = plan.late_tp;
    late = t.on
      ? `Late take-profit is on: sells at ${rupees(t.at_price)} (${pct(t.at_gain)}) or better`
      : `Late take-profit switches on in ${Math.round(t.minutes_left)} min: then sells at ${rupees(t.at_price)} (${pct(t.at_gain)}) or better`;
  }
  const exchange = onExchange === true
    ? { text: "A stop order is resting at Angel.", ok: true }
    : onExchange === false
      ? { text: "No stop order is resting at Angel: only the running program can sell this.", ok: false }
      : null;
  return { stage: plan.stage, stop: rupees(stopPrice), stopNote, next, nextDistance, late, exchange,
    close: `Sells by ${plan.force_close} at the latest` };
}

export interface NiftyLineView {
  key: string;
  label: string;
  rule: string;
  room: string;
  tone: "near" | "far" | "waiting";
  nearest: boolean;
  effect: string;
}

/** "25,944" — NIFTY to the point, without the formatter (tests import this file). */
function pts(v: number): string {
  return v.toLocaleString("en-IN", { maximumFractionDigits: 0 });
}

/**
 * The NIFTY lines in words, nearest first: "Sells if NIFTY closes at or above 25,944 · 46 pts away".
 * `near` when NIFTY is within 25 points of an armed line.
 */
export function describeNifty(n: NiftyExits | null | undefined): NiftyLineView[] {
  if (!n || !n.lines?.length) return [];
  const rows = n.lines.map((l) => {
    const rule = `Sells if NIFTY closes at or ${l.below ? "below" : "above"} ${pts(l.level)}`;
    let room = "no live NIFTY price";
    if (l.room != null) room = l.room <= 0 ? "at the line" : `${pts(l.room)} pts away`;
    const tone: NiftyLineView["tone"] = !l.armed ? "waiting" : l.room != null && l.room <= 25 ? "near" : "far";
    return { key: l.key, label: l.label, rule, room, tone, nearest: n.nearest === l.key, effect: l.effect, _room: l.room ?? Infinity, _armed: l.armed };
  });
  rows.sort((a, b) => Number(b._armed) - Number(a._armed) || a._room - b._room);
  return rows.map(({ _room, _armed, ...r }) => { void _room; void _armed; return r; });
}
