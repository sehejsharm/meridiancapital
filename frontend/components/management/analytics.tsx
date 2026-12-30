"use client";

import { useEffect, useMemo, useState } from "react";

import { AttributionBars, CorrelationMatrix, MonthlyHeatmap, SERIES, TimeChart } from "@/components/management/charts";
import { Blank, Loading, Panel } from "@/components/management/kit";
import { apiGet } from "@/lib/client-api";
import { money, pnlClass, signedMoney, signedPercent } from "@/lib/format";
import { fundPaths } from "@/lib/fund";
import {
  compactMoney,
  drawdownSeries,
  equityIndex,
  ratio,
  readAnalytics,
  rebase,
  rollingFromDaily,
  share,
  withFallbacks,
  type Analytics,
  type Correlation,
  type Metrics,
} from "@/lib/fundMath";
import { fundError } from "@/lib/management";

/** The figures, each with how it reads; return-like ones are masked while presenting. */
const METRICS: { key: keyof Metrics; label: string; show: (m: Metrics) => string; tone?: (m: Metrics) => string; sub?: (m: Metrics) => string }[] = [
  { key: "cagr", label: "CAGR", show: (m) => signedPercent(m.cagr, 2), tone: (m) => pnlClass(m.cagr), sub: (m) => (m.cagr === null ? "needs a year of history" : "annualised") },
  { key: "totalReturn", label: "Total return", show: (m) => signedPercent(m.totalReturn, 2), tone: (m) => pnlClass(m.totalReturn), sub: (m) => (m.days ? `${m.days} days` : "") },
  { key: "vol", label: "Volatility", show: (m) => share(m.vol, 1), sub: (m) => (m.days ? `annualised · ${m.days} days` : "annualised") },
  { key: "sharpe", label: "Sharpe", show: (m) => ratio(m.sharpe), sub: (m) => (m.sharpe === null ? "needs more trading days" : "") },
  { key: "sortino", label: "Sortino", show: (m) => ratio(m.sortino), sub: (m) => (m.sortino === null ? "needs a losing day" : "") },
  { key: "calmar", label: "Calmar", show: (m) => ratio(m.calmar), sub: (m) => (m.calmar === null ? (m.cagr === null ? "needs a year of history" : "needs a drawdown") : "") },
  { key: "maxDd", label: "Max drawdown", show: (m) => signedPercent(m.maxDd, 2), tone: (m) => (m.maxDd ? "text-loss" : "text-ink"), sub: (m) => (m.maxDdDays !== null ? `${m.maxDdDays} days underwater` : "") },
  { key: "winRate", label: "Win rate", show: (m) => share(m.winRate, 1), sub: () => "of trading days" },
  { key: "profitFactor", label: "Profit factor", show: (m) => ratio(m.profitFactor), sub: (m) => (m.profitFactor === null ? "needs a losing day" : "") },
  { key: "expectancy", label: "Expectancy", show: (m) => signedMoney(m.expectancy), tone: (m) => pnlClass(m.expectancy), sub: () => "per trading day" },
  { key: "bestDay", label: "Best day", show: (m) => signedPercent(m.bestDay, 2), tone: (m) => pnlClass(m.bestDay) },
  { key: "worstDay", label: "Worst day", show: (m) => signedPercent(m.worstDay, 2), tone: (m) => pnlClass(m.worstDay) },
];

export function MetricsGrid({ metrics }: { metrics: Metrics }) {
  return (
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-hairline bg-hairline sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
      {METRICS.map((d, i) => (
        <div key={d.key} className="mc-rise min-w-0 bg-surface px-3.5 py-3" style={{ ["--i" as string]: i }}>
          <div className="truncate text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">{d.label}</div>
          <div className={`mt-1 truncate text-lg font-semibold tabular-nums ${d.tone ? d.tone(metrics) : "text-ink"}`}>{d.show(metrics)}</div>
          <div className="h-4 truncate text-[0.625rem] text-ink-muted">{d.sub ? d.sub(metrics) : ""}</div>
        </div>
      ))}
    </div>
  );
}

/** One scope: firm, a fund or an algorithm. */
export function ScopeView({ a, title, names = {} }: { a: Analytics; title: string; names?: Record<string, string> }) {
  const corr = a.correlation ? { ...a.correlation, names: a.correlation.ids.map((id, i) => names[id] ?? a.correlation!.names[i] ?? id) } : null;
  const metrics = useMemo(() => withFallbacks(a.metrics, a.daily), [a]);
  const dates = a.daily.map((d) => d.date);
  const idx = useMemo(() => equityIndex(a.daily.map((d) => d.ret)), [a.daily]);
  const dd = useMemo(() => drawdownSeries(idx), [idx]);
  const haveValues = a.daily.length > 1 && a.daily.every((d) => d.value !== null);
  const rolling = a.rolling.length ? a.rolling : rollingFromDaily(a.daily, 30);
  const [curve, setCurve] = useState<"value" | "index">(haveValues ? "value" : "index");

  return (
    <div className="space-y-4 sm:space-y-5">
      {a.paper && (
        <p role="note" className="rounded-lg border border-dashed border-warning/50 bg-warning/5 px-4 py-2.5 text-xs text-ink-secondary">
          <strong className="font-semibold text-warning">On paper.</strong> {title} has only ever traded practice money. None of these figures is in the firm&apos;s or a fund&apos;s.
        </p>
      )}
      <MetricsGrid metrics={metrics} />
      <Panel
        title={a.paper ? "Paper balance" : "Equity"}
        kicker={curve === "value" ? `${title}: ${a.paper ? "paper balance" : "NAV"} by day` : `${title}: growth of 100, from net daily returns (flows excluded)`}
        index={2}
        action={
          haveValues ? (
            <span className="inline-flex gap-1 text-[0.625rem] uppercase tracking-[0.12em]">
              {(["value", "index"] as const).map((c) => (
                <button key={c} type="button" onClick={() => setCurve(c)} className={`rounded-md px-2 py-1 ${curve === c ? "nav-active" : "text-ink-muted hover:text-ink"}`}>
                  {c === "index" ? "Index" : a.paper ? "₹ on paper" : "₹ NAV"}
                </button>
              ))}
            </span>
          ) : null
        }
      >
        <TimeChart
          key={curve}
          dates={dates}
          series={[{ id: "eq", name: title, color: SERIES[0], values: curve === "value" ? a.daily.map((d) => d.value) : idx }]}
          mode="area"
          format={curve === "value" ? (v) => compactMoney(v) : (v) => v.toFixed(0)}
          tipFormat={curve === "value" ? (v) => money(v) : (v) => v.toFixed(2)}
          height={240}
          label={`${title} equity`}
        />
        <div className="mt-4 border-t border-hairline pt-3">
          <p className="mb-2 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">Underwater: distance below the last peak</p>
          <TimeChart
            dates={dates}
            series={[{ id: "dd", name: "Drawdown", color: "var(--loss)", values: dd }]}
            mode="underwater"
            format={(v) => `${(v * 100).toFixed(0)}%`}
            tipFormat={(v) => signedPercent(v, 2)}
            height={110}
            label={`${title} drawdown`}
          />
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Panel title="Monthly returns" kicker="Net of fees; the year compounded" index={3}>
          <MonthlyHeatmap monthly={a.monthly} />
        </Panel>
        <Panel title="Rolling 30 days" kicker="Trailing return and annualised volatility, each on its own scale" index={4}>
          <p className="mb-1 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">Return</p>
          <TimeChart
            dates={rolling.map((r) => r.date)}
            series={[{ id: "r", name: "30-day return", color: SERIES[0], values: rolling.map((r) => r.ret) }]}
            includeZero
            format={(v) => `${(v * 100).toFixed(0)}%`}
            tipFormat={(v) => signedPercent(v, 2)}
            height={110}
            label="Rolling 30-day return"
            empty="Needs 30 days of history."
          />
          <p className="mb-1 mt-3 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">Volatility</p>
          <TimeChart
            dates={rolling.map((r) => r.date)}
            series={[{ id: "v", name: "30-day volatility", color: SERIES[1], values: rolling.map((r) => r.vol) }]}
            format={(v) => `${(v * 100).toFixed(0)}%`}
            tipFormat={(v) => share(v, 1)}
            height={90}
            label="Rolling 30-day volatility"
            empty="Needs 30 days of history."
          />
        </Panel>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Panel title="Attribution" kicker="Each algorithm's share of the P&L in this period" index={5}>
          <AttributionBars rows={a.attribution.map((r) => ({ ...r, name: names[r.id] ?? r.name }))} />
        </Panel>
        <Panel title="Correlation" kicker="Between algorithms, on trading-day returns" index={6}>
          {corr ? <CorrelationMatrix corr={corr} /> : <Blank>The server sent no correlation for this scope.</Blank>}
        </Panel>
      </div>
    </div>
  );
}

function subMatrix(corr: Correlation | null, ids: string[], names: string[]): Correlation | null {
  if (!corr) return null;
  const at = ids.map((id) => corr.ids.indexOf(id));
  if (at.some((i) => i < 0)) return null;
  return { ids, names, matrix: at.map((i) => at.map((j) => corr.matrix[i]?.[j] ?? null)) };
}

/** Several algorithms on one axis (each rebased to 100), side by side. */
export function CompareView({ picks, names, from, rf, firm }: { picks: { id: string; color: string }[]; names: Record<string, string>; from?: string; rf?: number; firm: Analytics | null }) {
  const ids = picks.map((p) => p.id);
  const [data, setData] = useState<Record<string, Analytics> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = ids.join("|");

  useEffect(() => {
    let alive = true;
    setData(null);
    Promise.all(ids.map((id) => apiGet<unknown>(fundPaths.analytics(`algo:${id}`, from, undefined, { rf })).then((raw) => [id, readAnalytics(raw, `algo:${id}`)] as const)))
      .then((pairs) => {
        if (!alive) return;
        setData(Object.fromEntries(pairs));
        setError(null);
      })
      .catch((e) => alive && setError(fundError(e, "the analytics")));
    return () => {
      alive = false;
    };
    // `key` stands for the ids.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, from, rf]);

  // One on paper is never beside the others without saying so.
  const nameOf = (id: string) => `${names[id] ?? id}${data?.[id]?.paper ? " (paper)" : ""}`;
  const chart = useMemo(() => {
    if (!data) return null;
    const dates = [...new Set(ids.flatMap((id) => data[id]?.daily.map((d) => d.date) ?? []))].sort();
    const series = ids.map((id, i) => {
      const by = new Map((data[id]?.daily ?? []).map((d) => [d.date, d.ret]));
      // A day the algorithm has no return for is flat for it (it did not trade).
      const idx = rebase(equityIndex(dates.map((d) => by.get(d) ?? 0)));
      const first = dates.findIndex((d) => by.has(d));
      return { id, name: nameOf(id), color: picks[i].color, values: idx.map((v, k) => (first >= 0 && k >= first ? v : null)) };
    });
    return { dates, series };
    // `key` stands for the picks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, key, names]);

  if (ids.length < 2) return <Blank>Pick two to five algorithms to compare.</Blank>;
  if (error) return <Blank>{error}</Blank>;
  if (!data || !chart) {
    return (
      <Panel>
        <Loading rows={5} />
      </Panel>
    );
  }
  const corr = subMatrix(firm?.correlation ?? null, ids, ids.map(nameOf));
  const attribution = (firm?.attribution ?? []).filter((r) => ids.includes(r.id));

  return (
    <div className="space-y-4 sm:space-y-5">
      <Panel title="Growth of 100" kicker="Each algorithm's net daily returns compounded on one axis" index={1}>
        <TimeChart dates={chart.dates} series={chart.series} format={(v) => v.toFixed(0)} tipFormat={(v) => v.toFixed(2)} height={260} label="Compared growth of 100" />
      </Panel>
      <Panel title="Side by side" index={2} bodyClass="p-0">
        <table className="w-full table-fixed text-left text-xs">
          <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
            <tr className="border-b border-hairline">
              <th className="w-[30%] px-4 py-2.5 font-medium sm:px-5">Metric</th>
              {ids.map((id, i) => (
                <th key={id} className="break-words px-2 py-2.5 text-right align-top font-medium">
                  <span className="mr-1 inline-block h-1.5 w-1.5 rounded-full align-middle" style={{ background: picks[i].color }} aria-hidden="true" />
                  {names[id] ?? id}
                  {data[id].paper && <span className="block text-brand">on paper</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {METRICS.map((d) => (
              <tr key={d.key} className="border-b border-hairline/50 tabular-nums last:border-0">
                <td className="truncate px-4 py-2 text-ink-secondary sm:px-5">{d.label}</td>
                {ids.map((id) => {
                  const m = withFallbacks(data[id].metrics, data[id].daily);
                  return (
                    <td key={id} className={`truncate px-2 py-2 text-right ${d.tone ? d.tone(m) : "text-ink"}`}>
                      {d.show(m)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Panel title="Correlation" kicker="Between the selected algorithms" index={3}>
          {corr ? <CorrelationMatrix corr={corr} /> : <Blank>The firm analytics carry no correlation for these algorithms yet.</Blank>}
        </Panel>
        <Panel title="Attribution" kicker="Their share of the firm's P&L in this period" index={4}>
          <AttributionBars rows={attribution} />
        </Panel>
      </div>
    </div>
  );
}
