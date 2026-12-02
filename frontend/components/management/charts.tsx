"use client";

import { useId, useMemo, useRef, useState, type ReactNode } from "react";

import { FitMoney } from "@/components/FitMoney";
import { dayLabel, money, signedPercent } from "@/lib/format";
import {
  corrBucket,
  heatBucket,
  heatGrid,
  meterSegments,
  niceTicks,
  share,
  type Attribution,
  type Correlation,
  type MonthlyPoint,
} from "@/lib/fundMath";

/**
 * Hand-built charts for the control center. SVG plots stretch to their box (viewBox with
 * preserveAspectRatio="none", non-scaling strokes) and every word sits in an HTML layer above,
 * so type stays real CSS pixels at any width. One y-axis per chart, always; a hover layer on
 * every plot; a legend once there are two series; a screen-reader table behind each.
 */

/** Categorical series colours, in fixed order (management.css validates them). */
export const SERIES = ["var(--mc-1)", "var(--mc-2)", "var(--mc-3)", "var(--mc-4)", "var(--mc-5)"] as const;

export interface Series {
  id: string;
  name: string;
  color: string;
  values: (number | null)[];
}

const VB_W = 1000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function shortDate(iso: string, withYear: boolean): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return withYear ? `${MONTHS[Number(m[2]) - 1]} ${m[1].slice(2)}` : `${m[3]} ${MONTHS[Number(m[2]) - 1]}`;
}

export function TimeChart({
  dates,
  series,
  format,
  tipFormat,
  height = 220,
  mode = "line",
  includeZero = false,
  empty = "No days recorded yet.",
  label,
}: {
  dates: string[];
  series: Series[];
  /** Axis labels. */
  format: (v: number) => string;
  /** Tooltip values (exact); the axis format when not given. */
  tipFormat?: (v: number) => string;
  height?: number;
  /** "area" fills under a single line; "underwater" fills from zero down (a drawdown). */
  mode?: "line" | "area" | "underwater";
  includeZero?: boolean;
  empty?: ReactNode;
  label: string;
}) {
  const gid = useId().replace(/:/g, "");
  const plot = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const n = dates.length;
  const tip = tipFormat ?? format;

  const geo = useMemo(() => {
    const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null && Number.isFinite(v));
    if (n < 2 || all.length < 2) return null;
    let lo = Math.min(...all);
    let hi = Math.max(...all);
    if (includeZero || mode === "underwater") {
      lo = Math.min(lo, 0);
      hi = Math.max(hi, 0);
    }
    const span = hi - lo || Math.max(Math.abs(hi) * 0.02, 1e-6);
    const min = mode === "underwater" ? lo - span * 0.08 : lo - span * 0.1;
    const max = mode === "underwater" ? Math.max(hi, 0) + span * 0.04 : hi + span * 0.1;
    const fx = (i: number) => i / (n - 1);
    const fy = (v: number) => 1 - (v - min) / (max - min);
    const paths = series.map((s) => {
      let d = "";
      let open = false;
      s.values.forEach((v, i) => {
        if (v === null || !Number.isFinite(v)) {
          open = false;
          return;
        }
        d += `${open ? "L" : "M"}${(fx(i) * VB_W).toFixed(2)},${(fy(v) * height).toFixed(2)}`;
        open = true;
      });
      return d;
    });
    const zeroY = fy(Math.min(Math.max(0, min), max)) * height;
    const areas =
      mode === "line"
        ? []
        : series.map((s) => {
            const pts = s.values.map((v, i) => (v === null ? null : ([fx(i) * VB_W, fy(v) * height] as const))).filter((p): p is readonly [number, number] => p !== null);
            if (pts.length < 2) return "";
            const base = mode === "underwater" ? zeroY : height;
            return `M${pts[0][0]},${base} ${pts.map(([x, y]) => `L${x.toFixed(2)},${y.toFixed(2)}`).join(" ")} L${pts[pts.length - 1][0]},${base} Z`;
          });
    return { fx, fy, paths, areas, ticks: niceTicks(min, max, 4).filter((t) => t >= min && t <= max), zeroY };
  }, [series, n, height, includeZero, mode]);

  if (!geo) {
    // One recorded day is not "no days": say what there is, and that a line needs two.
    const firstValues = n >= 1 ? series.map((s) => ({ name: s.name, v: s.values[0] })).filter((x) => x.v !== null && x.v !== undefined && Number.isFinite(x.v)) : [];
    return (
      <div className="flex flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-hairline px-4 text-center text-xs text-ink-muted" style={{ height }}>
        {n >= 1 && firstValues.length ? (
          <>
            <span className="text-ink-secondary">
              {n === 1 ? "One day recorded" : `${n} days recorded`} · {dates[0]}
              {firstValues.map((x) => ` · ${x.name}: ${tip(x.v as number)}`).join("")}
            </span>
            <span>The chart draws from the second recorded day.</span>
          </>
        ) : (
          empty
        )}
      </div>
    );
  }

  const withYear = n > 1 && dates[0].slice(0, 4) !== dates[n - 1].slice(0, 4) && n > 120;
  const xIdx = n <= 2 ? [0, n - 1] : [0, Math.round((n - 1) / 3), Math.round(((n - 1) * 2) / 3), n - 1];
  const active = hover;

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const box = plot.current?.getBoundingClientRect();
    if (!box || box.width === 0) return;
    const i = Math.round(((e.clientX - box.left) / box.width) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };
  const pc = (f: number) => `${(f * 100).toFixed(3)}%`;

  return (
    <figure className="min-w-0">
      {series.length > 1 && (
        <figcaption className="mb-2 flex flex-wrap gap-x-4 gap-y-1">
          {series.map((s) => (
            <span key={s.id} className="inline-flex min-w-0 items-center gap-1.5 text-2xs text-ink-secondary">
              <span className="h-0.5 w-3.5 shrink-0 rounded-full" style={{ background: s.color }} aria-hidden="true" />
              <span className="truncate">{s.name}</span>
            </span>
          ))}
        </figcaption>
      )}
      <div className="relative pr-14 sm:pr-16">
        <div
          ref={plot}
          className="mc-reveal relative touch-pan-y"
          style={{ height }}
          onPointerMove={onMove}
          onPointerDown={onMove}
          onPointerLeave={() => setHover(null)}
          role="img"
          aria-label={label}
        >
          <svg viewBox={`0 0 ${VB_W} ${height}`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
            <defs>
              {series.map((s, i) => (
                <linearGradient key={s.id} id={`${gid}-g${i}`} x1="0" x2="0" y1={mode === "underwater" ? "1" : "0"} y2={mode === "underwater" ? "0" : "1"}>
                  <stop offset="0%" stopColor={s.color} stopOpacity={mode === "underwater" ? 0.42 : 0.26} />
                  <stop offset="100%" stopColor={s.color} stopOpacity={0} />
                </linearGradient>
              ))}
            </defs>
            {geo.ticks.map((t) => (
              <line key={t} x1={0} x2={VB_W} y1={geo.fy(t) * height} y2={geo.fy(t) * height} stroke="var(--gridline)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
            ))}
            {(includeZero || mode === "underwater") && (
              <line x1={0} x2={VB_W} y1={geo.zeroY} y2={geo.zeroY} stroke="var(--baseline)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
            )}
            {geo.areas.map((d, i) => (d ? <path key={i} d={d} fill={`url(#${gid}-g${i})`} /> : null))}
            {geo.paths.map((d, i) => (
              <path
                key={i}
                d={d}
                fill="none"
                stroke={series[i].color}
                strokeWidth={series.length > 1 ? 1.6 : 2}
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            ))}
          </svg>
          {/* y labels in the gutter */}
          {geo.ticks.map((t) => (
            <span
              key={t}
              className="pointer-events-none absolute -right-14 w-12 -translate-y-1/2 text-right text-[0.625rem] tabular-nums text-ink-muted sm:-right-16 sm:w-14"
              style={{ top: pc(geo.fy(t)) }}
            >
              {format(t)}
            </span>
          ))}
          {/* the crosshair */}
          {active !== null && (
            <>
              <div className="pointer-events-none absolute inset-y-0 w-px bg-ink/30" style={{ left: pc(geo.fx(active)) }} />
              {series.map((s) => {
                const v = s.values[active];
                if (v === null || v === undefined) return null;
                return (
                  <span
                    key={s.id}
                    className="pointer-events-none absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[color:var(--surface-1)]"
                    style={{ left: pc(geo.fx(active)), top: pc(geo.fy(v)), background: s.color }}
                  />
                );
              })}
              <div
                className={`pointer-events-none absolute top-1 z-10 min-w-[9rem] max-w-[14rem] rounded-lg border border-hairline bg-surface-raised/95 px-2.5 py-2 shadow-xl backdrop-blur ${
                  geo.fx(active) > 0.55 ? "-translate-x-[calc(100%+10px)]" : "translate-x-[10px]"
                }`}
                style={{ left: pc(geo.fx(active)) }}
              >
                <div className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">{dayLabel(dates[active])}</div>
                {series.map((s) => (
                  <div key={s.id} className="mt-1 flex items-center justify-between gap-3 text-2xs">
                    <span className="inline-flex min-w-0 items-center gap-1.5 text-ink-secondary">
                      <span className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: s.color }} aria-hidden="true" />
                      <span className="truncate">{s.name}</span>
                    </span>
                    <span className="shrink-0 font-semibold tabular-nums text-ink">
                      {s.values[active] === null || s.values[active] === undefined ? "—" : tip(s.values[active] as number)}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
        <div className="relative mt-1.5 h-4">
          {xIdx.map((i, k) => (
            <span
              key={`${i}-${k}`}
              className={`absolute whitespace-nowrap text-[0.625rem] tabular-nums text-ink-muted ${k === 0 ? "" : k === xIdx.length - 1 ? "-translate-x-full" : "-translate-x-1/2"}`}
              style={{ left: pc(geo.fx(i)) }}
            >
              {shortDate(dates[i], withYear)}
            </span>
          ))}
        </div>
      </div>
      <table className="sr-only">
        <caption>{label}</caption>
        <thead>
          <tr>
            <th>Date</th>
            {series.map((s) => (
              <th key={s.id}>{s.name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dates.slice(-31).map((d, k) => {
            const i = n - Math.min(31, n) + k;
            return (
              <tr key={d}>
                <td>{dayLabel(d)}</td>
                {series.map((s) => (
                  <td key={s.id}>{s.values[i] === null || s.values[i] === undefined ? "—" : tip(s.values[i] as number)}</td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </figure>
  );
}

// ── diverging cells ─────────────────────────────────────────────────────────

const GAIN = ["bg-profit/15", "bg-profit/30", "bg-profit/50", "bg-profit/75"] as const;
const LOSS = ["bg-loss/15", "bg-loss/30", "bg-loss/50", "bg-loss/75"] as const;
const POS_CORR = ["bg-brand/15", "bg-brand/30", "bg-brand/50", "bg-brand/75"] as const;
const NEG_CORR = ["bg-put/15", "bg-put/30", "bg-put/50", "bg-put/75"] as const;

function cellClass(bucket: number | null, pos: readonly string[], neg: readonly string[]): string {
  if (bucket === null) return "border border-dashed border-hairline";
  if (bucket === 0) return "bg-surface-raised";
  return bucket > 0 ? pos[bucket - 1] : neg[-bucket - 1];
}

/** Monthly returns, a year a row: green for gains, red for losses, deeper for larger. */
export function MonthlyHeatmap({ monthly }: { monthly: MonthlyPoint[] }) {
  const { years, scale } = useMemo(() => heatGrid(monthly), [monthly]);
  const [focus, setFocus] = useState<string | null>(null);
  if (!years.length) return <p className="py-6 text-center text-xs text-ink-muted">No monthly returns yet.</p>;
  const readout = (() => {
    if (!focus) return null;
    const [y, m] = focus.split("-");
    const row = years.find((r) => r.year === y);
    if (!row) return null;
    if (m === "Y") return `${y} · ${signedPercent(row.total, 2)}`;
    return `${MONTHS[Number(m)]} ${y} · ${signedPercent(row.months[Number(m)], 2)}`;
  })();
  return (
    <div className="min-w-0">
      <div className="mb-2 flex h-5 items-center justify-between gap-3 text-2xs">
        <span className="tabular-nums text-ink">{readout ?? <span className="text-ink-muted">Hover or tap a month</span>}</span>
        <span className="inline-flex items-center gap-1 text-ink-muted" aria-hidden="true">
          <span className="h-2.5 w-2.5 rounded-sm bg-loss/75" />
          <span className="h-2.5 w-2.5 rounded-sm bg-loss/30" />
          <span className="h-2.5 w-2.5 rounded-sm bg-surface-raised" />
          <span className="h-2.5 w-2.5 rounded-sm bg-profit/30" />
          <span className="h-2.5 w-2.5 rounded-sm bg-profit/75" />
        </span>
      </div>
      {/* A group of labelled buttons, not role="grid" (a grid needs rows and gridcells: F-6). On a
          phone each year takes two lines of six months, so every month is a target of at least
          24 px (WCAG 2.5.8, F-7): July starts the second line, the year's label spans both. */}
      <div className="grid grid-cols-[2.25rem_repeat(6,minmax(0,1fr))_minmax(0,1.6fr)] gap-1 sm:grid-cols-[2.25rem_repeat(12,minmax(0,1fr))_minmax(0,1.6fr)]" role="group" aria-label="Monthly returns">
        <span className="max-sm:row-span-2" />
        {MONTHS.map((m, i) => (
          <span key={m} className={`truncate text-center text-[0.5625rem] uppercase tracking-wide text-ink-muted sm:text-[0.625rem] ${i === 6 ? "max-sm:col-start-2" : ""}`}>
            <span className="sm:hidden">{m[0]}</span>
            <span className="max-sm:hidden">{m}</span>
          </span>
        ))}
        <span className="text-center text-[0.5625rem] uppercase tracking-wide text-ink-muted sm:text-[0.625rem]">Year</span>
        {years.map((row) => (
          <Row key={row.year} row={row} scale={scale} setFocus={setFocus} />
        ))}
      </div>
    </div>
  );
}

function Row({ row, scale, setFocus }: { row: { year: string; months: (number | null)[]; total: number | null }; scale: number; setFocus: (k: string | null) => void }) {
  return (
    <>
      <span className="self-center text-[0.625rem] tabular-nums text-ink-muted max-sm:row-span-2">{row.year}</span>
      {row.months.map((v, i) => (
        <button
          key={i}
          type="button"
          // The name starts with what the cell shows (one decimal) and then gives two (WCAG 2.5.3).
          aria-label={`${MONTHS[i]} ${row.year}: ${v === null ? "no return" : `${signedPercent(v, 1)}, exactly ${signedPercent(v, 2)}`}`}
          onPointerEnter={() => setFocus(`${row.year}-${i}`)}
          onFocus={() => setFocus(`${row.year}-${i}`)}
          onClick={() => setFocus(`${row.year}-${i}`)}
          onPointerLeave={() => setFocus(null)}
          className={`flex h-7 min-w-0 items-center justify-center rounded-[4px] text-[0.5625rem] tabular-nums text-ink transition-transform hover:scale-105 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand sm:h-8 ${i === 6 ? "max-sm:col-start-2" : ""} ${cellClass(heatBucket(v, scale), GAIN, LOSS)}`}
        >
          <span className="max-lg:hidden">{v === null ? "" : signedPercent(v, 1)}</span>
        </button>
      ))}
      <button
        type="button"
        aria-label={`${row.year}: ${row.total === null ? "no return" : `${signedPercent(row.total, 1)}, exactly ${signedPercent(row.total, 2)}`}`}
        onPointerEnter={() => setFocus(`${row.year}-Y`)}
        onFocus={() => setFocus(`${row.year}-Y`)}
        onClick={() => setFocus(`${row.year}-Y`)}
        onPointerLeave={() => setFocus(null)}
        className={`flex h-7 min-w-0 items-center justify-center rounded-[4px] text-[0.5625rem] font-semibold tabular-nums text-ink ring-1 ring-inset ring-brand/30 sm:h-8 sm:text-[0.625rem] ${cellClass(heatBucket(row.total, scale * 3), GAIN, LOSS)}`}
      >
        {signedPercent(row.total, 1)}
      </button>
    </>
  );
}

/** Pairwise correlation of daily returns: gold for moving together, blue for opposite. */
export function CorrelationMatrix({ corr }: { corr: Correlation }) {
  const [focus, setFocus] = useState<[number, number] | null>(null);
  const k = corr.ids.length;
  if (k < 2) return <p className="py-6 text-center text-xs text-ink-muted">Correlation needs at least two algorithms with history.</p>;
  const short = (s: string) => (s.length > 14 ? `${s.slice(0, 13)}…` : s);
  return (
    <div className="min-w-0">
      <div className="mb-2 flex min-h-5 flex-wrap items-center justify-between gap-2 text-2xs">
        <span className="min-w-0 truncate tabular-nums text-ink">
          {focus ? (
            `${corr.names[focus[0]]} × ${corr.names[focus[1]]} · ρ ${corr.matrix[focus[0]]?.[focus[1]]?.toFixed(2) ?? "—"}`
          ) : (
            <span className="text-ink-muted">ρ of daily returns · hover a cell</span>
          )}
        </span>
        <span className="inline-flex items-center gap-1 text-ink-muted">
          −1
          <span className="h-2.5 w-2.5 rounded-sm bg-put/75" aria-hidden="true" />
          <span className="h-2.5 w-2.5 rounded-sm bg-surface-raised" aria-hidden="true" />
          <span className="h-2.5 w-2.5 rounded-sm bg-brand/75" aria-hidden="true" />
          +1
        </span>
      </div>
      <div className="grid gap-1" style={{ gridTemplateColumns: `minmax(0,6rem) repeat(${k}, minmax(0,1fr))` }} role="group" aria-label="Correlation matrix">
        <span />
        {corr.names.map((nm, j) => (
          <span key={j} className="truncate text-center text-[0.625rem] text-ink-muted" title={nm}>
            {k > 4 ? `#${j + 1}` : short(nm)}
          </span>
        ))}
        {corr.matrix.map((row, i) => (
          <Corr key={i} i={i} name={corr.names[i]} row={row} k={k} setFocus={setFocus} />
        ))}
      </div>
      {k > 4 && (
        <ol className="mt-2 flex flex-wrap gap-x-3 gap-y-0.5 text-[0.625rem] text-ink-muted">
          {corr.names.map((nm, j) => (
            <li key={j}>
              #{j + 1} {nm}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function Corr({ i, name, row, k, setFocus }: { i: number; name: string; row: (number | null)[]; k: number; setFocus: (f: [number, number] | null) => void }) {
  return (
    <>
      <span className="self-center truncate text-[0.625rem] text-ink-muted" title={name}>
        {k > 4 ? `#${i + 1} ${name}` : name}
      </span>
      {Array.from({ length: k }, (_, j) => {
        const v = row[j] ?? null;
        return (
          <button
            key={j}
            type="button"
            aria-label={`${name} with column ${j + 1}: ${v === null ? "no data" : v.toFixed(2)}`}
            onPointerEnter={() => setFocus([i, j])}
            onFocus={() => setFocus([i, j])}
            onClick={() => setFocus([i, j])}
            onPointerLeave={() => setFocus(null)}
            className={`flex aspect-[1.6] min-w-0 items-center justify-center rounded-[4px] text-[0.625rem] tabular-nums text-ink transition-transform hover:scale-105 ${
              i === j ? "bg-surface-raised text-ink-muted" : cellClass(corrBucket(v), POS_CORR, NEG_CORR)
            }`}
          >
            {v === null ? "—" : v.toFixed(2)}
          </button>
        );
      })}
    </>
  );
}

/** Each algorithm's share of the P&L, from a centre line: gains right, losses left. */
export function AttributionBars({ rows }: { rows: Attribution[] }) {
  const max = Math.max(...rows.map((r) => Math.abs(r.pnl ?? 0)), 0);
  if (!rows.length || max === 0) return <p className="py-6 text-center text-xs text-ink-muted">No P&amp;L to attribute in this period.</p>;
  return (
    <ul className="space-y-2.5">
      {rows.map((r, i) => {
        const v = r.pnl ?? 0;
        const w = (Math.abs(v) / max) * 50;
        return (
          <li key={r.id || i} className="grid grid-cols-[minmax(0,7rem)_minmax(0,1fr)] items-center gap-3 sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)_minmax(0,7rem)]">
            <span className="truncate text-xs text-ink" title={r.name}>
              {r.name}
            </span>
            <span className="relative h-3.5 rounded-sm bg-surface-raised/60">
              <span className="absolute inset-y-[-3px] left-1/2 w-px bg-ink/25" aria-hidden="true" />
              <span
                className={`mc-grow absolute inset-y-0 rounded-[3px] ${v >= 0 ? "bg-profit/80" : "bg-loss/80"}`}
                style={{ left: v >= 0 ? "50%" : `${50 - w}%`, width: `${w}%`, ["--i" as string]: i, transformOrigin: v >= 0 ? "left" : "right" }}
              />
            </span>
            <span className={`col-span-2 text-right text-2xs tabular-nums sm:col-span-1 ${v >= 0 ? "text-profit" : "text-loss"}`}>
              {money(v)}
              {r.share !== null && <span className="ml-1 text-ink-muted">{share(r.share)}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

// ── meters ──────────────────────────────────────────────────────────────────

/** Committed as the whole bar: contributed, called-but-outstanding (hatched), uncalled. */
export function CapitalMeter({
  committed,
  called,
  contributed,
  uncalled,
  format,
}: {
  committed: number | null;
  called: number | null;
  contributed: number | null;
  uncalled: number | null;
  format: (v: number | null) => string;
}) {
  const seg = meterSegments(committed, called, contributed);
  const parts = [
    { key: "contributed", w: seg.contributed, cls: "bg-brand", label: "Contributed", value: contributed },
    { key: "outstanding", w: seg.outstanding, cls: "mc-hatch bg-brand/10", label: "Called, not received", value: called !== null && contributed !== null ? Math.max(0, called - contributed) : null },
    { key: "uncalled", w: seg.uncalled, cls: "bg-surface-raised", label: "Uncalled", value: uncalled },
  ];
  return (
    <div className="min-w-0">
      <div className="mc-sweep flex h-3 w-full gap-0.5 overflow-hidden rounded-full bg-surface-raised/40" role="img" aria-label={`Committed ${format(committed)}: contributed ${format(contributed)}, called ${format(called)}, uncalled ${format(uncalled)}`}>
        {parts.map((p, i) =>
          p.w > 0 ? <span key={p.key} className={`mc-grow h-full first:rounded-l-full last:rounded-r-full ${p.cls}`} style={{ width: `${p.w * 100}%`, ["--i" as string]: i }} /> : null,
        )}
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5">
        <div className="min-w-0">
          <dt className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">Committed</dt>
          <dd className="min-w-0 text-sm font-semibold tabular-nums text-ink"><FitMoney value={committed} /></dd>
        </div>
        <div className="min-w-0">
          <dt className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">Called</dt>
          <dd className="min-w-0 text-sm font-semibold tabular-nums text-ink"><FitMoney value={called} /></dd>
        </div>
        {parts
          .filter((p) => p.key !== "outstanding")
          .map((p) => (
            <div key={p.key} className="min-w-0">
              <dt className="flex min-w-0 items-center gap-1.5 truncate text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">
                <span className={`h-2 w-2 shrink-0 rounded-sm ${p.cls}`} aria-hidden="true" />
                {p.label}
              </dt>
              <dd className="min-w-0 text-sm font-semibold tabular-nums text-ink"><FitMoney value={p.value} /></dd>
            </div>
          ))}
      </dl>
      {seg.outstanding > 0 && (
        <p className="mt-2 flex items-center gap-1.5 text-2xs text-ink-muted">
          <span className="mc-hatch h-2 w-3 rounded-sm" aria-hidden="true" />
          Called, not yet received: <span className="tabular-nums text-ink">{format(parts[1].value)}</span>
        </p>
      )}
      {seg.overpaid > 0 && <p className="mt-1 text-2xs text-warning">Contributions exceed what was called.</p>}
    </div>
  );
}

/** A fee line: collected (solid) and accrued, not yet collected (hatched). */
export function FeeBar({ label, accrued, collected, format }: { label: string; accrued: number | null; collected: number | null; format: (v: number | null) => string }) {
  const a = Math.max(0, accrued ?? 0);
  const c = Math.max(0, collected ?? 0);
  const total = a + c;
  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-xs text-ink">{label}</span>
        <span className="text-2xs tabular-nums text-ink-muted">{total > 0 ? `${share(c / total, 0)} collected` : "—"}</span>
      </div>
      <div className="mt-1.5 flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-surface-raised">
        {total > 0 && (
          <>
            {c > 0 && <span className="mc-grow h-full rounded-l-full bg-brand" style={{ width: `${(c / total) * 100}%` }} />}
            {a > 0 && <span className="mc-grow mc-hatch h-full rounded-r-full" style={{ width: `${(a / total) * 100}%`, ["--i" as string]: 1 }} />}
          </>
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap justify-between gap-x-3 text-2xs tabular-nums">
        <span className="text-ink-secondary">
          Collected <span className="text-ink">{format(collected)}</span>
        </span>
        <span className="text-ink-secondary">
          Accrued <span className="text-ink">{format(accrued)}</span>
        </span>
      </div>
    </div>
  );
}

/** A ring that fills to `ratio` (the onboarding checklist). */
export function Ring({ ratio, children, label }: { ratio: number; children?: ReactNode; label: string }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, ratio));
  return (
    <div className="relative h-16 w-16 shrink-0" role="img" aria-label={label}>
      <svg viewBox="0 0 64 64" className="h-full w-full -rotate-90" aria-hidden="true">
        <circle cx="32" cy="32" r={r} fill="none" stroke="var(--gridline)" strokeWidth="5" />
        <circle
          cx="32"
          cy="32"
          r={r}
          fill="none"
          stroke="var(--brand)"
          strokeWidth="5"
          strokeLinecap="round"
          strokeDasharray={`${c * v} ${c}`}
          style={{ transition: "stroke-dasharray 900ms cubic-bezier(0.16,1,0.3,1)" }}
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-xs font-semibold tabular-nums text-ink">{children}</div>
    </div>
  );
}
