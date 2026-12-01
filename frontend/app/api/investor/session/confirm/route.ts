/**
 * Partner activation, step two: the first six-digit code from the newly enrolled
 * authenticator proves the enrolment worked. Should the control plane sign the
 * partner in there and then (a token in its answer), the session is kept in the
 * investor cookie; otherwise the page sends them to sign in.
 */

import { NextRequest, NextResponse } from "next/server";

import { clientIp, overLimit } from "@/lib/edge-throttle";
import { partnerDetail } from "@/lib/investor/messages";
import { NO_STORE, foreign, setInvestorCookie } from "@/lib/investor/server";
import { isPartnerToken, normalizeInviteCode, normalizeTotp, validInviteCode, validTotp } from "@/lib/investor/validate";
import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, clientIpHeaders, controlPlane } from "@/lib/server-api";
import { investorSealingAvailable } from "@/lib/session-cookie";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function refuse(status: number, detail: string) {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

export async function POST(request: NextRequest) {
  if (!sameOrigin(request.headers)) return foreign();
  const wait = overLimit(`investor:${clientIp(request)}`);
  if (wait !== null) {
    return NextResponse.json({ detail: partnerDetail("confirm", 429, "") }, { status: 429, headers: { ...NO_STORE, "Retry-After": String(wait) } });
  }

  let code: string, totp: string;
  try {
    const body = (await request.json()) as Record<string, unknown>;
    code = typeof body.code === "string" ? normalizeInviteCode(body.code) : "";
    totp = typeof body.totp === "string" ? normalizeTotp(body.totp) : "";
  } catch {
    return refuse(400, "malformed request");
  }
  if (!validInviteCode(code)) return refuse(400, partnerDetail("activate", 400, ""));
  if (!validTotp(totp)) return refuse(400, partnerDetail("confirm", 400, ""));

  try {
    const res = await controlPlane("/api/investor/activate/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...clientIpHeaders(request) },
      body: JSON.stringify({ code, totp }),
      signal: AbortSignal.timeout(20_000),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    if (!res.ok) return refuse(res.status, partnerDetail("confirm", res.status, data.detail));
    const response = NextResponse.json({ ok: true, signed_in: false }, { headers: NO_STORE });
    if (typeof data.token === "string" && isPartnerToken(data.token, data) && investorSealingAvailable()) {
      const signedIn = NextResponse.json({ ok: true, signed_in: true }, { headers: NO_STORE });
      await setInvestorCookie(signedIn, data.token, Number(data.expires_in) || 0);
      return signedIn;
    }
    return response;
  } catch (error) {
    const status = error instanceof ConfigError ? 503 : 502;
    return refuse(status, partnerDetail("confirm", status, ""));
  }
}
