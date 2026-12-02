/**
 * The logo animation (components/Splash.tsx) plays at most once per browser session: on the first
 * page load of the tab (never on "/" or the partners' pages, which have their own entrance), or on
 * sign-in if it has not played yet. It never plays on a route change: pages show their own
 * skeletons while they load. A tap on the big logo on the sign-in page replays it on request.
 *
 * "Seen" is kept in sessionStorage (this tab, until it closes). The root layout reads the same key
 * in an inline script before first paint (SPLASH_BOOT_SCRIPT) so a reload does not flash the
 * overlay the server rendered. Pure apart from storage, which may throw (private window): then it
 * simply plays as before. The tests import it.
 */
export const SPLASH_EVENT = "meridian:splash";
export const SPLASH_SEEN_KEY = "meridian_splash_seen";
/** Set on <html> when the splash has played in this tab. */
export const SPLASH_SEEN_ATTR = "data-splash-seen";

/** How long the mark is in motion, in milliseconds. */
export const SPLASH_MS = 3000;

/** Runs in <head> before the body paints: hides the server-rendered overlay on a later load. */
export const SPLASH_BOOT_SCRIPT = `try{if(sessionStorage.getItem(${JSON.stringify(SPLASH_SEEN_KEY)})==="1")document.documentElement.setAttribute(${JSON.stringify(SPLASH_SEEN_ATTR)},"")}catch(e){}`;

export function splashSeen(storage: Pick<Storage, "getItem"> | null = safeStorage()): boolean {
  try {
    return storage?.getItem(SPLASH_SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

export function markSplashSeen(storage: Pick<Storage, "setItem"> | null = safeStorage()): void {
  try {
    storage?.setItem(SPLASH_SEEN_KEY, "1");
  } catch {
    /* storage blocked: it may play again on the next load, nothing worse */
  }
}

/**
 * Whether a request to play should play: once per session, unless asked for explicitly (a tap on
 * the logo itself, which navigates nowhere).
 */
export function shouldPlaySplash(seen: boolean, force: boolean): boolean {
  return force || !seen;
}

/** Plays the mark if it has not played in this tab yet (sign-in), or always with `force`. */
export function playSplash(force = false): void {
  if (typeof window === "undefined") return;
  if (!shouldPlaySplash(splashSeen(), force)) return;
  window.dispatchEvent(new Event(SPLASH_EVENT));
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}
