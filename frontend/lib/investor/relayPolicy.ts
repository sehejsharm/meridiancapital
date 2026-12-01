/**
 * What the partners' relay (/api/investor-proxy) may forward, and what the desk's
 * relay (/api/proxy) must refuse. Pure: the tests import it.
 *
 * The investor relay is an allow-list, not a prefix: it forwards a GET of one of
 * the read endpoints in docs/FUND_ACCOUNTING.md ("Investor") to the same path
 * under /api/investor/ on the control plane, with only the query parameters those
 * endpoints take. Nothing else leaves it: no write, no other path, no traversal.
 * Sign-in, activation and sign-out go through /api/investor/session instead.
 */

const PERIOD = /^\d{4}(?:-(?:0[1-9]|1[0-2]|Q[1-4]|H[12]))?$/;

/** The read endpoints, as path segments after /api/investor/. */
const READS: ((segments: string[]) => boolean)[] = [
  (s) => s.length === 1 && ["me", "accounts", "nav", "transactions", "statements", "updates", "security"].includes(s[0]),
  (s) => s.length === 2 && s[0] === "statements" && /\.pdf$/.test(s[1]) && PERIOD.test(s[1].slice(0, -4)),
];

/** The query parameters a read may carry, and what each value may look like. */
const QUERY: Record<string, RegExp> = {
  fund_id: /^[A-Za-z0-9_-]{1,64}$/,
  from: /^\d{4}-\d{2}-\d{2}$/,
  to: /^\d{4}-\d{2}-\d{2}$/,
  period: PERIOD,
  limit: /^\d{1,4}$/,
};

export type RelayDecision = { ok: true; path: string } | { ok: false; status: number; detail: string };

/**
 * The control-plane path for a partner's call, or why it is refused.
 * `segments` are the decoded path segments after /api/investor-proxy/.
 */
export function investorRelayTarget(method: string, segments: string[], search: string): RelayDecision {
  if (method !== "GET") return { ok: false, status: 405, detail: "method not allowed" };
  for (const s of segments) {
    if (!/^[A-Za-z0-9._-]{1,64}$/.test(s) || s.startsWith(".")) {
      return { ok: false, status: 400, detail: "invalid path" };
    }
  }
  if (segments.length === 0 || segments.length > 2) return { ok: false, status: 404, detail: "not found" };
  if (!READS.some((allowed) => allowed(segments))) return { ok: false, status: 404, detail: "not found" };

  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const kept = new URLSearchParams();
  const seen = new Set<string>();
  for (const [key, value] of params) {
    const rule = QUERY[key];
    if (!rule || seen.has(key) || !rule.test(value)) return { ok: false, status: 400, detail: "invalid query" };
    seen.add(key);
    kept.set(key, value);
  }
  const query = kept.toString();
  return { ok: true, path: `/api/investor/${segments.join("/")}${query ? `?${query}` : ""}` };
}

/**
 * The desk's relay never reaches the partners' endpoints: a desk session has no
 * business there, and the two audiences stay apart in both directions.
 */
export function deskRelayRefuses(segments: string[]): boolean {
  return (segments[0] ?? "").toLowerCase() === "investor";
}

/**
 * A partner's read must come from the portal itself (or be typed into the
 * address bar): another site cannot even make the browser ask, whatever the
 * cookie says. Fetch Metadata, where the browser sends it.
 */
export function investorFetchAllowed(headers: Headers): boolean {
  const site = headers.get("sec-fetch-site");
  return !site || site === "same-origin" || site === "none";
}
