"use client";

import { useEffect, useMemo, useState } from "react";

import { PageHead } from "@/components/management/Frame";
import { CompareView, ScopeView } from "@/components/management/analytics";
import { SERIES } from "@/components/management/charts";
import { BooksMissing, ErrorLine, Loading, Panel, Segmented } from "@/components/management/kit";
import { fetchAlgos } from "@/lib/algos";
import { fundPaths, readFunds } from "@/lib/fund";
import { rangeStart, readAnalytics } from "@/lib/fundMath";
import { istToday } from "@/lib/istDay";
import { useFundData } from "@/lib/management";
import type { Algo } from "@/lib/types";

type Mode = "firm" | "fund" | "algo" | "compare";
type Range = "3M" | "6M" | "YTD" | "1Y" | "ALL";

const readAny = (raw: unknown) => readAnalytics(raw);

export default function AnalyticsPage() {
  const [mode, setMode] = useState<Mode>("firm");
  const [range, setRange] = useState<Range>("1Y");
  const [basis, setBasis] = useState<"gross" | "net">("gross");
  const [rfText, setRfText] = useState("0");
  const [fundId, setFundId] = useState("");
  const [algoId, setAlgoId] = useState("");
  // Fixed colour slots: an algorithm keeps its colour while others are added or removed.
  const [compare, setCompare] = useState<(string | null)[]>([]);
  const [algos, setAlgos] = useState<Algo[] | null>(null);
  const funds = useFundData(fundPaths.funds, readFunds);

  useEffect(() => {
    void fetchAlgos()
      .then((l) => setAlgos(l.algos))
      .catch(() => setAlgos([]));
  }, []);
  useEffect(() => {
    if (!fundId && funds.data?.length) setFundId(funds.data[0].id);
  }, [funds.data, fundId]);
  useEffect(() => {
    if (!algos?.length) return;
    if (!algoId) setAlgoId(algos[0].id);
    if (!compare.length) setCompare(algos.slice(0, Math.min(3, algos.length)).map((a) => a.id));
  }, [algos, algoId, compare.length]);

  const from = rangeStart(range, istToday());
  const scope = mode === "fund" ? (fundId ? `fund:${fundId}` : null) : mode === "algo" ? (algoId ? `algo:${algoId}` : null) : "firm";
  // The risk-free rate for Sharpe and Sortino, typed as a percentage, sent as a fraction.
  const rf = Math.min(1, Math.max(0, Number(rfText) / 100 || 0));
  const netOk = mode === "firm" || mode === "fund";
  const path = useMemo(
    () => (scope ? fundPaths.analytics(scope, from, undefined, { rf, basis: netOk ? basis : "gross" }) : null),
    [scope, from, rf, basis, netOk],
  );
  const single = useFundData(path, readAny);
  const names = useMemo(() => Object.fromEntries((algos ?? []).map((a) => [a.id, a.display_name || a.name])), [algos]);
  const title =
    mode === "fund" ? (funds.data?.find((f) => f.id === fundId)?.name ?? "Fund") : mode === "algo" ? (names[algoId] ?? algoId) : "The firm";

  const toggle = (id: string) =>
    setCompare((cur) => {
      if (cur.includes(id)) return cur.map((x) => (x === id ? null : x));
      const free = cur.indexOf(null);
      if (free >= 0) return cur.map((x, i) => (i === free ? id : x));
      return cur.length >= SERIES.length ? cur : [...cur, id];
    });
  const picks = compare.flatMap((id, slot) => (id ? [{ id, color: SERIES[slot] }] : []));

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead kicker="Performance" title="Analytics" sub="Risk and return from the books' daily NAV: real recorded closes only." />

      <Panel index={1} bodyClass="space-y-3 p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented
            label="Scope"
            value={mode}
            onChange={setMode}
            options={[
              { value: "firm", label: "Firm" },
              { value: "fund", label: "Fund" },
              { value: "algo", label: "Algorithm" },
              { value: "compare", label: "Compare" },
            ]}
          />
          <Segmented label="Range" size="xs" value={range} onChange={setRange} options={(["3M", "6M", "YTD", "1Y", "ALL"] as Range[]).map((r) => ({ value: r, label: r === "ALL" ? "All" : r }))} />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {netOk && (
            <Segmented
              label="Return basis"
              size="xs"
              value={basis}
              onChange={setBasis}
              options={[
                { value: "gross", label: "Gross (NAV)" },
                { value: "net", label: "Net of fees" },
              ]}
            />
          )}
          <label className="inline-flex items-center gap-2 text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">
            Risk-free
            <input
              type="number"
              inputMode="decimal"
              min="0"
              max="20"
              step="0.25"
              value={rfText}
              onChange={(e) => setRfText(e.target.value)}
              className="w-16 rounded-md border border-hairline bg-surface-raised px-2 py-1 text-xs tabular-nums text-ink outline-none focus:border-brand"
            />
            % a year
          </label>
        </div>
        {mode === "fund" && (
          <ChipPicker
            items={(funds.data ?? []).map((f) => ({ id: f.id, label: f.name }))}
            selected={[fundId]}
            onPick={setFundId}
            empty={funds.missing ? "No fund books on this server." : "No funds yet."}
          />
        )}
        {mode === "algo" && <ChipPicker items={(algos ?? []).map((a) => ({ id: a.id, label: names[a.id] }))} selected={[algoId]} onPick={setAlgoId} empty="No algorithms." />}
        {mode === "compare" && (
          <>
            <ChipPicker items={(algos ?? []).map((a) => ({ id: a.id, label: names[a.id] }))} selected={compare} onPick={toggle} colored empty="No algorithms." />
            <p className="text-[0.625rem] text-ink-muted">Up to {SERIES.length} at once; each keeps its colour while others come and go.</p>
          </>
        )}
      </Panel>

      {single.missing || (mode === "fund" && funds.missing) ? (
        <BooksMissing />
      ) : mode === "compare" ? (
        <CompareView picks={picks} names={names} from={from} rf={rf} firm={single.data} />
      ) : !single.data ? (
        single.error ? (
          <ErrorLine>{single.error}</ErrorLine>
        ) : (
          <Panel>
            <Loading rows={6} />
          </Panel>
        )
      ) : (
        <ScopeView key={path ?? ""} a={single.data} title={title} names={names} />
      )}
    </div>
  );
}

function ChipPicker({
  items,
  selected,
  onPick,
  colored = false,
  empty,
}: {
  items: { id: string; label: string }[];
  selected: (string | null)[];
  onPick: (id: string) => void;
  colored?: boolean;
  empty: string;
}) {
  if (!items.length) return <p className="text-2xs text-ink-muted">{empty}</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((it) => {
        const at = selected.indexOf(it.id);
        const on = at >= 0;
        return (
          <button
            key={it.id}
            type="button"
            aria-pressed={on}
            onClick={() => onPick(it.id)}
            className={`inline-flex min-h-[34px] max-w-full items-center gap-2 rounded-full border px-3 text-2xs font-medium transition-colors ${
              on ? "border-brand/50 bg-brand-dim text-ink" : "border-hairline text-ink-muted hover:border-brand/40 hover:text-ink"
            }`}
          >
            {colored && <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: on ? SERIES[at] : "var(--gridline)" }} aria-hidden="true" />}
            <span className="truncate">{it.label}</span>
          </button>
        );
      })}
    </div>
  );
}
