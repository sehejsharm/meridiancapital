/**
 * Early signs that the strategy is going wrong, and who closed each real-money trade
 * (backend/app/early_signs.py). Shown only: nothing here changes a program.
 */
import { signedMoney } from "./format.ts";
import { maskMoneyText } from "./presentation.ts";

export type SignState = "ok" | "watch" | "waiting";

export interface Sign {
  key: string;
  label: string;
  value: number | null;
  state: SignState;
  text: string;
}

export interface CloserGroup {
  trades: number;
  net: number;
  win_rate: number | null;
  profit_factor: number | null;
  average_per_lot: number | null;
}

export interface EarlySigns {
  signs: Sign[];
  closers: { program: CloserGroup; hand: CloserGroup };
}

export const SIGN_WORD: Record<SignState, string> = { ok: "clear", watch: "watch", waiting: "not enough yet" };

/** What the badge on the card says. */
export function signsHeadline(signs: Sign[]): string {
  const n = signs.filter((s) => s.state === "watch").length;
  return n === 0 ? "none showing" : `${n} showing`;
}

/** A line must not break between the sign and the amount: "−" alone at a line's end is easily missed. */
const keepSign = (s: string) => s.replace(/([+−])(?=₹)/g, "$1\u2060");

/** The server writes "Rs -45" (its messages also go to phones); the desk writes −₹45. Amounts are hidden while presenting. */
export function signText(text: string): string {
  return keepSign(maskMoneyText(text).replace(/Rs -(?=\d)/g, "−₹").replace(/Rs (?=\d)/g, "₹"));
}

export function closerLine(g: CloserGroup): string {
  if (!g.trades) return "no trades yet";
  const parts = [`${g.trades} trade${g.trades === 1 ? "" : "s"}`];
  if (g.win_rate !== null) parts.push(`${Math.round(100 * g.win_rate)}% won`);
  if (g.profit_factor !== null) parts.push(`profit factor ${g.profit_factor.toFixed(2)}`);
  if (g.average_per_lot !== null) parts.push(`${keepSign(signedMoney(g.average_per_lot))} a trade per lot`);
  return parts.join(" · ");
}
