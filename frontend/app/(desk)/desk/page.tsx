"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";

import { AlgoCard } from "@/components/AlgoCard";
import { AngelBalance } from "@/components/AngelBalance";
import { ExitPlanCard } from "@/components/ExitPlan";
import { HealthStrip } from "@/components/HealthStrip";
import { HolidayNotice } from "@/components/HolidayNotice";
import { NoTradeNotice } from "@/components/NoTradeNotice";
import { PreMarketSummary } from "@/components/PreMarket";
import { LiveTape } from "@/components/LiveTape";
import { LazyMarkedChart } from "@/components/LazyMarkedChart";
import { NewsPanel } from "@/components/NewsPanel";
import { NiftyTicker } from "@/components/NiftyTicker";
import { RateGauges } from "@/components/RateGauges";
import { useIsOwner } from "@/components/OwnerAccess";
import { RemoveAlgoDialog } from "@/components/RemoveAlgoDialog";
import { RunModeDialog } from "@/components/RunModeDialog";
import { StalenessMonitor } from "@/components/StalenessMonitor";
import { NiftyChart } from "@/components/NiftyChart";
import { ChainSection } from "@/components/ChainSection";
import { ConfigDriftNotice } from "@/components/ProgramConfig";
import { CountUpMoney } from "@/components/CountUp";
import { Sparkline } from "@/components/Sparkline";
import { ErrorState } from "@/components/Async";
import { Badge, Card, Empty, Pending, Skeleton, StatTile } from "@/components/ui";
import { apiGet, apiPost } from "@/lib/client-api";
import { accountFigures, dayLabelOf, valueLabel, type AccountFigures } from "@/lib/account";
import { fetchAlgos } from "@/lib/algos";
import { errorText } from "@/lib/resource";
import { dayLabel, money, signedMoney } from "@/lib/format";
import { sensitive } from "@/lib/presentation";
import { useLinkView } from "@/lib/link";
import { useLiveFeed } from "@/lib/LiveContext";
import { noSale } from "@/lib/stopState";
import { deskToAskFor, homeAlgo, rememberDesk } from "@/lib/deskScope";
import { recordedAt, useAlgoSnapshot } from "@/lib/recorded";
import type { Algo, AlgoList, EquityPoint, TradeRow } from "@/lib/types";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { isTradeEvent, newestId } from "@/lib/pushed";
import { usePushedTick } from "@/lib/usePushedTick";

/**
 * The deck: one algorithm's own desk.
 *
 * Each algorithm is its own fund, so a desk shows exactly one. With no
 * ?algo= it is the real-money algorithm's (the running live one, else the one
 * set to live, else the first registered); /desk?algo=<id> opens another
 * algorithm's desk, where nothing of the others' appears: its own snapshot,
 * equity curve, trades and card. The switcher names the other desks only.
 */

/** One desk's day: its marks, whose account they are, and its trades. Kept with the desk's id, so an answer
 *  for another desk is never drawn on this one. */
interface DeskDay {
  id: string;
  equity: EquityPoint[];
  day: { date: string; recorded: boolean; paper: boolean | null } | null;
  trades: TradeRow[];
}
const NO_MARKS: EquityPoint[] = [];
const NO_TRADES: TradeRow[] = [];
const NOT_READ: ReturnType<typeof useAlgoSnapshot> = { snapshot: null, live: false };

/** How the headline figure is made up, in the desk's three words: the rule
 *  opening + trading + in/out = balance holds to the paisa. */
function breakdown(f: AccountFigures, asOf: string | null): string {
  const parts: string[] = [];
  if (f.opening != null) parts.push(`opening ${money(f.opening)}`);
  if (f.trading != null) parts.push(`${signedMoney(f.trading)} trading`);
  if (f.other != null && Math.abs(f.other) >= 0.005) parts.push(`${signedMoney(f.other)} money in/out`);
  if (f.inTrade) parts.push("open trade at market");
  if (asOf) parts.push(asOf);
  return parts.join(" · ");
}

// TradingView's embed shows only when its tab is chosen; its code loads then too.
const TradingViewChart = dynamic(() => import("@/components/TradingViewChart").then((m) => m.TradingViewChart));

export default function DeckPage() {
  // useSearchParams needs a boundary for the static build.
  return (
    <Suspense fallback={<Skeleton rows={6} />}>
      <Deck />
    </Suspense>
  );
}

function Deck() {
  const { events } = useLiveFeed();
  const asked = useSearchParams().get("algo");
  const [algos, setAlgos] = useState<AlgoList | null>(null);
  const list = algos?.algos ?? [];
  const scope = list.find((a) => a.id === asked) ?? homeAlgo(list);
  const scopeId = scope?.id ?? null;
  // Until the list is here the reads go out for the desk it will most likely name (lib/deskScope.ts); what they
  // answer is drawn only once it has.
  const likely = useMemo(() => deskToAskFor(asked), [asked]);
  const askId = algos ? scopeId : likely;
  useEffect(() => {
    if (scopeId && !asked) rememberDesk(scopeId);
  }, [scopeId, asked]);
  // This desk's algorithm only: its own snapshot, never the headline one's.
  const read = useAlgoSnapshot(askId, scope?.runtime.pid ?? null, Boolean(scope?.runtime.running));
  const own = scopeId ? read : NOT_READ;
  const { snapshot, live } = own;
  const [day, setDay] = useState<DeskDay | null>(null);
  const shown = day && day.id === scopeId ? day : null;
  const equity = shown?.equity ?? NO_MARKS;
  const equityDay = shown?.day ?? null;
  const trades = shown?.trades ?? NO_TRADES;
  const chartRead = shown !== null;
  const [busy, setBusy] = useState<string | null>(null);
  // TradingView's free widget does not reliably carry NSE's NIFTY, so the
  // chart drawn from Angel's own candles is the default.
  const [chartView, setChartView] = useState<"native" | "tradingview">("native");
  const [notice, setNotice] = useState<string | null>(null);

  // A failed read used to leave the fleet's skeleton up for good (and the chart's "no samples yet" stood in for
  // an answer it never got): each now shows the failure with a Retry (lib/resource.ts).
  const [algosError, setAlgosError] = useState<string | null>(null);
  const [chartFailed, setChartFailed] = useState<{ id: string; text: string } | null>(null);
  const chartError = chartFailed && chartFailed.id === scopeId ? chartFailed.text : null;
  const loadAlgos = useCallback(async () => {
    try {
      setAlgos(await fetchAlgos());
      setAlgosError(null);
    } catch (e) {
      setAlgosError(errorText(e));
    }
  }, []);

  useEffect(() => pollWhileVisible(() => void loadAlgos(), 10_000), [loadAlgos]);

  // Re-read when a position opens or closes, and every half minute besides.
  // It used to re-read on every engine snapshot — two relay calls a second
  // while an engine ran — for a chart that changes a few times a day.
  const positionKey = snapshot?.position?.tsym ?? "flat";
  const [chartTick, setChartTick] = useState(0);
  // And when the socket pushes a trade line (an entry, an exit, a fill): the list changes then, not on a clock.
  const tradePush = usePushedTick(newestId(events, isTradeEvent), 1000);
  useEffect(() => {
    if (!askId) return;
    const q = `&algo=${encodeURIComponent(askId)}`;
    let gone = false;
    const load = async () => {
      try {
        const [e, t] = await Promise.all([
          // The control plane returns today's samples as "intraday"; this read
          // "curve", which never existed, so the chart was always empty.
          apiGet<{ intraday?: EquityPoint[]; session_date?: string; recorded?: boolean; paper?: boolean }>(
            `/equity?limit=600&daily=0${q}`,
          ),
          // The rows only: the headline figures and reconciliation (summary) are the Trades page's.
          apiGet<{ trades: TradeRow[] }>(`/trades?limit=80&summary=0${q}`),
        ]);
        if (gone) return;       // another desk has been opened since: a late answer used to put this one's curve on it
        setDay({
          id: askId,
          equity: e.intraday ?? [],
          day: e.session_date ? { date: e.session_date, recorded: Boolean(e.recorded), paper: e.paper ?? null } : null,
          // The marks are one account's, and so are the buys and sells drawn on them (a server that does not say: all).
          trades: (t.trades ?? []).filter((x) => e.paper === undefined || (x.mode === "paper") === e.paper),
        });
        setChartFailed(null);
      } catch (e) {
        if (!gone) setChartFailed({ id: askId, text: errorText(e) });
      }
    };
    const stop = pollWhileVisible(() => void load(), 30_000);
    return () => {
      gone = true;
      stop();
    };
  }, [positionKey, chartTick, tradePush, askId]);

  const control = useCallback(
    async (algoId: string, action: "start" | "stop", mode?: "paper" | "live") => {
      setBusy(algoId);
      setNotice(null);
      try {
        const answer = await apiPost(`/algos/${algoId}/${action}`, mode ? { mode } : undefined);
        setNotice(noSale(answer));      // null when the sale is booked or nothing was held
        await loadAlgos();
      } catch (e) {
        setNotice(e instanceof Error ? e.message : `could not ${action} ${algoId}`);
      } finally {
        setBusy(null);
      }
    },
    [loadAlgos],
  );

  // Removing one takes it off the desk for good; the desk then opens on the next one.
  const owner = useIsOwner();
  const [removing, setRemoving] = useState<Algo | null>(null);
  const [removed, setRemoved] = useState<string | null>(null);

  // Starting is never one tap: the desk asks which money this will trade.
  const [asking, setAsking] = useState<string | null>(null);
  const pickMode = useCallback(
    async (mode: "paper" | "live") => {
      const algoId = asking;
      setAsking(null);
      if (algoId) await control(algoId, "start", mode);
    },
    [asking, control],
  );

  // The same list until a line arrives: a new one every render restarted the tape's
  // new-line highlight with each engine tick, so it never cleared while one ran.
  const tape = useMemo(
    () => events.filter((e) => !e.algo_id || !scopeId || e.algo_id === scopeId).slice(0, 60),
    [events, scopeId],
  );

  const others = list.filter((a) => a.id !== scopeId);
  const isLive = scope?.mode === "live" || scope?.runtime.mode === "live";
  const account = snapshot?.account;
  const figures = accountFigures(account, Boolean(snapshot?.position));
  // Whose money these figures are: the run's that published them.
  const paper = snapshot?.engine?.mode === "paper";
  const asOf = snapshot && !live ? `last recorded ${recordedAt(snapshot.ts)} IST` : null;

  return (
    <div className="space-y-5">
      <RunModeDialog
        name={list.find((a) => a.id === asking)?.name ?? "this algorithm"}
        open={asking !== null}
        busy={busy !== null}
        onPick={(mode) => void pickMode(mode)}
        onCancel={() => setAsking(null)}
      />
      <RemoveAlgoDialog
        algo={removing}
        onClose={() => setRemoving(null)}
        onRemoved={(text) => {
          setRemoving(null);
          setNotice(null);
          setRemoved(text);
          window.scrollTo({ top: 0 }); // the card is gone from under the finger; the line that says so is up here
          void loadAlgos();
        }}
      />

      {removed && (
        <div role="status" className="rounded-lg border border-good/40 bg-good/10 px-4 py-3 text-xs text-good">
          {removed}
        </div>
      )}

      <HolidayNotice />
      {scopeId && <NoTradeNotice algo={scopeId} />}
      <PreMarketSummary />
      <Link href="/today" className="block rounded-md border border-hairline bg-surface px-4 py-3 text-xs font-semibold uppercase tracking-[0.1em] text-brand sm:hidden">
        Today on one screen →
      </Link>
      <ConfigDriftNotice />
      <StalenessMonitor />
      {others.length > 0 && scope && <DeskSwitcher current={scope} others={others} />}
      <NiftyTicker own={own} />

      {notice && (
        <div role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
          {notice}
        </div>
      )}

      {scope?.runtime.running && scope.runtime.mode === "live" && (
        <div className="rounded-lg border border-critical/50 bg-critical/10 px-4 py-2.5 text-xs text-critical">
          <strong className="font-semibold">{scope.display_name || scope.name} is trading real money.</strong>{" "}
          Orders placed now are live at Angel One.
        </div>
      )}

      {paper && account && (
        <div role="note" className="rounded-lg border border-dashed border-warning/50 bg-warning/5 px-4 py-2.5 text-xs text-ink-secondary">
          <strong className="font-semibold text-warning">On paper.</strong>{" "}
          {scope ? scope.display_name || scope.name : "This algorithm"} trades practice money. Its balance, trades and P&amp;L here are not real, and none of it is in the fund&apos;s books.
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatTile
          label={valueLabel(figures, paper)}
          value={account ? <CountUpMoney value={figures.value} /> : "—"}
          hint={account ? breakdown(figures, asOf) : undefined}
          tone={paper ? undefined : "brand"}
          spark={<Sparkline values={equity.map((p) => p.equity)} className={paper ? "text-ink-muted" : "text-brand"} label="Equity through the session" />}
        />
        <StatTile
          label={dayLabelOf(paper)}
          value={account ? <CountUpMoney value={figures.trading} signed /> : "—"}
          spark={
            <Sparkline
              values={equity.map((p) => p.day_pl ?? null)}
              className={(figures.trading ?? 0) >= 0 ? "text-profit" : "text-loss"}
              label="Day's P&L through the session"
            />
          }
          delta={
            account && figures.trading != null && figures.opening
              ? { text: `${sensitive(`${((100 * figures.trading) / figures.opening).toFixed(2)}%`)} of the opening balance`, value: figures.trading }
              : undefined
          }
          hint={
            account
              ? [figures.charges != null ? `after ${money(figures.charges)} charges` : null,
                 asOf ? `session of ${dayLabel(snapshot!.ts)}` : null]
                  .filter(Boolean).join(" · ") || undefined
              : undefined
          }
        />
        <StatTile
          label="Trading"
          value={!scope ? "—" : scope.runtime.running ? (scope.runtime.mode === "live" ? "Real money" : "Paper") : "Stopped"}
          hint={scope ? `set to ${isLive ? "real money" : "paper"}` : undefined}
        />
        {/* The dashboard's link to the server — not a trading mode, so it no
            longer says "Live" beside a desk that is trading paper. */}
        <LinkTile
          hint={
            live && snapshot?.engine.phase
              ? `engine ${snapshot.engine.phase.toLowerCase()}`
              : "no engine running"
          }
        />
      </div>

      <section aria-labelledby="fleet-heading" className="space-y-3">
        <h2 id="fleet-heading" className="text-2xs font-semibold uppercase tracking-[0.16em] text-brand">
          {scope ? `${scope.display_name || scope.name} desk` : "Algorithm"}
        </h2>
        {!algos && algosError ? (
          <ErrorState what="the algorithms" error={algosError} onRetry={() => void loadAlgos()} />
        ) : !algos ? (
          <Skeleton rows={4} className="rounded-lg border border-hairline bg-surface p-4" />
        ) : !scope ? (
          <Empty>No algorithms registered yet.</Empty>
        ) : (
          <AlgoCard
            key={scope.id}
            algo={scope}
            snapshot={live ? snapshot : null}
            recorded={live ? null : (scope.last ?? null)}
            busy={busy === scope.id}
            compact={false}
            wide="md"
            onStart={() => setAsking(scope.id)}
            onStop={() => void control(scope.id, "stop")}
            onRemove={owner ? () => setRemoving(scope) : undefined}
          />
        )}
      </section>

      {/* grid-cols-1 and min-w-0 are load-bearing on a phone: without them a wide chart or table sizes
          the column past the screen, and the page (which clips sideways overflow) cuts the cards off. */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0 space-y-5">
          <Card
            title="NIFTY 50"
            subtitle={chartView === "native" ? "Today, one-minute candles" : "TradingView"}
            action={
              <div className="flex shrink-0 rounded-full border border-hairline p-0.5 text-2xs [overflow-wrap:normal]" role="tablist">
                {(["native", "tradingview"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    role="tab"
                    aria-selected={chartView === v}
                    onClick={() => setChartView(v)}
                    className={`whitespace-nowrap rounded-full px-3 py-1 uppercase tracking-[0.1em] transition-colors touch:min-h-[36px] ${
                      chartView === v ? "nav-active" : "text-ink-muted hover:text-ink"
                    }`}
                  >
                    {v === "native" ? "Chart" : "TradingView"}
                  </button>
                ))}
              </div>
            }
          >
            {chartView === "native" ? <NiftyChart height={380} /> : <TradingViewChart height={380} />}
          </Card>

          <ChainSection algo={algos || algosError ? scopeId : undefined} />

          <Card
            title={dayLabelOf(equityDay?.paper ?? false)}
            subtitle={
              equityDay?.recorded
                ? `Last session, ${dayLabel(equityDay.date)} · after charges · every buy and sell marked`
                : "After charges, minute by minute · every buy marked as it fills, every sell with its result"
            }
          >
            {!chartRead && chartError ? (
              <ErrorState what="the day's P&L" error={chartError} onRetry={() => setChartTick((n) => n + 1)} />
            ) : !chartRead ? (
              <Skeleton rows={6} />
            ) : (
              <LazyMarkedChart
                equity={equity}
                trades={trades}
                position={live ? (snapshot?.position ?? null) : null}
                height={280}
                measure="day_pl"
              />
            )}
          </Card>
        </div>

        <div className="min-w-0 space-y-5">
          {live && <ExitPlanCard position={snapshot?.position ?? null} />}
          {account?.money && (
            <AngelBalance m={account.money} recorded={!live} paper={paper} position={snapshot?.position ?? null} />
          )}
          <HealthStrip />
          <RateGauges api={snapshot?.health?.api} recordedAt={live ? null : (snapshot?.ts ?? null)} />
          <LiveTape events={tape} height={300} />
          <NewsPanel limit={10} />
        </div>
      </div>
    </div>
  );
}

/** Its own component so only this tile re-renders as the link ages. */
function LinkTile({ hint }: { hint: string }) {
  const v = useLinkView();
  return <StatTile label="Data link" value={v.tone === "good" ? "Connected" : (v.label ?? "—")} hint={hint} />;
}

/**
 * The other desks, by name only: each is its own fund, so none of its figures
 * appear here. Picking one opens that algorithm's own desk.
 */
function DeskSwitcher({ current, others }: { current: Algo; others: Algo[] }) {
  return (
    <nav aria-label="Desks" className="flex flex-wrap items-center gap-2 text-xs">
      <span className="text-2xs font-semibold uppercase tracking-[0.16em] text-ink-muted">Desks</span>
      <span className="rounded-full border border-brand/50 bg-brand/10 px-3 py-1 font-semibold text-brand" aria-current="page">
        {current.display_name || current.name}
      </span>
      {others.map((a) => (
        <Link
          key={a.id}
          href={`/desk?algo=${encodeURIComponent(a.id)}`}
          className="rounded-full border border-hairline px-3 py-1 text-ink-muted hover:text-ink"
        >
          {a.display_name || a.name}
        </Link>
      ))}
    </nav>
  );
}
