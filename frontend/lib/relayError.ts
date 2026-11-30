/**
 * Sign-in errors the operator can act on. Pure: the tests import it, and both
 * the server routes (lib/server-api.ts) and the login page use it.
 */

/**
 * The control plane's relay lock refused the dashboard: Vercel's
 * MERIDIAN_RELAY_SECRET is not the VM's. Every sign-in fails until it matches,
 * and "forbidden" alone told the operator nothing.
 */
export const RELAY_MISMATCH_MESSAGE =
  "The dashboard cannot reach the trading server right now (its connection check was refused). Owner: see the runbook, \"Dashboard says forbidden\".";

/** The detail to show for a control-plane answer to a sign-in or passkey call. */
export function signInDetail(status: number, detail: unknown, fallback = "sign-in failed"): string {
  const text = typeof detail === "string" ? detail.trim() : "";
  if (status === 403 && text.toLowerCase() === "forbidden") return RELAY_MISMATCH_MESSAGE;
  if (status === 401 && (!text || text === "invalid password")) {
    return "That operator name or password is not right.";
  }
  if (status === 429) return text || "Too many attempts — wait a minute and try again.";
  if (status === 502 || status === 504) {
    return text || "The server could not be reached. It may be restarting — try again shortly.";
  }
  return text || fallback;
}
