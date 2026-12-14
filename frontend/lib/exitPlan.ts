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
}

/**
 * The exit plan in sentences. `live` is the premium right now and `restingStop` the
 * stop order the program actually has at the exchange; when that differs from the
 * rule's level, the resting order is what is shown, because it is what will fill.
 */
export function describePlan(plan: ExitPlan, live: number | null, restingStop: number | null): ExitPlanView {
  const useResting = restingStop != null && restingStop > 0 && Math.abs(restingStop - plan.stop_price) > 0.05;
  const stopPrice = useResting ? (restingStop as number) : plan.stop_price;
  const stopNote = useResting
    ? `resting at Angel; the rules put it at ${rupees(plan.stop_price)}`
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
  return { stage: plan.stage, stop: rupees(stopPrice), stopNote, next, nextDistance, late, close: `Closed at ${plan.force_close} whatever happens` };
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
