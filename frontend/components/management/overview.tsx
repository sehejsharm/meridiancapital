"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Sparkline } from "@/components/Sparkline";
import { FitMoney } from "@/components/FitMoney";
import { CapitalMeter, FeeBar, SERIES, TimeChart, type Series } from "@/components/management/charts";
import { Blank, Chip, Light, Loading, Panel, PnlPair, Readout, RollMoney, Segmented, type LightTone } from "@/components/management/kit";
import { pickAlgo } from "@/lib/algoSelection";
import { fetchAlgos } from "@/lib/algos";
import { apiGet } from "@/lib/client-api";
import { dayLabel, duration, money, pnlClass, signedMoney, signedPercent } from "@/lib/format";
import {
  PERIOD_KEYS,
  PERIOD_LABEL,
  alertCounts,
  alertKindLabel,
  feeTermsLabel,
  fundPaths,
  isReconciliationAlert,
  paperOnly,
  readNavRows,
  type AlgoSummary,
  type FundAlert,
  type FundSummary,
  type Overview,
} from "@/lib/fund";
import { alignSeries, compactMoney, drawdownSeries, equityIndex, meterSegments, rangeStart, readAnalytics, share, withFallbacks } from "@/lib/fundMath";
import { istToday } from "@/lib/istDay";
import { usePolled } from "@/lib/management";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { sensitive } from "@/lib/presentation";
import type { Algo, HealthDetail, SystemStatus, TickerPayload } from "@/lib/types";

// ── system strip ────────────────────────────────────────────────────────────

function Cell({ label, tone, live, value, sub, wide }: { label: string; tone: LightTone; live?: boolean; value: string; sub?: string; wide?: boolean }) {
  return (
    <div className={`min-w-0 bg-surface px-3 py-2.5 sm:px-4 ${wide ? "col-span-2 lg:col-span-1" : ""}`}>
      <div className="flex items-center gap-2 text-[0.625rem] uppercase tracking-[0.18em] text-ink-muted">
        <Light tone={tone} live={live} />
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1 truncate text-xs font-semibold text-ink">{value}</div>
      {sub && <div className="truncate text-[0.625rem] tabular-nums text-ink-muted">{sub}</div>}
    </div>
  );
}

const HEALTH_TONE: Record<string, LightTone> = { ok: "good", warning: "warning", critical: "critical", unknown: "muted" };

function ageOf(ts: string | null | undefined, serverTime: string | null | undefined): number | null {
  if (!ts || !serverTime) return null;
  const a = Date.parse(ts);
  const b = Date.parse(serverTime);
  return Number.isFinite(a) && Number.isFinite(b) ? Math.max(0, (b - a) / 1000) : null;
}

/** Server, engines, feed, reconciliation and the books: the desk's existing endpoints. */
export function SystemStrip({ overview, booksMissing }: { overview: Overview | null; booksMissing: boolean }) {
  const health = usePolled<HealthDetail>("/health/detail", 15_000);
  const status = usePolled<SystemStatus>("/status", 15_000);
  const ticker = usePolled<TickerPayload>("/ticker", 15_000);

  const h = health.data;
  const fleet = status.data?.fleet;
  const sched = status.data?.schedule;
  const t = ticker.data;
  const feedAge = ageOf(t?.ts, t?.server_time);
  const recon = overview ? overview.alerts.filter(isReconciliationAlert) : null;
  const stale = overview ? overview.alerts.some((a) => /stale/i.test(a.kind)) : false;

  return (
    <div className="mc-rise grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-hairline bg-hairline sm:grid-cols-3 lg:grid-cols-5">
      <Cell
        label="Server"
        tone={h ? HEALTH_TONE[h.state] ?? "muted" : health.error ? "critical" : "muted"}
        value={h ? (h.state === "ok" ? "Healthy" : h.state === "unknown" ? "Unknown" : h.state === "warning" ? "Degraded" : "Critical") : health.error ? "Unreachable" : "…"}
        sub={h ? `up ${duration(h.uptime_seconds)}${h.load_average ? ` · load ${h.load_average[0].toFixed(2)}` : ""}` : undefined}
      />
      <Cell
        label="Engines"
        tone={fleet ? (fleet.live_running > 0 ? "critical" : fleet.running > 0 ? "good" : "muted") : "muted"}
        live={Boolean(fleet && fleet.running > 0)}
        value={fleet ? `${fleet.running} of ${fleet.total} running` : status.error ? "No answer" : "…"}
        sub={fleet ? `${fleet.live_running} on real money · market ${sched?.in_session_window ? "open" : "closed"}` : undefined}
      />
      <Cell
        label="Feed"
        tone={t ? (t.live ? "good" : t.delayed ? "warning" : "muted") : ticker.error ? "critical" : "muted"}
        live={Boolean(t?.live)}
        value={t ? (t.live ? "Live" : t.delayed ? "Delayed (public)" : "Idle") : ticker.error ? "No answer" : "…"}
        sub={t ? `${t.label ?? "NIFTY"}${feedAge !== null ? ` · ${duration(feedAge)} old` : ""}` : undefined}
      />
      <Cell
        label="Reconciliation"
        tone={booksMissing ? "muted" : recon ? (recon.length ? "warning" : "good") : "muted"}
        value={booksMissing ? "Books not on server" : recon ? (recon.length ? `${recon.length} unexplained move${recon.length > 1 ? "s" : ""}` : "Books tie to Angel") : "…"}
        sub={recon && recon.length ? "book the flow or investigate" : recon ? "every balance move explained" : undefined}
      />
      <Cell
        wide
        label="Fund books"
        tone={booksMissing ? "warning" : overview ? (stale ? "warning" : "good") : "muted"}
        value={booksMissing ? "Update the VM" : overview ? (stale ? "NAV stale" : "NAV current") : "…"}
        sub={overview?.firm.asOf ? `as of ${dayLabel(overview.firm.asOf)}` : undefined}
        live={Boolean(overview && !stale)}
      />
    </div>
  );
}

// ── hero ────────────────────────────────────────────────────────────────────

export function Hero({ overview, navSpark }: { overview: Overview; navSpark: (number | null)[] }) {
  const f = overview.firm;
  const [basis, setBasis] = useState<"gross" | "net">("gross");
  const periods = basis === "net" && f.net ? f.net : f.periods;
  const proprietary = f.paperAlgos === null ? 0 : (f.proprietaryCapital ?? 0);
  return (
    <Panel index={1} bodyClass="p-0">
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div className="relative min-w-0 overflow-hidden p-5 sm:p-6">
          <div className="pointer-events-none absolute -left-16 -top-24 h-64 w-64 rounded-full bg-brand/10 blur-3xl" aria-hidden="true" />
          <div className="relative">
            <div className="flex items-center gap-2 text-[0.625rem] uppercase tracking-[0.24em] text-ink-muted">
              <Light tone="brand" live />
              Firm AUM · investor capital in funds
            </div>
            <div className="mt-2 min-w-0 text-[2rem] font-semibold leading-none tracking-tight tabular-nums text-ink sm:text-[2.6rem]">
              <RollMoney value={f.aum} fit />
            </div>
            {/* A server from before paper was told apart (paperAlgos null) puts paper money in this box: left out until
                it is updated. */}
            {((f.houseCapital ?? 0) > 0 || proprietary > 0) && (
              <dl className="mt-3 grid grid-cols-1 gap-2 text-2xs sm:grid-cols-2" data-testid="capital-split">
                {f.houseCapital !== null && f.houseCapital > 0 && (
                  <div className="min-w-0 rounded-md border border-hairline px-2.5 py-1.5">
                    <dt className="uppercase tracking-[0.14em] text-ink-muted">{f.aum !== null && Math.abs(f.aum - f.houseCapital) < 0.005 ? "All of it pays no fees" : "Of which pays no fees"}</dt>
                    <dd className="min-w-0 tabular-nums text-ink"><FitMoney value={f.houseCapital} /></dd>
                  </div>
                )}
                {proprietary > 0 && (
                  <div className="min-w-0 rounded-md border border-dashed border-hairline px-2.5 py-1.5">
                    <dt className="uppercase tracking-[0.14em] text-ink-muted">Our own money outside the funds · not AUM</dt>
                    <dd className="min-w-0 tabular-nums text-ink">
                      <FitMoney value={proprietary} />
                      <span className="block text-ink-muted">real money, {f.proprietaryAlgos ?? 0} algorithm{f.proprietaryAlgos === 1 ? "" : "s"} in no fund</span>
                    </dd>
                  </div>
                )}
              </dl>
            )}
            <div className="mt-2 text-2xs text-ink-muted">
              {overview.funds.length} fund{overview.funds.length === 1 ? "" : "s"} · {overview.algos.length} algorithm{overview.algos.length === 1 ? "" : "s"}
              {f.investorCount !== null && ` · ${f.investorCount} investor${f.investorCount === 1 ? "" : "s"}`}
              {f.paperAlgos !== null && f.paperAlgos > 0 && (
                <span className="mt-0.5 block">Real money only. {f.paperAlgos} algorithm{f.paperAlgos === 1 ? " runs" : "s run"} on paper and {f.paperAlgos === 1 ? "counts" : "count"} for nothing here.</span>
              )}
            </div>
            <div className="mt-4 h-10 text-brand">
              <Sparkline values={navSpark} height={40} label="Firm NAV, recent days" />
            </div>
            {f.net && (
              <div className="mt-4 flex items-center justify-between gap-3">
                <span className="text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">
                  {basis === "gross" ? "NAV, before fees" : "Investors, after all fees"}
                </span>
                <Segmented label="Return basis" size="xs" value={basis} onChange={setBasis} options={[{ value: "gross", label: "Gross" }, { value: "net", label: "Net" }]} />
              </div>
            )}
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
              {PERIOD_KEYS.map((k) => (
                <div key={k} className="min-w-0 border-l border-hairline pl-3">
                  <dt className="text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">{PERIOD_LABEL[k] === "Since inception" ? "ITD" : PERIOD_LABEL[k]}</dt>
                  <dd className={`mt-0.5 truncate text-sm font-semibold tabular-nums ${pnlClass(periods[k].pnl ?? periods[k].ret)}`}>
                    {signedPercent(periods[k].ret, 2)}
                  </dd>
                  <dd className={`min-w-0 text-2xs tabular-nums ${pnlClass(periods[k].pnl)}`}><FitMoney value={periods[k].pnl} signed /></dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
        <div className="min-w-0 border-t border-hairline p-5 sm:p-6 lg:border-l lg:border-t-0">
          <p className="text-gold text-2xs font-semibold uppercase tracking-[0.22em]">Capital</p>
          <p className="mt-1 text-2xs text-ink-muted">Committed, called, contributed and still uncalled, firm-wide.</p>
          <div className="mt-4">
            <CapitalMeter committed={f.committed} called={f.called} contributed={f.contributed} uncalled={f.uncalled} format={(v) => money(v)} />
          </div>
          {f.distributed !== null && (
            <p className="mt-3 text-2xs text-ink-muted">
              Returned to investors: <span className="tabular-nums text-ink">{money(f.distributed)}</span>
            </p>
          )}
        </div>
      </div>
    </Panel>
  );
}

export function FeesPanel({ overview, index }: { overview: Overview; index: number }) {
  const fe = overview.firm.fees;
  return (
    <Panel title="Fees" kicker="Management fee is taken daily; performance fee accrues until crystallized" index={index}>
      <div className="grid grid-cols-2 gap-4">
        <Readout label="Management, ITD" value={<FitMoney value={fe.mgmtCollected} />} size="sm" sub={fe.mgmtYtd !== null ? `YTD ${money(fe.mgmtYtd)}` : undefined} />
        <Readout label="Performance, crystallized" value={<FitMoney value={fe.perfCollected} />} size="sm" tone="text-brand" sub={fe.perfYtd !== null ? `YTD ${money(fe.perfYtd)}` : undefined} />
      </div>
      <div className="mt-5">
        <FeeBar label="Performance: crystallized vs accrued" accrued={fe.perfAccrued} collected={fe.perfCollected} format={(v) => money(v)} />
      </div>
      {(fe.managerBalance !== null || fe.paidOut !== null) && (
        <div className="mt-5 grid grid-cols-2 gap-4 border-t border-hairline pt-4">
          <Readout label="Manager balance" value={<FitMoney value={fe.managerBalance} />} size="sm" sub="held in the fund" />
          <Readout label="Paid out" value={<FitMoney value={fe.paidOut} />} size="sm" sub="fee payments" />
        </div>
      )}
    </Panel>
  );
}

// ── NAV curve ───────────────────────────────────────────────────────────────

type Range = "1M" | "3M" | "YTD" | "1Y" | "ALL";

/** NAV for the firm (the funds summed, each carried over holidays) or each fund on one axis. */
export function NavCurve({
  funds,
  index,
  onSpark,
  onFundSparks,
}: {
  funds: FundSummary[];
  index: number;
  onSpark?: (v: (number | null)[]) => void;
  onFundSparks?: (m: Record<string, (number | null)[]>) => void;
}) {
  const [view, setView] = useState<"firm" | "funds">("firm");
  const [range, setRange] = useState<Range>("3M");
  const [rows, setRows] = useState<{ date: string; value: number | null }[][] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ids = funds.map((f) => f.id).join("|");

  useEffect(() => {
    let alive = true;
    const from = rangeStart(range, istToday());
    setRows(null);
    Promise.all(funds.map((f) => apiGet<unknown>(fundPaths.nav(f.id, from)).then(readNavRows)))
      .then((all) => {
        if (!alive) return;
        setRows(all.map((r) => r.map((x) => ({ date: x.date, value: x.nav }))));
        setError(null);
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : "could not load NAV"));
    return () => {
      alive = false;
    };
    // `ids` stands for the funds list.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids, range]);

  const aligned = useMemo(() => (rows ? alignSeries(rows) : null), [rows]);
  useEffect(() => {
    if (!aligned) return;
    onSpark?.(aligned.total.slice(-30));
    onFundSparks?.(Object.fromEntries(funds.map((f, i) => [f.id, aligned.values[i]?.slice(-30) ?? []])));
    // `funds` is read for its ids, which `aligned` already follows.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aligned, onSpark, onFundSparks]);

  const series: Series[] = !aligned
    ? []
    : view === "firm" || funds.length < 2
      ? [{ id: "firm", name: "Firm NAV", color: SERIES[0], values: aligned.total }]
      : funds.slice(0, SERIES.length).map((f, i) => ({ id: f.id, name: f.name, color: SERIES[i], values: aligned.values[i] }));

  return (
    <Panel
      title="NAV"
      kicker={view === "firm" ? "The firm: every fund's daily close, summed" : "Each fund's daily close"}
      index={index}
      action={
        <>
          {funds.length > 1 && (
            <Segmented label="NAV view" size="xs" value={view} onChange={setView} options={[{ value: "firm", label: "Firm" }, { value: "funds", label: "Per fund" }]} />
          )}
          <Segmented
            label="Range"
            size="xs"
            value={range}
            onChange={setRange}
            options={(["1M", "3M", "YTD", "1Y", "ALL"] as Range[]).map((r) => ({ value: r, label: r === "ALL" ? "All" : r }))}
          />
        </>
      }
    >
      {error ? (
        <Blank>{error}</Blank>
      ) : !aligned ? (
        <Loading rows={4} />
      ) : (
        <TimeChart
          key={`${view}-${range}`}
          dates={aligned.dates}
          series={series}
          mode={series.length === 1 ? "area" : "line"}
          format={(v) => compactMoney(v)}
          tipFormat={(v) => money(v)}
          height={230}
          label="Net asset value by day"
          empty={funds.length ? "No NAV recorded in this range." : "No fund with real money in it yet."}
        />
      )}
      {funds.length > SERIES.length && view === "funds" && (
        <p className="mt-2 text-2xs text-ink-muted">Showing the first {SERIES.length} funds; the firm view includes all of them.</p>
      )}
    </Panel>
  );
}

// ── funds ───────────────────────────────────────────────────────────────────

export function FundCard({ fund, i, spark }: { fund: FundSummary; i: number; spark?: (number | null)[] }) {
  const seg = meterSegments(fund.committed, fund.called, fund.contributed);
  const paper = paperOnly(fund);
  return (
    <Link
      href={`/management/funds/${encodeURIComponent(fund.id)}`}
      className="door-card mc-rise group block min-w-0 rounded-xl border border-hairline bg-surface p-4 sm:p-5"
      style={{ ["--i" as string]: i + 3 }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-ink">{fund.name}</p>
          <p className="mt-0.5 text-2xs text-ink-muted">
            {feeTermsLabel(fund.terms)} · {fund.algoIds.length} algo{fund.algoIds.length === 1 ? "" : "s"}
            {fund.investorCount !== null && ` · ${fund.investorCount} investor${fund.investorCount === 1 ? "" : "s"}`}
          </p>
        </div>
        <Chip tone={paper ? "warning" : fund.status === "active" ? "good" : "neutral"}>{paper ? "on paper" : fund.status}</Chip>
      </div>
      {paper && <p className="mt-2 text-2xs text-ink-muted">Its algorithm{fund.algoIds.length === 1 ? " runs" : "s run"} on paper: there is no real money in this fund.</p>}
      <div className="mt-3 flex items-end justify-between gap-3">
        <div className="min-w-0 flex-1">
          <Readout label="NAV" value={<FitMoney value={fund.nav} />} size="md" />
        </div>
        <div className="shrink-0 text-right">
          <div className="text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">Today</div>
          <div className="whitespace-nowrap text-xs font-semibold"><PnlPair pnl={fund.periods.day.pnl} ret={null} /></div>
          {fund.periods.day.ret !== null && <div className="text-2xs font-semibold"><PnlPair pnl={null} ret={fund.periods.day.ret} /></div>}
        </div>
      </div>
      <div className="mt-3 h-8 text-brand">
        <Sparkline values={fund.spark.length ? fund.spark : (spark ?? [])} height={32} />
      </div>
      <div className="mt-3 flex h-1.5 gap-0.5 overflow-hidden rounded-full bg-surface-raised" aria-hidden="true">
        <span className="mc-grow h-full bg-brand" style={{ width: `${seg.contributed * 100}%` }} />
        <span className="mc-grow mc-hatch h-full" style={{ width: `${seg.outstanding * 100}%` }} />
      </div>
      <div className="mt-1.5 flex justify-between text-[0.625rem] tabular-nums text-ink-muted">
        <span>{share(seg.contributed + seg.overpaid, 0)} of commitment in</span>
        <span className={pnlClass(fund.periods.itd.ret)}>ITD {signedPercent(fund.periods.itd.ret, 1)}</span>
      </div>
    </Link>
  );
}

// ── algorithms ──────────────────────────────────────────────────────────────

type AlgoState = "live" | "paper" | "stopped";

function algoState(a: Algo | undefined, fleetRunning?: boolean, fleetMode?: string): AlgoState {
  const running = fleetRunning ?? a?.runtime.running ?? false;
  if (!running) return "stopped";
  return (fleetMode ?? a?.runtime.mode) === "live" ? "live" : "paper";
}

/** The registry and the fleet, polled: names, run state and mode for every algorithm. */
export function useAlgoFleet(): { algos: Algo[] | null; fleet: SystemStatus["fleet"] | null } {
  const [algos, setAlgos] = useState<Algo[] | null>(null);
  const status = usePolled<SystemStatus>("/status", 15_000);
  useEffect(() => {
    let alive = true;
    const stop = pollWhileVisible(() => {
      fetchAlgos()
        .then((l) => alive && setAlgos(l.algos))
        .catch(() => undefined);
    }, 30_000);
    return () => {
      alive = false;
      stop();
    };
  }, []);
  return { algos, fleet: status.data?.fleet ?? null };
}

interface AlgoRisk {
  drawdown: number | null;
  maxDrawdown: number | null;
  spark: (number | null)[];
}

/**
 * Each algorithm's drawdown and recent equity, from the books' analytics (its own equity, with
 * the cash booked to its account). Asked once per page view, not polled; a server without the
 * books leaves the tiles without them.
 */
function useAlgoRisk(ids: string[], enabled: boolean): Record<string, AlgoRisk> {
  const [risk, setRisk] = useState<Record<string, AlgoRisk>>({});
  const key = ids.join("|");
  useEffect(() => {
    if (!enabled || !ids.length) return;
    let alive = true;
    const from = rangeStart("1Y", istToday());
    for (const id of ids) {
      apiGet<unknown>(fundPaths.analytics(`algo:${id}`, from))
        .then((raw) => {
          if (!alive) return;
          const a = readAnalytics(raw);
          const dd = drawdownSeries(equityIndex(a.daily.map((d) => d.ret)));
          const m = withFallbacks(a.metrics, a.daily);
          setRisk((r) => ({ ...r, [id]: { drawdown: dd.length ? dd[dd.length - 1] : null, maxDrawdown: m.maxDd, spark: a.daily.slice(-30).map((d) => d.value) } }));
        })
        .catch(() => undefined);
    }
    return () => {
      alive = false;
    };
    // `key` stands for the ids.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);
  return risk;
}

export function AlgoTiles({ summaries, funds, index, books = true }: { summaries: AlgoSummary[]; funds: FundSummary[]; index: number; books?: boolean }) {
  const router = useRouter();
  const { algos, fleet } = useAlgoFleet();
  const ids = [...new Set([...(algos ?? []).map((a) => a.id), ...summaries.map((s) => s.algoId)])].filter(Boolean);
  const risk = useAlgoRisk(ids, books && algos !== null);
  const fundOf = (id: string, s?: AlgoSummary) => funds.find((f) => f.id === s?.fundId) ?? funds.find((f) => f.algoIds.includes(id));

  // Which money a tile's figures are: the books' word. Without it (an older server) only a run on paper right now is sure.
  const tiles = ids.map((id) => {
    const a = algos?.find((x) => x.id === id);
    const s = summaries.find((x) => x.algoId === id);
    const fa = fleet?.algos.find((x) => x.algo_id === id);
    const state = algoState(a, fa?.running, fa?.mode);
    return { id, a, s, state, paper: s?.paper ?? state === "paper" };
  });
  // One that has never run has no money of either kind.
  const idle = (t: (typeof tiles)[number]) => !t.paper && t.state === "stopped" && (t.s?.equity ?? null) === null;
  const groups = [
    { key: "real", label: "Real money", note: "", tiles: tiles.filter((t) => !t.paper && !idle(t)) },
    { key: "paper", label: "On paper", note: "Practice money, not real. It is in none of the figures above.", tiles: tiles.filter((t) => t.paper) },
    { key: "idle", label: "Not run yet", note: "", tiles: tiles.filter(idle) },
  ].filter((g) => g.tiles.length);

  return (
    <Panel
      title="Algorithms"
      kicker="Run state from the supervisor; the day's P&L and drawdown from the books"
      index={index}
      action={
        fleet ? (
          <span className="text-2xs tabular-nums text-ink-muted">
            {fleet.running}/{fleet.total} running · {fleet.live_running} on real money
          </span>
        ) : null
      }
    >
      {!algos && !summaries.length ? (
        <Loading rows={3} />
      ) : !ids.length ? (
        <Blank>No algorithms registered.</Blank>
      ) : (
        <div className="space-y-5">
          {groups.map((g) => (
            <section key={g.key} aria-label={g.label} data-money={g.key}>
              {(groups.length > 1 || g.key === "paper") && (
                <p className="mb-2 text-2xs text-ink-muted">
                  <span className={`mr-2 font-semibold uppercase tracking-[0.16em] ${g.key === "paper" ? "text-warning" : g.key === "real" ? "text-ink" : "text-ink-muted"}`}>{g.label}</span>
                  {g.note}
                </p>
              )}
              <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {g.tiles.map((t, i) => (
                  <AlgoTile
                    key={t.id}
                    {...t}
                    fund={fundOf(t.id, t.s)}
                    risk={risk[t.id]}
                    order={i + index}
                    onOpen={() => {
                      pickAlgo(t.id);
                      router.push("/desk");
                    }}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Panel>
  );
}

function AlgoTile({
  id,
  a,
  s,
  state,
  paper,
  fund,
  risk,
  order,
  onOpen,
}: {
  id: string;
  a?: Algo;
  s?: AlgoSummary;
  state: AlgoState;
  paper: boolean;
  fund?: FundSummary;
  risk?: AlgoRisk;
  order: number;
  onOpen: () => void;
}) {
  const dd = s?.drawdown ?? risk?.drawdown ?? null;
  const maxDd = s?.maxDrawdown ?? risk?.maxDrawdown ?? null;
  // The bar is today's drawdown against the deepest one on record.
  const ddDepth = dd !== null && maxDd ? Math.min(1, Math.abs(dd) / Math.abs(maxDd)) : dd !== null ? Math.min(1, Math.abs(dd) / 0.2) : 0;
  return (
    <li className="mc-rise min-w-0" style={{ ["--i" as string]: order }}>
      <button
        type="button"
        onClick={onOpen}
        className={`group block h-full w-full rounded-lg border bg-surface-raised/50 p-3.5 text-left transition-colors hover:border-brand/50 ${paper ? "border-dashed border-hairline" : "border-hairline"}`}
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-ink">{a?.display_name || a?.name || s?.name || id}</p>
            <p className="truncate text-[0.625rem] text-ink-muted">
              {fund ? fund.name : "No fund"}
              {a?.angel_account_label ? ` · ${sensitive(a.angel_account_label)}` : ""}
            </p>
          </div>
          <span
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[0.5625rem] font-bold uppercase tracking-[0.14em] ${
              state === "live" ? "live-glow border-critical/50 bg-critical/15 text-critical" : state === "paper" ? "border-good/40 text-good" : "border-hairline text-ink-muted"
            }`}
          >
            <Light tone={state === "live" ? "critical" : state === "paper" ? "good" : "muted"} live={state !== "stopped"} />
            {state}
          </span>
        </div>
        <div className="mt-3 flex items-start justify-between gap-2">
          {/* Equal halves whatever the figures: a cell sized by its own text would stay at the
              short form of a figure after the tile grew (FitMoney measures the cell). */}
          <div className="min-w-0 flex-1">
            <div className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">{paper ? "Today, on paper" : "Today"}</div>
            <div className={`min-w-0 text-sm font-semibold tabular-nums ${paper ? "text-ink-secondary" : pnlClass(s?.dayPnl ?? null)}`}><FitMoney value={s?.dayPnl ?? null} signed /></div>
          </div>
          <div className="min-w-0 flex-1 text-right">
            <div className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">{paper ? "Paper balance" : "Balance"}</div>
            <div className={`min-w-0 text-xs tabular-nums ${paper ? "text-ink-secondary" : "text-ink"}`}><FitMoney value={s?.equity ?? null} /></div>
          </div>
        </div>
        <div className={`mt-2.5 h-6 ${paper ? "text-ink-muted" : "text-brand"}`}>
          <Sparkline values={s?.spark.length ? s.spark : (risk?.spark ?? [])} height={24} fill={false} />
        </div>
        <div className="mt-2">
          <div className="flex justify-between text-[0.625rem] tabular-nums text-ink-muted">
            <span>Drawdown{maxDd !== null ? ` · worst ${signedPercent(maxDd, 1)}` : ""}</span>
            <span className={dd && !paper ? "text-loss" : ""}>{signedPercent(dd, 2)}</span>
          </div>
          <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-raised">
            <div className={`mc-grow h-full rounded-full ${paper ? "bg-ink-muted/50" : "bg-loss/70"}`} style={{ width: `${ddDepth * 100}%` }} />
          </div>
        </div>
        <span className="mt-2.5 inline-flex items-center gap-1 text-[0.625rem] font-semibold uppercase tracking-[0.16em] text-brand opacity-70 transition-opacity group-hover:opacity-100">
          Open desk <span className="transition-transform group-hover:translate-x-0.5">→</span>
        </span>
      </button>
    </li>
  );
}

// ── alerts ──────────────────────────────────────────────────────────────────

const SEV_TONE: Record<FundAlert["severity"], LightTone> = { critical: "critical", warning: "warning", info: "muted" };

export function AlertsRail({ alerts, index }: { alerts: FundAlert[]; index: number }) {
  const counts = alertCounts(alerts);
  return (
    <Panel
      title="Alerts"
      kicker="Unexplained balance moves, stale NAV, overdue calls, KYC expiring"
      index={index}
      className="h-full"
      action={
        <span className="inline-flex gap-1">
          {counts.critical > 0 && <Chip tone="critical">{counts.critical} critical</Chip>}
          {counts.warning > 0 && <Chip tone="warning">{counts.warning} warning</Chip>}
        </span>
      }
    >
      {!alerts.length ? (
        <div className="flex items-center gap-3 rounded-lg border border-good/30 bg-good/5 px-3 py-3">
          <Light tone="good" live />
          <div>
            <p className="text-xs font-semibold text-good">All clear</p>
            <p className="text-2xs text-ink-muted">Nothing in the books needs attention.</p>
          </div>
        </div>
      ) : (
        <ol className="max-h-[22rem] space-y-2 overflow-y-auto pr-1">
          {alerts.map((a) => {
            const href = a.investorId
              ? `/management/investors/${encodeURIComponent(a.investorId)}`
              : a.fundId
                ? `/management/funds/${encodeURIComponent(a.fundId)}`
                : null;
            const body = (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-2 text-[0.625rem] font-semibold uppercase tracking-[0.14em] text-ink-secondary">
                    <Light tone={SEV_TONE[a.severity]} live={a.severity === "critical"} />
                    <span className="truncate">{alertKindLabel(a.kind)}</span>
                  </span>
                  {a.date && <span className="shrink-0 text-[0.625rem] tabular-nums text-ink-muted">{dayLabel(a.date)}</span>}
                </div>
                <p className="mt-1 text-xs text-ink">{a.message}</p>
                {a.amount !== null && <p className="mt-0.5 text-2xs tabular-nums text-ink-muted">{money(a.amount)}</p>}
              </>
            );
            const cls = `block rounded-lg border px-3 py-2.5 ${
              a.severity === "critical" ? "border-critical/40 bg-critical/5" : a.severity === "warning" ? "border-warning/30 bg-warning/5" : "border-hairline"
            }`;
            return (
              <li key={a.id}>
                {href ? (
                  <Link href={href} className={`${cls} transition-colors hover:border-brand/50`}>
                    {body}
                  </Link>
                ) : (
                  <div className={cls}>{body}</div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}
