/**
 * The partner's own security actions (/api/investor/session/security), relayed to the control plane's /api/investor/*.
 * A fixed list, each with its own fields: nothing else leaves this route.
 *
 *   POST { action: "password", current, new, totp }       → change the password (signs out everywhere)
 *   POST { action: "recovery-codes", password, totp }      → ten new one-time recovery codes (shown once)
 *   POST { action: "reset-request" }                       → signed in: ask the owner for an authenticator reset
 *   POST { action: "reset-request", username, password }   → from the sign-in page, for a lost authenticator
 *
 * Same cookie, same origin checks and same rate limit as the sign-in route.
 */

import { NextRequest, NextResponse } from "next/server";

import { clientIp, overLimit } from "@/lib/edge-throttle";
import { NO_STORE, clearInvestorCookie, foreign, investorToken } from "@/lib/investor/server";
import { normalizeTotp, normalizeUsername, validTotp, validUsername } from "@/lib/investor/validate";
import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, clientIpHeaders, controlPlane } from "@/lib/server-api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const text = (v: unknown, max = 512) => (typeof v === "string" && v.length > 0 && v.length <= max ? v : null);

export async function POST(request: NextRequest) {
  if (!sameOrigin(request.headers)) return foreign();
  const wait = overLimit(`investor-security:${clientIp(request)}`);
  if (wait !== null) {
    return NextResponse.json({ detail: "Too many attempts. Please wait a few minutes." },
      { status: 429, headers: { ...NO_STORE, "Retry-After": String(wait) } });
  }
  let body: Record<string, unknown>;
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return NextResponse.json({ detail: "malformed request" }, { status: 400, headers: NO_STORE });
  }
  const token = await investorToken();
  let path: string;
  let payload: Record<string, unknown> | null = null;
  const totp = typeof body.totp === "string" ? normalizeTotp(body.totp) : "";
  switch (body.action) {
    case "password":
      if (!text(body.current) || !text(body.new) || !validTotp(totp)) {
        return NextResponse.json({ detail: "Fill in your current password, a new password and a code from your authenticator." }, { status: 400, headers: NO_STORE });
      }
      path = "/api/investor/password";
      payload = { current: body.current, new: body.new, totp };
      break;
    case "recovery-codes":
      if (!text(body.password) || !validTotp(totp)) {
        return NextResponse.json({ detail: "Fill in your password and a code from your authenticator." }, { status: 400, headers: NO_STORE });
      }
      path = "/api/investor/recovery-codes";
      payload = { password: body.password, totp };
      break;
    case "reset-request":
      if (token) {
        path = "/api/investor/security/reset-request";
      } else {
        const username = typeof body.username === "string" ? normalizeUsername(body.username) : "";
        if (!validUsername(username) || !text(body.password)) {
          return NextResponse.json({ detail: "Fill in your username and password." }, { status: 400, headers: NO_STORE });
        }
        path = "/api/investor/reset-request";
        payload = { username, password: body.password };
      }
      break;
    default:
      return NextResponse.json({ detail: "not found" }, { status: 404, headers: NO_STORE });
  }
  const needsToken = path !== "/api/investor/reset-request";
  if (needsToken && !token) {
    const response = NextResponse.json({ detail: "not signed in" }, { status: 401, headers: NO_STORE });
    clearInvestorCookie(response);
    return response;
  }
  try {
    const res = await controlPlane(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...clientIpHeaders(request),
        ...(needsToken ? { Authorization: `Bearer ${token}` } : {}) },
      body: payload ? JSON.stringify(payload) : undefined,
      signal: AbortSignal.timeout(20_000),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    const response = NextResponse.json(data, { status: res.status, headers: NO_STORE });
    // A password change ends every session: this one's cookie goes too.
    if (res.status === 401 || (res.ok && data.signed_out === true)) clearInvestorCookie(response);
    return response;
  } catch (error) {
    const status = error instanceof ConfigError ? 503 : 502;
    return NextResponse.json({ detail: "The portal could not be reached. Please try again shortly." }, { status, headers: NO_STORE });
  }
}
