/**
 * The desk's sign-out rules (lib/awayGuard.ts), applied to partners with their own
 * keys so the two sessions never sign each other out:
 *
 *  - a tab that did not sign in itself (a new tab, a restored browser) signs out;
 *  - a page hidden for 30 seconds or more signs out when it is seen again;
 *  - 30 minutes after sign-in the session ends, whatever happens (the investor
 *    cookie's seal expires at the same moment: lib/session-cookie.ts).
 *
 * Pure apart from the sessionStorage helpers, which swallow a blocked storage.
 */
export const INVESTOR_AWAY_LIMIT_MS = 30_000;
export const INVESTOR_SESSION_CAP_MS = 30 * 60_000;
export const INVESTOR_TAB_KEY = "meridian_investor_tab";
export const INVESTOR_HIDDEN_KEY = "meridian_investor_hidden_at";
export const INVESTOR_SIGNED_AT_KEY = "meridian_investor_signed_at";

export type GuardState = { tabMarked: boolean; hiddenAt: number | null; signedInAt: number | null; now: number };

export function investorShouldSignOut(s: GuardState): boolean {
  if (!s.tabMarked || s.signedInAt == null || !Number.isFinite(s.signedInAt)) return true;
  if (s.now - s.signedInAt >= INVESTOR_SESSION_CAP_MS || s.signedInAt - s.now > 60_000) return true;
  return s.hiddenAt != null && s.now - s.hiddenAt >= INVESTOR_AWAY_LIMIT_MS;
}

/** Milliseconds left before the 30-minute cap, never negative. */
export function investorTimeLeft(signedInAt: number | null, now: number): number {
  if (signedInAt == null) return 0;
  return Math.max(0, signedInAt + INVESTOR_SESSION_CAP_MS - now);
}

/** "29:05": minutes and seconds left. */
export function clockLeft(ms: number): string {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function markInvestorSignedIn(now: number = Date.now()): void {
  try {
    sessionStorage.setItem(INVESTOR_TAB_KEY, "1");
    sessionStorage.setItem(INVESTOR_SIGNED_AT_KEY, String(now));
    sessionStorage.removeItem(INVESTOR_HIDDEN_KEY);
  } catch {
    /* storage blocked: the cookie's 30-minute seal still applies */
  }
}

export function clearInvestorMarks(): void {
  try {
    sessionStorage.removeItem(INVESTOR_TAB_KEY);
    sessionStorage.removeItem(INVESTOR_SIGNED_AT_KEY);
    sessionStorage.removeItem(INVESTOR_HIDDEN_KEY);
  } catch {
    /* nothing to clear */
  }
}

export function readInvestorMarks(): { tabMarked: boolean; hiddenAt: number | null; signedInAt: number | null } | null {
  try {
    const hidden = sessionStorage.getItem(INVESTOR_HIDDEN_KEY);
    const signed = sessionStorage.getItem(INVESTOR_SIGNED_AT_KEY);
    return {
      tabMarked: sessionStorage.getItem(INVESTOR_TAB_KEY) === "1",
      hiddenAt: hidden ? Number(hidden) : null,
      signedInAt: signed ? Number(signed) : null,
    };
  } catch {
    return null;
  }
}
