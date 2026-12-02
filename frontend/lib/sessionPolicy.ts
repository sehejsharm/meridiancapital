/**
 * One sign-out policy for the management center and the partners' portal (the control plane
 * enforces the same numbers: app/security.py MAX_SESSION_SEC and IDLE_SEC):
 *
 *  - every session ends 30 minutes after the password, whatever happens;
 *  - 5 minutes with no use (no key, click, touch or scroll) ends it;
 *  - a page hidden for 30 seconds ends it when it is seen again (lib/awayGuard.ts,
 *    lib/investor/guard.ts).
 *
 * Two minutes before either deadline the page warns and offers "Stay signed in", which renews
 * the session: that resets the idle clock but never moves the 30-minute cap. Pure apart from
 * the sessionStorage draft helpers, which swallow a blocked storage. The tests import it.
 */

export const SESSION_CAP_MS = 30 * 60_000;
export const IDLE_LIMIT_MS = 5 * 60_000;
export const HIDDEN_LIMIT_MS = 30_000;
export const WARN_BEFORE_MS = 2 * 60_000;

export type SessionWarning =
  | { kind: "none" }
  | { kind: "idle" | "cap"; msLeft: number; canRenew: boolean }
  | { kind: "expired"; reason: "idle" | "cap" };

/**
 * What the page should show now. `signedInAt` may be unknown (a session from before this
 * policy was recorded on the tab): then only the idle clock is watched.
 */
export function sessionWarning(signedInAt: number | null, lastActivity: number, now: number): SessionWarning {
  const idleEnd = lastActivity + IDLE_LIMIT_MS;
  const capEnd = signedInAt != null && Number.isFinite(signedInAt) ? signedInAt + SESSION_CAP_MS : Infinity;
  if (now >= capEnd) return { kind: "expired", reason: "cap" };
  if (now >= idleEnd) return { kind: "expired", reason: "idle" };
  const end = Math.min(idleEnd, capEnd);
  if (end - now > WARN_BEFORE_MS) return { kind: "none" };
  const kind = capEnd <= idleEnd ? "cap" : "idle";
  // Renewing helps only if it buys time: the idle clock restarts, the cap never moves.
  return { kind, msLeft: end - now, canRenew: kind === "idle" && capEnd - now > WARN_BEFORE_MS / 4 };
}

/**
 * What a screen reader is told, once, when a warning appears: the text depends only on the kind,
 * so the ticking countdown is not read out every second.
 */
export function warningAnnouncement(w: SessionWarning): string {
  if (w.kind === "cap") return "Your 30-minute session ends in under two minutes. Sign in again to carry on.";
  if (w.kind === "idle")
    return w.canRenew
      ? "You will be signed out for inactivity in under two minutes. Choose Stay signed in to carry on."
      : "You will be signed out for inactivity in under two minutes.";
  return "";
}

/** "1:59". */
export function mmss(ms: number): string {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// ── drafts: unsaved form input survives a sign-out in this tab ──────────────
const DRAFT_PREFIX = "meridian_draft:";

export function draftKey(form: string, scope = ""): string {
  return `${DRAFT_PREFIX}${form}${scope ? `:${scope}` : ""}`;
}

export function saveDraft(key: string, value: Record<string, unknown>): void {
  try {
    const meaningful = Object.values(value).some((v) => v !== "" && v !== null && v !== undefined && v !== false);
    if (meaningful) sessionStorage.setItem(key, JSON.stringify({ at: Date.now(), value }));
    else sessionStorage.removeItem(key);
  } catch {
    /* storage blocked or full: the form still works, the draft is just not kept */
  }
}

/** A saved draft younger than `maxAgeMs` (default: a working day), else null. */
export function loadDraft<T extends Record<string, unknown>>(key: string, maxAgeMs = 12 * 3600_000): Partial<T> | null {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { at?: number; value?: unknown };
    if (!parsed || typeof parsed.at !== "number" || Date.now() - parsed.at > maxAgeMs) return null;
    return parsed.value && typeof parsed.value === "object" ? (parsed.value as Partial<T>) : null;
  } catch {
    return null;
  }
}

export function clearDraft(key: string): void {
  try {
    sessionStorage.removeItem(key);
  } catch {
    /* nothing to clear */
  }
}

/** Never keep a secret in a draft: password-like fields are dropped before saving. */
export function withoutSecrets(value: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(value)) if (!/pass|pin|totp|secret|code/i.test(k)) out[k] = v;
  return out;
}
