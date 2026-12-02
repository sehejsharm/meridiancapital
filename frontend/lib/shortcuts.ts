/**
 * The desk's keyboard shortcuts (pure, so it is tested).
 *
 * Rules, so no shortcut fights the browser or the operating system:
 * - no Ctrl, ⌘ or Alt chord is added (Ctrl/⌘+K, the palette, was already there);
 * - a page is two keys, "g" then a letter, typed outside any text box;
 * - "?" opens the list of shortcuts, Esc closes whatever is open;
 * - "/" and "'" are left alone (Firefox's quick find), as are Space, arrows and F-keys;
 * - every shortcut only navigates. Nothing that moves money, halts, starts or stops is a key.
 * Role-aware: an owner-only page's shortcut is not offered (or honoured) for an operator.
 */
import type { Role } from "./commands.ts";

export interface Shortcut {
  /** Keys in order, as KeyboardEvent.key gives them. */
  keys: string[];
  label: string;
  href: string;
  role?: "owner";
}

export const SEQUENCE_MS = 1500;
export const HELP_KEY = "?";

export const SHORTCUTS: Shortcut[] = [
  { keys: ["g", "d"], label: "Deck", href: "/desk" },
  { keys: ["g", "w"], label: "Today", href: "/today" },
  { keys: ["g", "p"], label: "Pre-market checklist and week ahead", href: "/plan" },
  { keys: ["g", "l"], label: "Alert centre", href: "/alerts" },
  { keys: ["g", "m"], label: "Desk metrics", href: "/metrics" },
  { keys: ["g", "a"], label: "Algorithms", href: "/algos" },
  { keys: ["g", "t"], label: "Blotter", href: "/trades" },
  { keys: ["g", "r"], label: "Reports", href: "/reports" },
  { keys: ["g", "n"], label: "Analytics", href: "/analytics" },
  { keys: ["g", "j"], label: "Journal", href: "/journal" },
  { keys: ["g", "y"], label: "Session replay", href: "/replay" },
  { keys: ["g", "h"], label: "Reliability", href: "/reliability" },
  { keys: ["g", "s"], label: "Strategy", href: "/strategy" },
  { keys: ["g", "c"], label: "Controls", href: "/controls" },
  { keys: ["g", "o"], label: "Operators", href: "/admin", role: "owner" },
];

/** Keys the desk never binds on its own: the browser's or the system's. */
export const RESERVED_KEYS = ["/", "'", " ", "Tab", "Enter", "Backspace", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "PageUp", "PageDown", "Home", "End", "F1", "F3", "F5", "F6", "F7", "F11", "F12"];

export function shortcutsFor(role: Role): Shortcut[] {
  return SHORTCUTS.filter((s) => !s.role || s.role === role);
}

export function keyLabel(keys: string[]): string {
  return keys.join(" then ");
}

/** Whether a key press is someone typing (a text box, a select, an editable region), never a shortcut. */
export function isTypingTarget(t: { tagName?: string; isContentEditable?: boolean; type?: string } | null): boolean {
  if (!t) return false;
  const tag = (t.tagName ?? "").toUpperCase();
  if (tag === "TEXTAREA" || tag === "SELECT" || t.isContentEditable) return true;
  if (tag === "INPUT") {
    const kind = (t.type ?? "text").toLowerCase();
    return !["checkbox", "radio", "button", "submit", "reset", "range", "color"].includes(kind);
  }
  return false;
}

export interface KeyLike {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
}

export interface SeqState {
  keys: string[];
  at: number;
}

export type KeyResult = { state: SeqState; go?: Shortcut; help?: boolean; consumed: boolean };

/**
 * One key press through the sequence: returns the new state and, when a sequence completes, the
 * shortcut to follow. A chord with Ctrl, ⌘ or Alt is never ours. Unknown keys reset quietly.
 */
export function pressKey(state: SeqState, e: KeyLike, now: number, role: Role): KeyResult {
  const empty: SeqState = { keys: [], at: now };
  if (e.ctrlKey || e.metaKey || e.altKey) return { state: empty, consumed: false };
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (RESERVED_KEYS.includes(e.key)) return { state: empty, consumed: false };
  const fresh = now - state.at <= SEQUENCE_MS ? state.keys : [];
  if (fresh.length === 0 && e.key === HELP_KEY) return { state: empty, help: true, consumed: true };
  const keys = [...fresh, key];
  const list = shortcutsFor(role);
  const exact = list.find((s) => s.keys.length === keys.length && s.keys.every((k, i) => k === keys[i]));
  if (exact) return { state: empty, go: exact, consumed: true };
  const prefix = list.some((s) => s.keys.length > keys.length && keys.every((k, i) => s.keys[i] === k));
  if (prefix) return { state: { keys, at: now }, consumed: true };
  return { state: empty, consumed: false };
}
