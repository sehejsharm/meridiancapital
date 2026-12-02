/**
 * Which paths answer without a session (proxy.ts), and which belong to the
 * partners' (investor) side. Pure: the tests import it.
 *
 * "/" (the welcome) and "/investor" (the partners' landing) are matched exactly —
 * "/" as a prefix would make every page public. The rest cover their children too:
 * /api/session covers /passkey and /claim, which have to answer before a session
 * exists; /sw.js and /offline must answer without one (the service worker is
 * fetched on the browser's own schedule, and the offline page is stored before
 * anyone is signed in). Partner sign-in and activation, and their route handler
 * (/api/investor/session), answer without a session too. So do the public status page
 * and its JSON (/status, /api/public-status): coarse up/degraded/down only (lib/publicStatus.ts).
 */
export const EXACT_PUBLIC_PATHS = ["/", "/investor"];
export const PUBLIC_PATHS = [
  "/login",
  "/api/session",
  "/offline",
  "/sw.js",
  "/investor/login",
  "/investor/activate",
  "/api/investor/session",
  "/status",
  "/api/public-status",
];

function under(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function isPublicPath(pathname: string): boolean {
  if (EXACT_PUBLIC_PATHS.includes(pathname)) return true;
  return PUBLIC_PATHS.some((p) => under(pathname, p));
}

/**
 * The partners' side behind their own sign-in: the portal and the investor relay.
 * These open only with the investor cookie and never with the desk's; everything
 * else under /investor/ that is not public is treated the same way (a partner is
 * sent to the partner sign-in, never to the desk's).
 */
export const INVESTOR_API_PREFIX = "/api/investor-proxy";
export const INVESTOR_LOGIN_PATH = "/investor/login";
export const INVESTOR_HOME_PATH = "/investor/portal";

export function isInvestorZone(pathname: string): boolean {
  if (isPublicPath(pathname)) return false;
  return under(pathname, "/investor") || under(pathname, INVESTOR_API_PREFIX) || under(pathname, "/api/investor");
}
