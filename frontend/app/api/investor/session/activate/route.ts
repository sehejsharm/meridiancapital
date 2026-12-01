/**
 * Partner activation, step one: invite code, username and password. The control
 * plane answers with the authenticator enrolment link (otpauth://), which goes
 * straight back to the page that asked and is never stored or logged here.
 */

import { NextRequest, NextResponse } from "next/server";

import { clientIp, overLimit } from "@/lib/edge-throttle";
import { HONEYPOT_FIELD } from "@/lib/honeypot";
import { partnerDetail } from "@/lib/investor/messages";
import { NO_STORE, foreign } from "@/lib/investor/server";
import {
  normalizeInviteCode,
  normalizeUsername,
  parseOtpauth,
  passwordIssues,
  validInviteCode,
  validUsername,
} from "@/lib/investor/validate";
import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, clientIpHeaders, controlPlane } from "@/lib/server-api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function refuse(status: number, detail: string) {
  return NextResponse.json({ detail }, { status, headers: NO_STORE });
}

export async function POST(request: NextRequest) {
  if (!sameOrigin(request.headers)) return foreign();
  const wait = overLimit(`investor:${clientIp(request)}`);
  if (wait !== null) {
    return NextResponse.json({ detail: partnerDetail("activate", 429, "") }, { status: 429, headers: { ...NO_STORE, "Retry-After": String(wait) } });
  }

  let code: string, username: string, password: string;
  try {
    const body = (await request.json()) as Record<string, unknown>;
    if (typeof body[HONEYPOT_FIELD] === "string" && body[HONEYPOT_FIELD] !== "") {
      await new Promise((r) => setTimeout(r, 600));
      return refuse(400, partnerDetail("activate", 400, ""));
    }
    code = typeof body.code === "string" ? normalizeInviteCode(body.code) : "";
    username = typeof body.username === "string" ? normalizeUsername(body.username) : "";
    password = typeof body.password === "string" ? body.password : "";
  } catch {
    return refuse(400, "malformed request");
  }
  if (!validInviteCode(code)) return refuse(400, partnerDetail("activate", 400, ""));
  if (!validUsername(username)) return refuse(400, "Choose a username of 3 to 32 letters, digits, dots, dashes or underscores.");
  const issues = passwordIssues(password, username);
  if (issues.length) return refuse(400, `Password: ${issues.join("; ").toLowerCase()}.`);

  try {
    const res = await controlPlane("/api/investor/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...clientIpHeaders(request) },
      body: JSON.stringify({ code, username, password }),
      signal: AbortSignal.timeout(20_000),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    if (res.ok && typeof data.otpauth_uri === "string" && parseOtpauth(data.otpauth_uri)) {
      return NextResponse.json({ otpauth_uri: data.otpauth_uri }, { headers: NO_STORE });
    }
    const status = res.ok ? 502 : res.status;
    return refuse(status, partnerDetail("activate", status, data.detail));
  } catch (error) {
    const status = error instanceof ConfigError ? 503 : 502;
    return refuse(status, partnerDetail("activate", status, ""));
  }
}
