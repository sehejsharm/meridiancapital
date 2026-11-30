/**
 * Which paths answer without a session (proxy.ts). Pure: the tests import it.
 *
 * "/" (the welcome) and "/investor" are matched exactly — "/" as a prefix would
 * make every page public. The rest cover their children too: /api/session
 * covers /passkey and /claim, which have to answer before a session exists;
 * /sw.js and /offline must answer without one (the service worker is fetched
 * on the browser's own schedule, and the offline page is stored before anyone
 * is signed in).
 */
export const EXACT_PUBLIC_PATHS = ["/", "/investor"];
export const PUBLIC_PATHS = ["/login", "/api/session", "/offline", "/sw.js"];

export function isPublicPath(pathname: string): boolean {
  if (EXACT_PUBLIC_PATHS.includes(pathname)) return true;
  return PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}
