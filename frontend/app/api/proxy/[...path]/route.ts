/**
 * Relays dashboard calls to the control plane with the session token attached.
 *
 * Only paths under /api/ are forwarded, so a crafted path cannot reach the
 * WebSocket route or anything else the control plane exposes. Anything that
 * changes something must come from the desk's own pages (no other site can make
 * the operator's browser send it), and a session the control plane no longer
 * honours is cleared here, so its pages stop opening too.
 */

import { NextRequest, NextResponse } from "next/server";

import { CSRF_HEADER, CSRF_REFUSED, csrfForSession, sameToken } from "@/lib/csrf";
import { deskRelayRefuses } from "@/lib/investor/relayPolicy";
import { sameOrigin } from "@/lib/request-guard";
import { REQUEST_ID_HEADER, failureReason, newRequestId, relayFailure } from "@/lib/requestId";
import { ApiError, ConfigError, apiBase, clearSessionCookie, clientIpHeaders, sessionToken } from "@/lib/server-api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// PATCH carries the partial edits (an operator's display name, an algorithm's name and
// Angel account label). Like POST and DELETE it must come from the desk's own pages.
const ALLOWED_METHODS = new Set(["GET", "POST", "PATCH", "DELETE"]);

// Reads that are asked for once, not polled, and can take a while on the small VM the first
// time (a year of research paths, a year's report, the tax year): two minutes, like downloads.
const SLOW_READS = new Set(["research", "reports", "tax", "tearsheet", "replay", "reliability", "logs", "fund"]);

/**
 * How long the relay waits for the control plane. Polled reads should fail fast and let the
 * next poll try again. Downloads (log CSVs, PDF reports) and the slow reads get two minutes.
 * Actions are never cut short here: a stop can take 150 s of grace while a program sells what
 * it holds, and cutting one off would not undo it on the server, only lose its answer. They get
 * as long as the hosting platform allows.
 */
function timeLimitMs(method: string, segments: string[]): number {
  if (method !== "GET") return 290_000;
  const last = segments[segments.length - 1] ?? "";
  if (/\.(csv|pdf|zip)$/i.test(last) || SLOW_READS.has(segments[0] ?? "") || last === "diff" || last === "shadow") {
    return 120_000;
  }
  return 30_000;
}

async function relay(request: NextRequest, segments: string[]) {
  if (!ALLOWED_METHODS.has(request.method)) {
    return NextResponse.json({ detail: "method not allowed" }, { status: 405 });
  }
  if (request.method !== "GET" && !sameOrigin(request.headers)) {
    return NextResponse.json({ detail: "refused: this request did not come from the desk itself" }, { status: 403 });
  }

  const token = await sessionToken();
  if (!token) {
    return NextResponse.json({ detail: "not signed in" }, { status: 401 });
  }

  // Reject traversal and any attempt to leave the API surface.
  if (segments.some((s) => s === "." || s === ".." || s.includes("/"))) {
    return NextResponse.json({ detail: "invalid path" }, { status: 400 });
  }
  // The partners' endpoints are reached only through their own relay, with their own
  // session (/api/investor-proxy); the desk's relay never forwards there.
  if (deskRelayRefuses(segments)) {
    return NextResponse.json({ detail: "not found" }, { status: 404 });
  }

  // Beyond the same-origin check: a change must carry this session's CSRF token (lib/csrf.ts),
  // which a page on another site can neither read nor compute. Reads never need it.
  let csrf: string | null = null;
  if (request.method !== "GET") {
    const expected = await csrfForSession(token);
    if (expected) {
      csrf = request.headers.get(CSRF_HEADER);
      if (!sameToken(csrf, expected)) {
        return NextResponse.json({ detail: CSRF_REFUSED }, { status: 403 });
      }
    }
  }

  const search = request.nextUrl.search;
  const target = `${apiBase()}/api/${segments.map(encodeURIComponent).join("/")}${search}`;

  let body: string | undefined;
  if (request.method === "POST" || request.method === "PATCH") {
    body = await request.text();
    // The largest legitimate body is an uploaded program (the control plane caps it too).
    if (body.length > 2 * 1024 * 1024) {
      return NextResponse.json({ detail: "request too large" }, { status: 413 });
    }
  }

  const started = performance.now();
  const ifNoneMatch = request.method === "GET" ? request.headers.get("if-none-match") : null;
  const limitMs = timeLimitMs(request.method, segments);
  const id = newRequestId();
  /** A call the control plane never answered: its reason to the page, its line to the log, its id to both. */
  const failed = (status: number, detail: string, error: unknown) => {
    console.error(relayFailure({ id, method: request.method, area: segments[0] ?? "", status, reason: failureReason(error), ms: performance.now() - started }));
    return NextResponse.json({ detail }, { status, headers: { [REQUEST_ID_HEADER]: id } });
  };
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers: {
        // The relay secret (the control plane answers nothing without it) and the
        // visitor's address for the audit log.
        ...clientIpHeaders(request),
        [REQUEST_ID_HEADER]: id,
        Authorization: `Bearer ${token}`,
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(ifNoneMatch ? { "If-None-Match": ifNoneMatch } : {}),
        // The control plane checks it again (app/security.py csrf_check).
        ...(csrf ? { "X-Meridian-CSRF": csrf } : {}),
      },
      body: body || undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(limitMs),
    });

    const timing = [upstream.headers.get("server-timing"), `relay;dur=${(performance.now() - started).toFixed(1)}`]
      .filter(Boolean)
      .join(", ");
    const etag = upstream.headers.get("etag");
    // Unchanged since the dashboard's last poll: a few bytes back instead of the whole answer.
    if (upstream.status === 304) {
      return new NextResponse(null, {
        status: 304,
        headers: { "Cache-Control": "no-store", "Server-Timing": timing, [REQUEST_ID_HEADER]: id, ...(etag ? { ETag: etag } : {}) },
      });
    }

    // Read as bytes, not text: a PDF re-encoded through a JS string is a
    // corrupt PDF. This is a pass-through for every content type.
    const payload = await upstream.arrayBuffer();
    const headers = new Headers({
      "Content-Type": upstream.headers.get("content-type") ?? "application/json",
      "Cache-Control": "no-store",
      [REQUEST_ID_HEADER]: id,
    });
    if (upstream.status >= 500) {
      console.error(relayFailure({ id, method: request.method, area: segments[0] ?? "", status: upstream.status, reason: "answered", ms: performance.now() - started }));
    }
    // Downloads name themselves upstream; without this the browser saves the
    // route segment instead of the report filename.
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) headers.set("Content-Disposition", disposition);
    if (etag) headers.set("ETag", etag);
    // Where a slow call spent its time: "app" is the control plane's own work,
    // "relay" the whole trip from Vercel to the VM and back. A large relay with
    // a small app is the network or DNS, not the server.
    headers.set("Server-Timing", timing);

    const response = new NextResponse(payload, { status: upstream.status, headers });
    // Revoked, signed out elsewhere, or expired: the cookie is worthless now.
    // A wrong password when leaving presentation mode is a 401 too, but the session is fine.
    const isPasswordCheck = segments.join("/") === "auth/verify";
    if (upstream.status === 401 && !isPasswordCheck) clearSessionCookie(response);
    return response;
  } catch (error) {
    if (error instanceof ConfigError) return failed(503, error.message, error);
    // The VM did not answer in time: say so at once instead of leaving the page waiting
    // (and the next poll queued behind it) until the hosting platform gives up.
    if (error instanceof DOMException && (error.name === "TimeoutError" || error.name === "AbortError")) {
      return failed(504, `control plane did not answer within ${Math.round(limitMs / 1000)} s`, error);
    }
    if (error instanceof ApiError) return failed(error.status, error.message, error);
    return failed(502, "control plane unreachable", error);
  }
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, ctx: Ctx) {
  return relay(request, (await ctx.params).path);
}

export async function POST(request: NextRequest, ctx: Ctx) {
  return relay(request, (await ctx.params).path);
}

export async function PATCH(request: NextRequest, ctx: Ctx) {
  return relay(request, (await ctx.params).path);
}

export async function DELETE(request: NextRequest, ctx: Ctx) {
  return relay(request, (await ctx.params).path);
}
