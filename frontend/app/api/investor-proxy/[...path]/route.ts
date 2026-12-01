/**
 * The partners' relay: forwards a partner's read to /api/investor/* on the control
 * plane with the relay proof and the partner's own bearer token, and nothing else.
 *
 *  - Only the read endpoints of docs/FUND_ACCOUNTING.md, by allow-list
 *    (lib/investor/relayPolicy.ts): GET only, no other path, no traversal, only
 *    the query parameters those endpoints take.
 *  - Only the investor cookie: the desk's session is never read here, and a desk
 *    cookie under the investor name does not open (it is sealed under another key).
 *  - Only from the portal's own pages (Fetch Metadata), on top of SameSite=Strict.
 *  - A session the control plane no longer honours is cleared at once.
 */

import { NextRequest, NextResponse } from "next/server";

import { investorFetchAllowed, investorRelayTarget } from "@/lib/investor/relayPolicy";
import { NO_STORE, clearInvestorCookie, foreign, investorToken } from "@/lib/investor/server";
import { sameOrigin } from "@/lib/request-guard";
import { ConfigError, apiBase, clientIpHeaders } from "@/lib/server-api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function relay(request: NextRequest, segments: string[]) {
  const decision = investorRelayTarget(request.method, segments, request.nextUrl.search);
  if (!decision.ok) return NextResponse.json({ detail: decision.detail }, { status: decision.status, headers: NO_STORE });
  if (!investorFetchAllowed(request.headers)) return foreign();

  const token = await investorToken();
  if (!token) {
    const response = NextResponse.json({ detail: "not signed in" }, { status: 401, headers: NO_STORE });
    clearInvestorCookie(response);
    return response;
  }

  const pdf = /\.pdf$/.test(segments[segments.length - 1] ?? "");
  const limitMs = pdf ? 120_000 : 30_000;
  try {
    const upstream = await fetch(`${apiBase()}${decision.path}`, {
      method: "GET",
      headers: { ...clientIpHeaders(request), Authorization: `Bearer ${token}`, Accept: pdf ? "application/pdf" : "application/json" },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(limitMs),
    });
    // Bytes, not text: a PDF re-encoded through a JS string is a corrupt PDF.
    const payload = await upstream.arrayBuffer();
    const headers = new Headers({
      "Content-Type": upstream.headers.get("content-type") ?? "application/json",
      ...NO_STORE,
      "X-Content-Type-Options": "nosniff",
    });
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) headers.set("Content-Disposition", disposition);
    else if (pdf) headers.set("Content-Disposition", `attachment; filename="Meridian-statement-${segments[1]}"`);
    const response = new NextResponse(payload, { status: upstream.status, headers });
    if (upstream.status === 401) clearInvestorCookie(response);
    return response;
  } catch (error) {
    if (error instanceof ConfigError) return NextResponse.json({ detail: "the portal is not configured" }, { status: 503, headers: NO_STORE });
    if (error instanceof DOMException && (error.name === "TimeoutError" || error.name === "AbortError")) {
      return NextResponse.json({ detail: "the server did not answer in time" }, { status: 504, headers: NO_STORE });
    }
    return NextResponse.json({ detail: "the server could not be reached" }, { status: 502, headers: NO_STORE });
  }
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, ctx: Ctx) {
  return relay(request, (await ctx.params).path);
}

// Every other method is refused (405 from the allow-list), after the same-origin check.
async function refuse(request: NextRequest, ctx: Ctx) {
  if (!sameOrigin(request.headers)) return foreign();
  return relay(request, (await ctx.params).path);
}

export async function POST(request: NextRequest, ctx: Ctx) {
  return refuse(request, ctx);
}

export async function PUT(request: NextRequest, ctx: Ctx) {
  return refuse(request, ctx);
}

export async function PATCH(request: NextRequest, ctx: Ctx) {
  return refuse(request, ctx);
}

export async function DELETE(request: NextRequest, ctx: Ctx) {
  return refuse(request, ctx);
}
