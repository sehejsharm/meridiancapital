"use client";

import { useMemo, useRef, useState } from "react";

import { CHART_PERIODS, type ChartPeriod, type NavPoint, compound, growthIndex, maxDrawdown, slicePeriod } from "@/lib/investor/data";
import { type MoneyUnit, dateLabel, inr, inrShort, signedPct, toneClass } from "@/lib/investor/format";

const W = 1000;
const H = 320;
const PAD_T = 18;
const PAD_B = 10;

type Mode = "value" | "growth";

/**
 * The partner's account over time: value in rupees (contributions and
 * withdrawals marked) or the growth of ₹100, which takes the flows out and shows
 * performance alone. SVG drawn here: the line draws itself in, the area fades in
 * beneath, a crosshair follows the pointer or finger.
 */
export function ValueChart({ points, unit }: { points: NavPoint[]; unit: MoneyUnit }) {
  const [period, setPeriod] = useState<ChartPeriod>("ALL");
  const [mode, setMode] = useState<Mode>("value");
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement | null>(null);

  const sliced = useMemo(() => slicePeriod(points, period), [points, period]);
  const hasValues = sliced.some((p) => p.value !== null);
  const effectiveMode: Mode = hasValues ? mode : "growth";
  const series = useMemo(() => {
    if (effectiveMode === "growth") return growthIndex(sliced).map((g) => ({ date: g.date, y: g.index }));
    return sliced.filter((p) => p.value !== null).map((p) => ({ date: p.date, y: p.value as number }));
  }, [sliced, effectiveMode]);
  const flows = useMemo(() => new Map(sliced.filter((p) => p.flow !== 0).map((p) => [p.date, p.flow])), [sliced]);

  const geo = useMemo(() => {
    if (series.length < 2) return null;
    const ys = series.map((s) => s.y);
    let lo = Math.min(...ys);
    let hi = Math.max(...ys);
    const pad = (hi - lo || Math.abs(hi) || 1) * 0.12;
    lo -= pad;
    hi += pad;
    const x = (i: number) => (i / (series.length - 1)) * W;
    const y = (v: number) => PAD_T + (1 - (v - lo) / (hi - lo)) * (H - PAD_T - PAD_B);
    // A gently smoothed line (monotone-ish cubic through the points).
    let d = `M${x(0).toFixed(2)},${y(series[0].y).toFixed(2)}`;
    for (let i = 1; i < series.length; i += 1) {
      const x0 = x(i - 1);
      const x1 = x(i);
      const cx = (x0 + x1) / 2;
      d += ` C${cx.toFixed(2)},${y(series[i - 1].y).toFixed(2)} ${cx.toFixed(2)},${y(series[i].y).toFixed(2)} ${x1.toFixed(2)},${y(series[i].y).toFixed(2)}`;
    }
    const area = `${d} L${W},${H} L0,${H} Z`;
    const ticks = [0, 1, 2, 3].map((k) => lo + ((hi - lo) * (k + 0.5)) / 4);
    return { x, y, d, area, ticks, lo, hi };
  }, [series]);

  const periodReturn = compound(sliced, sliced[0]?.date ?? null);
  const drawdown = maxDrawdown(sliced);
  const up = (series[series.length - 1]?.y ?? 0) >= (series[0]?.y ?? 0);
  const fmtY = (v: number) => (effectiveMode === "growth" ? v.toFixed(1) : inrShort(v));

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = box.current;
    if (!el || series.length < 2) return;
    const r = el.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    setHover(Math.round(f * (series.length - 1)));
  };

  const h = hover !== null && geo ? series[hover] : null;
  const last = series[series.length - 1];

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="radiogroup" aria-label="Chart period" className="flex flex-wrap gap-1">
          {CHART_PERIODS.map((p) => (
            <button
              key={p}
              type="button"
              role="radio"
              aria-checked={period === p}
              onClick={() => setPeriod(p)}
              className={`min-h-[32px] rounded-full px-3 text-2xs font-semibold tracking-[0.12em] transition-colors ${period === p ? "bg-brand-dim text-brand shadow-[inset_0_0_0_1px_rgba(212,175,55,0.4)]" : "text-ink-muted hover:text-ink"}`}
            >
              {p === "ALL" ? "Since inception" : p}
            </button>
          ))}
        </div>
        {hasValues && (
          <div role="radiogroup" aria-label="Chart measure" className="flex rounded-full border border-hairline p-0.5">
            {(
              [
                ["value", "Value"],
                ["growth", "Growth of ₹100"],
              ] as [Mode, string][]
            ).map(([m, label]) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                onClick={() => setMode(m)}
                className={`min-h-[30px] rounded-full px-3 text-2xs font-semibold tracking-[0.1em] transition-colors ${mode === m ? "bg-surface-raised text-ink" : "text-ink-muted hover:text-ink"}`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Stat label={effectiveMode === "growth" ? "Index now" : "Value"} value={last ? (effectiveMode === "growth" ? last.y.toFixed(2) : inr(last.y, unit)) : "—"} />
        <Stat label="Return, period" value={signedPct(periodReturn === null ? null : periodReturn * 100)} tone={toneClass(periodReturn === null ? null : periodReturn * 100)} />
        <Stat label="Deepest fall" value={signedPct(drawdown)} tone={drawdown && drawdown < -0.005 ? "text-loss" : "text-ink-secondary"} />
        <Stat label="Days" value={String(Math.max(0, sliced.length - 1))} />
      </div>

      <div
        ref={box}
        className="relative mt-5 h-[220px] touch-pan-y select-none sm:h-[300px]"
        onPointerMove={onMove}
        onPointerDown={onMove}
        onPointerLeave={() => setHover(null)}
        role="img"
        aria-label={`Account ${effectiveMode === "growth" ? "growth of 100" : "value"} from ${dateLabel(series[0]?.date)} to ${dateLabel(last?.date)}`}
      >
        {!geo ? (
          <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-hairline text-xs text-ink-muted">
            The chart appears once there are two days of figures in this period.
          </div>
        ) : (
          <>
            <svg key={`${period}-${effectiveMode}-${series.length}`} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="inv-wipe absolute inset-0 h-full w-full">
              <defs>
                <linearGradient id="inv-area-fill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--brand)" stopOpacity="0.28" />
                  <stop offset="70%" stopColor="var(--brand)" stopOpacity="0.04" />
                  <stop offset="100%" stopColor="var(--brand)" stopOpacity="0" />
                </linearGradient>
                <linearGradient id="inv-line" x1="0" y1="0" x2="1" y2="0">
                  <stop offset="0%" stopColor="var(--brand)" stopOpacity="0.55" />
                  <stop offset="100%" stopColor="var(--brand-bright)" />
                </linearGradient>
              </defs>
              {geo.ticks.map((t) => (
                <line key={t} x1="0" x2={W} y1={geo.y(t)} y2={geo.y(t)} stroke="var(--gridline)" strokeWidth="1" strokeDasharray="2 6" vectorEffect="non-scaling-stroke" />
              ))}
              <path className="inv-area" d={geo.area} fill="url(#inv-area-fill)" />
              <path d={geo.d} fill="none" stroke="url(#inv-line)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
            </svg>
            {/* Contributions and withdrawals on the value line. */}
            {effectiveMode === "value" &&
              series.map((s, i) =>
                flows.has(s.date) ? (
                  <span
                    key={s.date}
                    className={`inv-area pointer-events-none absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[color:var(--plane)] ${(flows.get(s.date) ?? 0) > 0 ? "bg-brand" : "bg-put"}`}
                    style={{ left: `${(geo.x(i) / W) * 100}%`, top: `${(geo.y(s.y) / H) * 100}%` }}
                    title={`${(flows.get(s.date) ?? 0) > 0 ? "Contribution" : "Withdrawal"} ${dateLabel(s.date)}`}
                  />
                ) : null,
              )}
            {geo.ticks.map((t) => (
              <span key={`l${t}`} className="pointer-events-none absolute right-0 -translate-y-1/2 rounded bg-plane/70 px-1 text-[10px] text-ink-muted tnum" style={{ top: `${(geo.y(t) / H) * 100}%` }}>
                {fmtY(t)}
              </span>
            ))}
            {h && hover !== null && (
              <>
                <span className="pointer-events-none absolute inset-y-0 w-px bg-brand/40" style={{ left: `${(geo.x(hover) / W) * 100}%` }} />
                <span
                  className="pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-brand bg-[color:var(--plane)] shadow-[0_0_16px_rgba(212,175,55,0.7)]"
                  style={{ left: `${(geo.x(hover) / W) * 100}%`, top: `${(geo.y(h.y) / H) * 100}%` }}
                />
                <span
                  className={`pointer-events-none absolute top-0 z-10 rounded-lg border border-hairline bg-surface/95 px-3 py-2 shadow-xl backdrop-blur ${hover / (series.length - 1) > 0.6 ? "-translate-x-full -ml-3" : "ml-3"}`}
                  style={{ left: `${(geo.x(hover) / W) * 100}%` }}
                >
                  <span className="block text-[10px] uppercase tracking-[0.14em] text-ink-muted">{dateLabel(h.date)}</span>
                  <span className="mt-0.5 block whitespace-nowrap text-sm text-ink tnum">{effectiveMode === "growth" ? h.y.toFixed(2) : inr(h.y, unit)}</span>
                  {flows.has(h.date) && effectiveMode === "value" && (
                    <span className="mt-0.5 block whitespace-nowrap text-[10px] text-brand tnum">
                      {(flows.get(h.date) ?? 0) > 0 ? "Contribution " : "Withdrawal "}
                      {inr(Math.abs(flows.get(h.date) ?? 0), unit)}
                    </span>
                  )}
                </span>
              </>
            )}
          </>
        )}
      </div>
      {geo && (
        <div className="mt-2 flex justify-between text-[10px] uppercase tracking-[0.14em] text-ink-muted tnum">
          <span>{dateLabel(series[0].date)}</span>
          <span className={up ? "text-profit/80" : "text-loss/80"}>{up ? "▲" : "▼"}</span>
          <span>{dateLabel(last.date)}</span>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, tone = "text-ink" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0">
      <p className="text-[10px] uppercase tracking-[0.16em] text-ink-muted">{label}</p>
      <p className={`mt-1 truncate text-base font-light tnum sm:text-lg ${tone}`}>{value}</p>
    </div>
  );
}
