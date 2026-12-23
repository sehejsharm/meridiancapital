/**
 * v18's exits against today's, on the trades the loss-cutting exits added after it sold
 * (backend/app/research.py, loss_exits_check). Shown only: nothing here changes a program.
 */
import { dayLabel } from "./format.ts";

export interface LossExits {
  /** The day of the first trade one of those exits sold; null until there is one. */
  since: string | null;
  /** Trades the program closed itself from that one on, less those in no_path. */
  trades: number;
  /** Of them, the ones those exits sold, each replayed as if held on with v18's. */
  sold: number;
  /** Sold by one of them on a day whose prices were not kept: in none of the other figures. */
  no_path: number;
  as_sold: number;
  held_on: number;
  /** held_on less as_sold: above zero, v18's exits would have made more. */
  difference: number;
  v18_better: number;
  needed: number;
  enough: boolean;
}

const trades = (n: number) => `${n} trade${n === 1 ? "" : "s"}`;

/** What the comparison rests on so far. */
export function lossExitsCount(c: LossExits): string {
  if (!c.since) return "None of the exits added after v18 has sold a real-money trade yet, so there is nothing to compare.";
  const missing = `${trades(c.no_path)} sold early on a day whose prices were not kept`;
  if (!c.sold) return `Nothing to compare yet: ${missing}.`;
  const base = `Since ${dayLabel(c.since)} the program has closed ${trades(c.trades)} itself, ${c.sold} of them early.`;
  return c.no_path ? `${base} Left out: ${missing}.` : base;
}
