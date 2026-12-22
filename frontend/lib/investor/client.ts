"use client";

/**
 * The portal's calls, from the browser. Reads go through the partners' relay
 * (/api/investor-proxy), sign-in and sign-out through /api/investor/session —
 * never the desk's relay. A 401 means the session is over: back to sign-in.
 */

import { clearInvestorMarks } from "./guard";
import { signInUrl } from "../returnPath";
import { NoAnswer, answerWithin } from "../timeLimits";

/** The portal and its open section, which a sign-in may return to (lib/returnPath.ts). */
function portalHere(): string {
  return `${window.location.pathname}${window.location.hash}`;
}

export class PortalError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** A read the backend does not have yet (not deployed): the portal shows "being prepared". */
export function notReady(error: unknown): boolean {
  return error instanceof PortalError && (error.status === 404 || error.status === 501);
}

/** The partners' relay gives the server 30 s. */
const PORTAL_LIMIT_MS = 40_000;

export async function portalGet(path: string): Promise<unknown> {
  const res = await answerWithin(PORTAL_LIMIT_MS, (signal) =>
    fetch(`/api/investor-proxy${path}`, { cache: "no-store", credentials: "same-origin", signal }),
  ).catch((error: unknown) => {
    throw error instanceof NoAnswer ? new PortalError(504, error.message) : error;
  });
  if (res.status === 401) {
    clearInvestorMarks();
    window.location.replace(signInUrl("investor", portalHere(), { expired: "1" }));
    throw new PortalError(401, "signed out");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* not JSON */
    }
    throw new PortalError(res.status, detail);
  }
  return res.json();
}

export async function sessionPost(path: "" | "/activate" | "/confirm", body: unknown): Promise<{ ok: boolean; status: number; data: Record<string, unknown> }> {
  try {
    const res = await fetch(`/api/investor/session${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(body),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    return { ok: res.ok, status: res.status, data };
  } catch {
    return { ok: false, status: 0, data: { detail: "The portal could not be reached. Check your connection and try again." } };
  }
}

let leaving = false;

export async function investorSignOut(reason: "signedout" | "expired" | "away" = "signedout"): Promise<void> {
  if (leaving) return;
  leaving = true;
  // A session that ended by itself comes back to the same section after signing in again.
  const target = reason === "signedout" ? `/investor/login?${reason}=1` : signInUrl("investor", portalHere(), { [reason]: "1" });
  clearInvestorMarks();
  try {
    await fetch("/api/investor/session", { method: "DELETE", credentials: "same-origin", keepalive: true });
  } catch {
    /* the cookie's own seal still ends it */
  }
  window.location.replace(target);
}
