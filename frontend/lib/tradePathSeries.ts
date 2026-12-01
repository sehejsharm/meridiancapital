/**
 * A trade's stored price path (GET /api/trades/{id}/path, app/trade_paths.py) as chart series.
 *
 * Times are Indian wall-clock written as if UTC, the way the NIFTY chart's bars are: the
 * chart library draws in UTC, so 11:20 IST sits at 11:20 on the axis wherever the viewer is.
 */

export interface TradePath {
  trade_id: number;
  session_date: string;
  entry: string | null;            // "HH:MM:SS"
  exit: string | null;
  option: [string, number][];      // ["HH:MM" or "HH:MM:SS", premium]
  spot: [string, number][];        // ["HH:MM", NIFTY]
  option_source: string | null;
  option_resolution: "tick" | "minute" | null;
  option_coverage: number | null;
  spot_source: string | null;
  spot_coverage?: number | null;
  minutes?: [string, number][];
  minutes_source?: string | null;
  minutes_complete?: boolean;
}

export interface SeriesPoint {
  time: number;
  value: number;
}

/** "2026-11-10" + "11:20" / "11:20:05" -> seconds, IST wall-clock read as UTC. NaN when unreadable. */
export function chartSeconds(day: string, hms: string): number {
  const d = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  const t = /^(\d{1,2}):(\d{2})(?::(\d{2}))?/.exec(hms);
  if (!d || !t) return Number.NaN;
  return Date.UTC(+d[1], +d[2] - 1, +d[3], +t[1], +t[2], t[3] ? +t[3] : 0) / 1000;
}

/** Points in time order with one value per second (the last kept): the chart refuses repeated times. */
export function toSeries(day: string, points: readonly (readonly [string, number])[] | null | undefined): SeriesPoint[] {
  const by = new Map<number, number>();
  for (const [t, v] of points ?? []) {
    const s = chartSeconds(day, t);
    if (Number.isFinite(s) && Number.isFinite(v)) by.set(s, v);
  }
  return [...by.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({ time, value }));
}

/** What the screen says under the chart: where each line came from and how much of the trade it covers. */
export function describePath(p: TradePath | null | undefined): { option: string; spot: string; empty: boolean } {
  if (!p) return { option: "No path stored for this trade yet.", spot: "", empty: true };
  const pct = (c: number | null | undefined) => (c == null ? "" : `, ${Math.round(c * 100)}% of its minutes`);
  const option = p.option.length
    ? `Option: ${p.option_source ?? "recorded"}${p.option_resolution === "tick" ? " (every few seconds)" : " (one price a minute)"}${pct(p.option_coverage)}`
    : "Option: no prices were kept for this trade's window.";
  const spot = p.spot.length ? `NIFTY: ${p.spot_source ?? "recorded"}${pct(p.spot_coverage)}` : "NIFTY: no index level kept for this window.";
  return { option, spot, empty: !p.option.length && !p.spot.length };
}
