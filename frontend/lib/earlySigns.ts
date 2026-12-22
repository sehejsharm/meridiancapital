/**
 * The risk register's early signs of trouble (backend app/early_signs.py; docs/RISK_REGISTER.md, section 7).
 * Information only: a sign never stops a program or changes a size or a limit.
 */
import { maskMoneyText, sensitive } from "./presentation.ts";

export type SignState = "on" | "clear" | "early" | "unknown";

export interface EarlySign {
  id: string;
  title: string;
  state: SignState;
  /** What it measures now, in words. */
  now: string;
  rule: string;
  do: string;
  level: "warn" | "critical";
  /** `now` tells the account's results or sizes: hidden while presenting. */
  private: boolean;
}

export interface EarlySignsReport { as_of: string; algo_name: string | null; signs: EarlySign[]; on: number; not_read: string[] }

export const SIGN_LABEL: Record<SignState, string> = { on: "on", clear: "clear", early: "too early", unknown: "not known" };

export function signTone(s: Pick<EarlySign, "state" | "level">): "good" | "warning" | "critical" | "neutral" {
  if (s.state === "on") return s.level === "critical" ? "critical" : "warning";
  return s.state === "clear" ? "good" : "neutral";
}

/** The signs that are on come first; otherwise the register's own order, the costliest cause first. */
export function inOrder(signs: EarlySign[]): EarlySign[] {
  return [...signs.filter((s) => s.state === "on"), ...signs.filter((s) => s.state !== "on")];
}

export function signText(s: Pick<EarlySign, "now" | "private">): string {
  const text = s.private ? sensitive(s.now) : maskMoneyText(s.now);
  // A word joiner: on a narrow screen "+" was left at the end of a line and its amount began the next.
  return text.replace(/([+−])₹/g, "$1\u2060₹");
}

/** The badge over the list. A sign that could not be read is never counted as clear. */
export function overall(signs: EarlySign[]): { text: string; tone: "good" | "warning" | "critical" | "neutral" } {
  const on = signs.filter((s) => s.state === "on");
  if (on.length) return { text: `${on.length} on`, tone: on.some((s) => s.level === "critical") ? "critical" : "warning" };
  const unread = signs.filter((s) => s.state === "unknown").length;
  return unread ? { text: `none on, ${unread} not known`, tone: "neutral" } : { text: "none on", tone: "good" };
}
