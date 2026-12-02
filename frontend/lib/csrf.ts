/**
 * The desk's CSRF token: bound to the session, beyond the same-origin check.
 *
 * The browser's session cookie is what a forged cross-site request would ride on,
 * and it reaches only this deployment's relay (/api/proxy). So every change relayed
 * from a page must also carry X-Meridian-CSRF, a value a page on another site cannot
 * read or compute:
 *
 *   HMAC-SHA256(MERIDIAN_RELAY_SECRET, "meridian-csrf-v1:<sub>:<dev>:<at>")
 *
 * over the session token's subject, device and sign-in time (stable across
 * renewals). The control plane derives the same value from the same secret
 * (app/security.py csrf_token) and checks it again; nothing is stored on either side.
 * The value reaches the page in a readable, SameSite=Strict cookie set with the session
 * (and re-set by proxy.ts on any page load where it is missing or stale).
 *
 * Imported by proxy.ts, route handlers and tests: Web Crypto only, no server-only imports.
 */

import { b64u, unb64u } from "./session-cookie.ts";

export const CSRF_HEADER = "x-meridian-csrf";
export const CSRF_REFUSED = "refused: this page's request token is missing or out of date — reload the page";

/** "__Host-" on the real deployment, like the session cookie. Readable by the page on purpose. */
export function csrfCookieName(): string {
  return process.env.VERCEL === "1" ? "__Host-meridian_csrf" : "meridian_csrf";
}

export function csrfCookieOptions() {
  const secure = process.env.VERCEL === "1" || process.env.NODE_ENV === "production";
  return { httpOnly: false, secure, sameSite: "strict" as const, path: "/" };
}

function relaySecret(): string | null {
  const s = (process.env.MERIDIAN_RELAY_SECRET || "").trim();
  return s ? s : null;
}

/** The claims the token is bound to, read from the (already opened) session token. */
export function csrfClaims(token: string): { sub: string; dev: string; at: string } | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const payload = JSON.parse(new TextDecoder().decode(unb64u(parts[1]))) as Record<string, unknown>;
    const at = payload.at ?? payload.iat;
    return {
      sub: payload.sub == null ? "" : String(payload.sub),
      dev: payload.dev == null ? "" : String(payload.dev),
      at: at == null ? "" : String(at),
    };
  } catch {
    return null;
  }
}

/** Must match app/security.py csrf_token on the control plane. */
export async function csrfTokenFor(secret: string, claims: { sub: string; dev: string; at: string }): Promise<string> {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(`meridian-csrf-v1:${claims.sub}:${claims.dev}:${claims.at}`));
  return `v1.${b64u(new Uint8Array(sig))}`;
}

/** This session's token, or null when there is no relay secret (then the control plane answers nothing anyway). */
export async function csrfForSession(token: string): Promise<string | null> {
  const secret = relaySecret();
  const claims = csrfClaims(token);
  if (!secret || !claims) return null;
  return csrfTokenFor(secret, claims);
}

/** Constant-time comparison of two short ASCII strings. */
export function sameToken(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
