/**
 * Where to go back to after signing in again: the page the session ended on, if it is one of ours.
 *
 * A sign-out for the 30-minute cap or the idle limit (lib/sessionPolicy.ts) sends the browser to
 * the sign-in page with `?next=<the page>`; signing in again returns there. Only an allow-listed
 * same-origin path is ever followed: a page of the desk or of mission control for the desk's sign-in,
 * the partner portal (and one of its sections) for the partners' sign-in. Anything else — another
 * site ("//evil.example", "https://…", "/\\evil"), the sign-in pages themselves, an API route, the
 * other audience's pages — is dropped and the usual landing page is used. Pure: the tests import it.
 */
import { safeNext } from "./request-guard.ts";

/** The desk's pages (app/(desk)) and the signed-in entry pages (app/(entry)). */
export const DESK_RETURN_PREFIXES = [
  "/desk",
  "/metrics",
  "/algos",
  "/trades",
  "/reports",
  "/analytics",
  "/journal",
  "/replay",
  "/reliability",
  "/strategy",
  "/controls",
  "/today",
  "/operator",
  "/admin",
  "/management",
] as const;

export const INVESTOR_RETURN_PATH = "/investor/portal";

export type Audience = "desk" | "investor";

function under(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

/** The allow-listed form of `next`, or null when it must not be followed. */
export function allowedReturn(next: string | null | undefined, audience: Audience): string | null {
  if (!next) return null;
  const safe = safeNext(next);
  if (safe === "/") return null;
  const url = new URL(safe, "https://meridian.invalid");
  const path = url.pathname;
  if (audience === "investor") {
    if (path !== INVESTOR_RETURN_PATH) return null;
    // Only a section anchor survives (#performance); no query string.
    return /^#[a-z][a-z-]{0,31}$/.test(url.hash) ? `${path}${url.hash}` : path;
  }
  if (!DESK_RETURN_PREFIXES.some((p) => under(path, p))) return null;
  // Path segments of ours are letters, digits and a few separators; nothing else is carried.
  if (!/^[A-Za-z0-9/_.\-%]+$/.test(path)) return null;
  const search = url.search.length <= 512 ? url.search : "";
  return `${path}${search}`;
}

/** The sign-in page to send a session that ended to, carrying the page it ended on when allowed. */
export function signInUrl(audience: Audience, current: string | null | undefined, extra: Record<string, string> = {}): string {
  const base = audience === "investor" ? "/investor/login" : "/login";
  const params = new URLSearchParams(extra);
  const back = allowedReturn(current, audience);
  if (back) params.set("next", back);
  const q = params.toString();
  return q ? `${base}?${q}` : base;
}
