/**
 * The public status as JSON, for an outside monitor: {"status", "components": {"api", "feed",
 * "backup"}, "market_open"}, each "up" | "degraded" | "down". No session, nothing else
 * (lib/publicStatus.ts); cached 15 s and limited to 30 requests a minute per caller.
 */

import { NextRequest, NextResponse } from "next/server";

import { publicJson } from "@/lib/publicStatus";
import { overLimit, readPublicStatus } from "@/lib/statusSource";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const wait = overLimit(request.headers);
  if (wait !== null) {
    return NextResponse.json({ detail: "too many requests" }, { status: 429, headers: { "Retry-After": String(wait) } });
  }
  const status = await readPublicStatus();
  return NextResponse.json(publicJson(status), {
    status: status.reached ? 200 : 503,
    headers: { "Cache-Control": "no-store" },
  });
}
