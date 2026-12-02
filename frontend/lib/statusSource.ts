import "server-only";

import { normaliseStatus, RateWindow, TtlCache, unreachable, type PublicStatus } from "./publicStatus";
import { controlPlane } from "./server-api";

/**
 * Where the public status page and /api/public-status read from: the control plane's
 * /api/public/status, at most once every 15 s per server instance whoever asks, and at most
 * 30 requests a minute per visitor (lib/publicStatus.ts). No session is involved.
 */
const cache = new TtlCache<PublicStatus>(15_000);
const limiter = new RateWindow(30);

export function visitorKey(headers: Headers): string {
  return headers.get("x-forwarded-for")?.split(",")[0]?.trim() || headers.get("x-real-ip") || "unknown";
}

/** Seconds to wait when this visitor is over the limit, else null. */
export function overLimit(headers: Headers): number | null {
  return limiter.over(visitorKey(headers));
}

export async function readPublicStatus(): Promise<PublicStatus> {
  return cache.get(async () => {
    try {
      const res = await controlPlane("/api/public/status", { cache: "no-store", signal: AbortSignal.timeout(8000) });
      if (!res.ok) return unreachable();
      return normaliseStatus(await res.json());
    } catch {
      return unreachable();
    }
  });
}
