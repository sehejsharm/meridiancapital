/**
 * Partner sign-in and sign-out, relayed to the control plane's /api/investor/*.
 *
 *   POST   → { username, password, totp }: a partner session in the investor cookie.
 *   DELETE → sign out: the session ends on the control plane, then here.
 *
 * Separate from the desk's /api/session in every way: its own cookie, sealed under
 * its own key, SameSite=Strict, capped at 30 minutes; it never reads or sets the
 * desk's cookie, and sends no device secret (partners have no device approval).
 */

import { NextRequest, NextResponse } from "next/server";

import { clientIp, overLimit } from "@/lib/edge-throttle";
import { HONEYPOT_FIELD } from "@/lib/honeypot";
import { partnerDetail } from "@/lib/investor/messages";
import { NO_STORE, clearInvestorCookie, foreign, investorToken, setInvestorCookie } from "@/lib/investor/server";
import { isPartnerToken, normalizeTotp, normalizeUsername, validTotp, validUsername } from "@/lib/investor/validate";
import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, clientIpHeaders, controlPlane } from "@/lib/server-api";
import { investorSealingAvailable } from "@/lib/session-cookie";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const WRONG = () => NextResponse.json({ detail: partnerDetail("login", 401, "") }, { status: 401, headers: NO_STORE });

export async function POST(request: NextRequest) {
  if (!sameOrigin(request.headers)) return foreign();
  const wait = overLimit(`investor:${clientIp(request)}`);
  if (wait !== null) {
    return NextResponse.json(
      { detail: partnerDetail("login", 429, "") },
      { status: 429, headers: { ...NO_STORE, "Retry-After": String(wait) } },
    );
  }
  if (!investorSealingAvailable()) {
    return NextResponse.json({ detail: partnerDetail("login", 503, "") }, { status: 503, headers: NO_STORE });
  }

  let username: string, password: string, totp: string;
  try {
    const body = (await request.json()) as Record<string, unknown>;
    if (typeof body[HONEYPOT_FIELD] === "string" && body[HONEYPOT_FIELD] !== "") {
      await new Promise((r) => setTimeout(r, 600));
      return WRONG();
    }
    username = typeof body.username === "string" ? normalizeUsername(body.username) : "";
    password = typeof body.password === "string" ? body.password : "";
    totp = typeof body.totp === "string" ? normalizeTotp(body.totp) : "";
  } catch {
    return NextResponse.json({ detail: "malformed request" }, { status: 400, headers: NO_STORE });
  }
  // The same answer as a wrong password: the form already said what shape each field takes.
  if (!validUsername(username) || !password || password.length > 512 || !validTotp(totp)) return WRONG();

  try {
    const res = await controlPlane("/api/investor/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...clientIpHeaders(request) },
      body: JSON.stringify({ username, password, totp }),
      signal: AbortSignal.timeout(20_000),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    if (res.ok && typeof data.token === "string" && isPartnerToken(data.token, data)) {
      const response = NextResponse.json({ ok: true }, { headers: NO_STORE });
      await setInvestorCookie(response, data.token, Number(data.expires_in) || 0);
      return response;
    }
    const status = res.ok ? 502 : res.status;
    return NextResponse.json({ detail: partnerDetail("login", status, data.detail) }, { status, headers: NO_STORE });
  } catch (error) {
    const status = error instanceof ConfigError ? 503 : 502;
    return NextResponse.json({ detail: partnerDetail("login", status, "") }, { status, headers: NO_STORE });
  }
}

export async function DELETE(request: NextRequest) {
  if (!sameOrigin(request.headers)) return foreign();
  const token = await investorToken();
  if (token) {
    try {
      await controlPlane("/api/investor/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, ...clientIpHeaders(request) },
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      /* the cookie goes regardless */
    }
  }
  const response = NextResponse.json({ ok: true }, { headers: NO_STORE });
  clearInvestorCookie(response);
  return response;
}
