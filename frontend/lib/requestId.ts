/**
 * One id per relayed call, so a click can be followed. The relay makes it; the control plane logs its own line with
 * it, and the line of any slow database statement (backend: app/telemetry.py, shared/db_watch.py); the answer
 * carries it back as X-Request-ID; and a server error shown on a page ends with it. Pure: the tests import it.
 */

export const REQUEST_ID_HEADER = "X-Request-ID";

export function newRequestId(): string {
  return crypto.randomUUID().replace(/-/g, "").slice(0, 12);
}

/** The server's own failures end with the id to look for. A refusal, or a mistake in a form, needs none. */
export function withReference(detail: string, status: number, id: string | null | undefined): string {
  return status >= 500 && id ? `${detail} (ref ${id})` : detail;
}

/** Why a call failed: the error's name and the network's own code (ECONNREFUSED, CERT_HAS_EXPIRED). No address. */
export function failureReason(error: unknown): string {
  if (!(error instanceof Error)) return "unknown";
  const code = (error.cause as { code?: unknown } | undefined)?.code;
  return typeof code === "string" ? `${error.name} ${code}` : error.name;
}

/**
 * One line in the hosting platform's log for a call the control plane failed, or never answered: with the server
 * down, this is the only record there is. The first part of the path only, never an id, a query or an address.
 */
export function relayFailure(f: { id: string; method: string; area: string; status: number; reason: string; ms: number }): string {
  return JSON.stringify({
    level: "error", event: "relay_failure", request_id: f.id, method: f.method,
    area: /^[a-z-]{1,30}$/.test(f.area) ? f.area : "other", status: f.status, reason: f.reason, duration_ms: Math.round(f.ms),
  });
}
