/**
 * The owner's rule: closing the app, putting the laptop to sleep or locking the
 * phone signs out. The browser forgets the session cookie when it closes; this
 * covers the rest on the device itself (the server also ends a session after 30
 * minutes, or 5 minutes with no request).
 *
 *  - A tab or installed app that was not signed in in this same tab (a new tab, a
 *    relaunched app, a restored browser) signs out at once.
 *  - A page that was hidden for AWAY_LIMIT_MS or longer signs out when it is seen again.
 */
export const AWAY_LIMIT_MS = 30_000;
export const TAB_KEY = "meridian_tab_signed_in";
export const HIDDEN_KEY = "meridian_hidden_at";

export function shouldSignOut(state: { tabMarked: boolean; hiddenAt: number | null; now: number }): boolean {
  if (!state.tabMarked) return true;
  return state.hiddenAt != null && state.now - state.hiddenAt >= AWAY_LIMIT_MS;
}

/** Called the moment sign-in succeeds, in the tab that signed in. */
export function markTabSignedIn(): void {
  try {
    sessionStorage.setItem(TAB_KEY, "1");
    sessionStorage.removeItem(HIDDEN_KEY);
  } catch {
    /* storage blocked: the server's 30-minute and 5-minute limits still apply */
  }
}

export function clearTabMark(): void {
  try {
    sessionStorage.removeItem(TAB_KEY);
    sessionStorage.removeItem(HIDDEN_KEY);
  } catch {
    /* nothing to clear */
  }
}
