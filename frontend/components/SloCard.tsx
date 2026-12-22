"use client";

import { useCallback, useEffect, useState } from "react";

import { Card, Empty } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { latencyTone, msText, queueText, targetTone, topGroups } from "@/lib/reliability";
import { errorText } from "@/lib/resource";
import type { SloReport } from "@/lib/types";

const TONE = {
  good: "text-good",
  warning: "text-warning",
  critical: "text-critical",
  neutral: "text-ink",
} as const;

/**
 * Service levels from the API's own measurements (backend app/telemetry.py): availability (requests
 * not answered with a server error) and latency p50/p95/p99 per route group over the last hour, and how
 * often the market data was fresh in market hours. In memory on the server, so they start again when
 * the API restarts. The targets are reference lines, not owner-approved objectives.
 */
export function SloCard() {
  const [data, setData] = useState<SloReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setData(await apiGet<SloReport>("/reliability/slo"));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);
  useEffect(() => pollWhileVisible(() => void load(), 60_000), [load]);

  return (
    <Card
      title="Service levels"
      subtitle="From the API's own requests in the last hour and feed samples in market hours today; they start again when the API restarts"
    >
      {!data ? (
        <Empty>{error ? `Could not read the service levels (${error}).` : "Reading…"}</Empty>
      ) : (
        <div className="space-y-4">
          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-ink-muted">Availability</dt>
              <dd className={`text-xl font-semibold tabular-nums ${TONE[targetTone(data.availability_pct, data.targets.availability_pct)]}`}>
                {data.availability_pct == null ? "—" : `${data.availability_pct.toFixed(2)}%`}
              </dd>
              <dd className="text-2xs text-ink-muted">
                {data.requests} requests, {data.errors} server errors · target {data.targets.availability_pct}%
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Latency p50 / p95{data.p99_ms === undefined ? "" : " / p99"}</dt>
              <dd className={`text-xl font-semibold tabular-nums ${TONE[latencyTone(data.p95_ms, data.targets.p95_ms)]}`}>
                {msText(data.p50_ms)} / {msText(data.p95_ms)}{data.p99_ms === undefined ? "" : ` / ${msText(data.p99_ms)}`}
              </dd>
              <dd className="text-2xs text-ink-muted">
                all routes · p95 target {msText(data.targets.p95_ms)}
                {data.read_queue ? ` · ${queueText(data.read_queue)}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Feed freshness</dt>
              <dd className={`text-xl font-semibold tabular-nums ${TONE[targetTone(data.feed.fresh_pct, data.targets.feed_fresh_pct)]}`}>
                {data.feed.fresh_pct == null ? "—" : `${data.feed.fresh_pct.toFixed(1)}%`}
              </dd>
              <dd className="text-2xs text-ink-muted">
                {data.feed.samples ? `${data.feed.samples} market-hours samples` : "no market-hours samples yet"} · target{" "}
                {data.targets.feed_fresh_pct}%
              </dd>
            </div>
          </dl>
          {data.groups.length > 0 && (
            <table className="w-full table-fixed text-left text-2xs tabular-nums">
              <thead className="text-ink-muted">
                <tr>
                  <th scope="col" className="w-2/5 py-1 font-normal">Route group</th>
                  <th scope="col" className="py-1 font-normal">Requests</th>
                  <th scope="col" className="py-1 font-normal">Avail.</th>
                  <th scope="col" className="py-1 font-normal">p50</th>
                  <th scope="col" className="py-1 font-normal">p95</th>
                </tr>
              </thead>
              <tbody>
                {topGroups(data.groups).map((g) => (
                  <tr key={g.group} className="border-t border-hairline">
                    <td className="truncate py-1 text-ink">{g.group}</td>
                    <td className="py-1">{g.requests}</td>
                    <td className={`py-1 ${TONE[targetTone(g.availability_pct, data.targets.availability_pct)]}`}>
                      {g.availability_pct.toFixed(1)}%
                    </td>
                    <td className="py-1">{msText(g.p50_ms)}</td>
                    <td className={`py-1 ${TONE[latencyTone(g.p95_ms, data.targets.p95_ms)]}`}>{msText(g.p95_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </Card>
  );
}
