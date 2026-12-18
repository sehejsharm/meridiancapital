/**
 * Mints a short-lived WebSocket ticket and returns the full socket URL.
 *
 * Vercel's serverless runtime cannot hold a long-lived socket, so the browser
 * connects straight to the Oracle host. It gets a ~60s single-purpose ticket
 * rather than the session token, so a URL captured in a log is worthless within
 * the minute and can never be replayed against the REST API.
 */

import { NextRequest, NextResponse } from "next/server";

import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, ApiError, callApi, websocketUrl } from "@/lib/server-api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const TICKET_TIMEOUT_MS = 10_000;

export async function POST(request: NextRequest) {
  if (!sameOrigin(request.headers)) {
    return NextResponse.json({ detail: "refused: this request did not come from the desk itself" }, { status: 403 });
  }
  try {
    const { ticket, expires_in } = await callApi<{ ticket: string; expires_in: number }>(
      "/api/auth/ws-ticket",
      // A ticket is a quick read; the browser retries the socket on its own, so a slow
      // control plane is better answered with a 504 now than a request left hanging.
      { method: "POST", timeoutMs: TICKET_TIMEOUT_MS },
    );
    return NextResponse.json({ url: websocketUrl(ticket), expiresIn: expires_in });
  } catch (error) {
    if (error instanceof ConfigError) {
      return NextResponse.json({ detail: error.message }, { status: 503 });
    }
    if (error instanceof DOMException && (error.name === "TimeoutError" || error.name === "AbortError")) {
      return NextResponse.json({ detail: "control plane did not answer in time" }, { status: 504 });
    }
    if (error instanceof ApiError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    return NextResponse.json({ detail: "control plane unreachable" }, { status: 502 });
  }
}
