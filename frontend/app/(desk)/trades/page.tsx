"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import { EquityChart, type ChartPoint } from "@/components/EquityChart";
import { ErrorState } from "@/components/Async";
import { MoreRows, useGrowing } from "@/components/GrowingList";
import { OverPage } from "@/components/OverPage";
import { ReconciliationStatus } from "@/components/ReconciliationStatus";
import { SavedViews } from "@/components/SavedViews";
import { TagChips, TradeReviewForm } from "@/components/TradeReview";
import { Badge, Card, Empty, Skeleton, StatTile } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { matchLine, matchOf } from "@/lib/blotter";
import { activeCount, blotterFiltersFrom, filterTrades, type BlotterFilters } from "@/lib/blotterFilter";
import { reviewSummary, type TradeReview } from "@/lib/tradeReview";
import { rowMatchTitle, type ReconciliationSummary } from "@/lib/reconciliation";
import { blotterScope } from "@/lib/reportContext";
import { dayLabel, minutes, money, percent, qty, signedMoney, signedPercent, tradeTime } from "@/lib/format";
import type { DailyEquityPoint, TradeRow, TradeStats } from "@/lib/types";
import { resourceView } from "@/lib/resource";
import { FROM_LG, useMediaQuery } from "@/lib/useMediaQuery";
import { useResource } from "@/lib/useResource";

/**
 * The chart's change over its range, split into what trades made and what
 * moved in or out of the account. Its first point is the first session's
 * close, so that session's trades sit before the range.
 */
function balanceSplit(daily: DailyEquityPoint[], trades: TradeRow[]) {
  if (daily.length < 2) return null;
  const first = daily[0];
  const last = daily[daily.length - 1];
  const closed = trades.filter((t) => t.mode === "live" && t.exit_ts);
  const net = (t: TradeRow) => t.net_angel ?? t.net ?? 0;
  const inRange = closed.filter((t) => t.session_date > first.session_date && t.session_date <= last.session_date);
  const traded = inRange.reduce((sum, t) => sum + net(t), 0);
  const change = last.equity - first.equity;
  return {
    from: first.session_date,
    to: last.session_date,
    change,
    traded,
    moved: change - traded,
    n: inRange.length,
    before: closed.filter((t) => t.session_date <= first.session_date).reduce((sum, t) => sum + net(t), 0),
  };
}

async function loadBlotter(): Promise<{
  trades: TradeRow[];
  stats: TradeStats;
  rec: ReconciliationSummary | null;
  daily: DailyEquityPoint[];
}> {
  const [blotter, equity] = await Promise.all([
    apiGet<{ trades: TradeRow[]; stats: TradeStats; reconciliation?: ReconciliationSummary }>("/trades?limit=500"),
    apiGet<{ daily: DailyEquityPoint[] }>("/equity"),
  ]);
  return { trades: blotter.trades, stats: blotter.stats, rec: blotter.reconciliation ?? null, daily: equity.daily };
}

interface ReviewList {
  reviews: Record<string, TradeReview>;
  tags: { tag: string; n: number }[];
  mistakes: string[];
}

async function loadReviews(): Promise<ReviewList> {
  try {
    return await apiGet<ReviewList>("/trade-reviews");
  } catch (e) {
    // A server from before trade reviews: the Blotter works as it did, without tags.
    if (e instanceof Error && e.message === "Not Found") return { reviews: {}, tags: [], mistakes: [] };
    throw e;
  }
}

export default function BlotterPage() {
  // Loading, failed, empty and ready are four different things on screen (lib/resource.ts): "No trades recorded
  // yet" only after the server said so, a Retry when it could not be asked.
  const res = useResource("blotter", loadBlotter, { pollMs: 30_000 });
  const trades = res.data?.trades ?? [];
  const stats = res.data?.stats ?? null;
  const rec = res.data?.rec ?? null;
  const daily = res.data?.daily ?? [];
  const view = resourceView(res, (d) => d.trades.length === 0);
  const notes = useResource("trade-reviews", loadReviews, { pollMs: 60_000 });
  const reviews = useMemo(() => notes.data?.reviews ?? {}, [notes.data]);
  const [filters, setFilters] = useState<BlotterFilters>({});
  const [reviewing, setReviewing] = useState<TradeRow | null>(null);
  // The list on screen; the headline above stays over every trade (the server's figures).
  const shown = useMemo(() => filterTrades(trades, reviews, filters), [trades, reviews, filters]);
  const filtered = activeCount(filters) > 0;
  // One of the two shapes, and only as many trades as are near the screen: a year of them drawn twice, as cards
  // and as a hidden table, held a phone for 1.6 seconds before the first one showed.
  const wide = useMediaQuery(FROM_LG);
  const list = useGrowing(shown, wide);

  const dailyPoints: ChartPoint[] = daily.map((d) => ({
    label: d.session_date,
    value: d.equity,
    secondary: d.day_pl ?? undefined,
  }));
  const provisionalDay = daily.find((d) => d.source === "recorded");
  const split = balanceSplit(daily, trades);
  const firstLive = trades.filter((t) => t.mode === "live" && t.exit_ts).map((t) => t.session_date).sort()[0] ?? null;

  return (
    <div className="space-y-5">
      {view === "loading" && (
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="rounded-lg border border-hairline bg-surface p-4">
              <Skeleton rows={2} />
            </div>
          ))}
        </section>
      )}
      {stats && (
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile
            label="P&L, all real-money trades"
            value={signedMoney(stats.net)}
            delta={{ text: `${signedMoney(stats.gross)} before charges`, value: stats.gross }}
            hint={`${money(stats.charges)} in charges · ${matchLine(stats)}`}
            tone={stats.net > 0 ? "profit" : stats.net < 0 ? "loss" : "neutral"}
          />
          <StatTile
            label="Win rate"
            value={stats.n ? percent(stats.win_rate, 1) : "—"}
            hint={`${stats.wins} won · ${stats.losses} lost${stats.breakeven ? ` · ${stats.breakeven} even` : ""} · ${stats.n} closed`}
          />
          <StatTile
            label="Best / worst trade"
            value={signedMoney(stats.best)}
            delta={{ text: `${signedMoney(stats.worst)} worst`, value: stats.worst }}
          />
          <StatTile label="Average hold" value={minutes(stats.avg_hold)} />
        </section>
      )}
      {stats && (
        <p className="-mt-2 text-2xs leading-relaxed text-ink-muted">
          {blotterScope(stats.n, firstLive)}{" "}
          <Link href="/reports" className="text-brand">Reports</Link>
        </p>
      )}
      <ReconciliationStatus rec={rec} />

      <Card
        title="Angel balance at each close"
        subtitle={
          provisionalDay
            ? `Each session's closing balance: the next morning's opening ledger balance. ${dayLabel(provisionalDay.session_date)} is provisional until tomorrow's opening is read.`
            : "Each session's closing balance: the next morning's opening ledger balance, and today's live trading balance"
        }
      >
        {view === "loading" ? (
          <Skeleton rows={5} />
        ) : view === "error" ? (
          <ErrorState what="the balances" error={res.error} onRetry={res.reload} />
        ) : (
          <EquityChart
            points={dailyPoints}
            emptyMessage="Two or more completed sessions are needed to draw this."
            xLabel={(p) => dayLabel(p.label)}
          />
        )}
        {split && (
          <p className="mt-3 text-2xs text-ink-muted">
            {/* The chart's change is the balance's, so it carries money paid in
                and taken out; the Net P&L above is trades alone, from the first
                one. The two only meet once that is split out. */}
            Angel balance from the {split.from} close to {split.to}:{" "}
            <span className="text-ink">{signedMoney(split.change)}</span> = trading P&amp;L of{" "}
            {split.n} trade{split.n === 1 ? "" : "s"}{" "}
            <span className="text-ink">{signedMoney(split.traded)}</span> + money in/out (deposits, withdrawals,
            fees){" "}
            <span className="text-ink">{signedMoney(split.moved)}</span>.
            {Math.abs(split.before) >= 0.005 && stats && (
              <>
                {" "}The chart starts at the {split.from} close, so it leaves out{" "}
                <span className="text-ink">{signedMoney(split.before)}</span> from trades on or before that day:{" "}
                {signedMoney(split.traded)} + {signedMoney(split.before)} ={" "}
                <span className="text-ink">{signedMoney(split.traded + split.before)}</span>, the trading P&amp;L at the top.
              </>
            )}
          </p>
        )}
      </Card>

      <Card
        title="Trade blotter"
        subtitle="Every fill, with P&L as Angel One booked it"
        action={
          trades.length > 0 ? (
            <Badge tone="neutral">{filtered ? `${shown.length} of ${trades.length}` : trades.length} records</Badge>
          ) : undefined
        }
      >
        {view === "ready" && (
          <BlotterFilterBar
            filters={filters}
            onChange={setFilters}
            tags={[...(notes.data?.tags.map((t) => t.tag) ?? []), ...(notes.data?.mistakes ?? [])]}
          />
        )}
        {view === "error" ? (
          <ErrorState what="the blotter" error={res.error} onRetry={res.reload} />
        ) : view === "loading" ? (
          <Skeleton rows={6} />
        ) : view === "empty" ? (
          <Empty>
            No trades recorded yet. The engine takes at most one a day, and only on a qualifying
            breakout.
          </Empty>
        ) : (
          <>
          {/* Phones: a trade reads as a card — the result and net up top where
              the eye lands, the mechanics underneath. Twelve columns sideways is
              two and a half screens of scrolling to find out whether you won. */}
          {filtered && shown.length === 0 && <Empty>No trade matches these filters.</Empty>}
          {!wide && (
          <ul className="space-y-2.5">
            {list.rows.map((t) => {
              const open = !t.exit_ts;
              const net = t.net_angel ?? t.net;
              const won = (net ?? 0) > 0;
              return (
                <li key={t.id} className="tnum rounded-lg border border-hairline bg-surface-raised p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                      {open ? (
                        <Badge tone="brand">Open</Badge>
                      ) : (
                        <Badge tone={won ? "good" : "critical"}>{won ? "Win" : "Loss"}</Badge>
                      )}
                      <span className="whitespace-nowrap text-sm font-medium text-ink">
                        {t.strike} {t.side}
                      </span>
                      {t.mode === "paper" && (
                        <span className="text-2xs uppercase text-ink-muted">paper</span>
                      )}
                    </div>
                    <span
                      className={`shrink-0 text-base font-semibold ${
                        open ? "text-ink-muted" : won ? "text-profit" : "text-loss"
                      }`}
                    >
                      {open ? "—" : signedMoney(net)}
                      {t.pnl_source === "estimate" && <span className="ml-0.5 text-warning">~</span>}
                    </span>
                  </div>
                  {!open && t.mode === "live" && <Matched t={t} className="mt-1 justify-end" />}
                  <dl className="mt-2.5 grid grid-cols-3 gap-x-3 gap-y-2 text-2xs">
                    <MiniField label="In" value={t.entry_prem?.toFixed(2) ?? "—"} />
                    <MiniField label="Out" value={t.exit_prem?.toFixed(2) ?? "—"} />
                    <MiniField
                      label="Peak"
                      value={t.peak_pct != null ? signedPercent(t.peak_pct / 100, 0) : "—"}
                    />
                    <MiniField label="Lots" value={qty(t.lots)} />
                    <MiniField label="Held" value={minutes(t.hold_min)} />
                    <MiniField
                      label="Charges"
                      value={(t.charges_angel ?? t.charges) != null ? money(t.charges_angel ?? t.charges) : "—"}
                    />
                  </dl>
                  <p className="mt-2.5 border-t border-hairline pt-2 text-2xs text-ink-muted">
                    {tradeTime(t.entry_ts)}
                    {t.exit_ts ? ` → ${tradeTime(t.exit_ts)}` : ""}
                    {t.reason ? ` · ${t.reason}` : ""}
                    {" · "}
                    <Link href={`/replay?day=${t.session_date}`} className="text-brand underline underline-offset-2">
                      Replay
                    </Link>
                    {" · "}
                    <Link href={`/trades/${t.id}`} className="text-brand underline underline-offset-2">
                      Details
                    </Link>
                    {!open && (
                      <>
                        {" · "}
                        <NoteButton review={reviews[String(t.id)]} onClick={() => setReviewing(t)} />
                      </>
                    )}
                  </p>
                  <RowNotes review={reviews[String(t.id)]} className="mt-1.5" />
                </li>
              );
            })}
          </ul>
          )}

          {wide && (
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                  <th className="py-2 pr-3 font-medium">Result</th>
                  <th className="py-2 pr-3 font-medium">Entry</th>
                  <th className="py-2 pr-3 font-medium">Exit</th>
                  <th className="py-2 pr-3 font-medium">Contract</th>
                  <th className="py-2 pr-3 text-right font-medium">Lots</th>
                  <th className="py-2 pr-3 text-right font-medium">In</th>
                  <th className="py-2 pr-3 text-right font-medium">Out</th>
                  <th className="hidden py-2 pr-3 text-right font-medium lg:table-cell" title="Delta at entry, then at exit">Δ in → out</th>
                  <th className="hidden py-2 pr-3 text-right font-medium lg:table-cell" title="Implied volatility at entry">IV</th>
                  <th className="hidden py-2 pr-3 text-right font-medium xl:table-cell">Peak</th>
                  <th className="hidden py-2 pr-3 text-right font-medium xl:table-cell">Charges</th>
                  <th className="py-2 pr-3 text-right font-medium">Net</th>
                  <th className="py-2 pr-3 font-medium">Why</th>
                  <th className="py-2 text-right font-medium">Held</th>
                </tr>
              </thead>
              <tbody className="tnum">
                {list.rows.map((t) => {
                  const open = !t.exit_ts;
                  const net = t.net_angel ?? t.net;
                  const charges = t.charges_angel ?? t.charges;
                  const won = (net ?? 0) > 0;
                  return (
                    <tr key={t.id} className="border-b border-hairline last:border-0">
                      <td className="py-2 pr-3">
                        {open ? (
                          <Badge tone="brand">Open</Badge>
                        ) : (
                          <Badge tone={won ? "good" : "critical"}>{won ? "Win" : "Loss"}</Badge>
                        )}
                      </td>
                      <td className="whitespace-nowrap py-2 pr-3 text-ink-secondary">
                        <Link
                          href={`/replay?day=${t.session_date}`}
                          title="Replay this session: chart, P&L and journal together"
                          className="underline decoration-hairline underline-offset-2 hover:text-brand hover:decoration-brand"
                        >
                          {tradeTime(t.entry_ts)}
                        </Link>
                      </td>
                      <td className="whitespace-nowrap py-2 pr-3 text-ink-secondary">
                        <Link
                          href={`/trades/${t.id}`}
                          title="This trade's price path, fills and journal"
                          className="underline decoration-hairline underline-offset-2 hover:text-brand hover:decoration-brand"
                        >
                          {tradeTime(t.exit_ts)}
                        </Link>
                      </td>
                      <td className="py-2 pr-3 text-ink">
                        {t.strike} {t.side}
                        {t.mode === "paper" && (
                          <span className="ml-1.5 text-2xs uppercase text-ink-muted">paper</span>
                        )}
                      </td>
                      <td className="py-2 pr-3 text-right text-ink-secondary">{qty(t.lots)}</td>
                      <td className="py-2 pr-3 text-right text-ink-secondary">
                        {t.entry_prem?.toFixed(2) ?? "—"}
                      </td>
                      <td className="py-2 pr-3 text-right text-ink-secondary">
                        {t.exit_prem?.toFixed(2) ?? "—"}
                      </td>
                      <td className="hidden whitespace-nowrap py-2 pr-3 text-right tabular-nums text-ink-secondary lg:table-cell">
                        {t.greeks?.delta_in == null ? "—" : `${t.greeks.delta_in.toFixed(2)} → ${t.greeks.delta_out == null ? "—" : t.greeks.delta_out.toFixed(2)}`}
                      </td>
                      <td className="hidden py-2 pr-3 text-right tabular-nums text-ink-secondary lg:table-cell">
                        {t.greeks?.iv_in == null ? "—" : `${t.greeks.iv_in.toFixed(1)}%`}
                      </td>
                      <td className="hidden py-2 pr-3 text-right text-ink-secondary xl:table-cell">
                        {t.peak_pct != null ? signedPercent(t.peak_pct / 100, 0) : "—"}
                      </td>
                      <td className="hidden whitespace-nowrap py-2 pr-3 text-right text-ink-muted xl:table-cell">
                        {charges != null ? money(charges) : "—"}
                      </td>
                      <td
                        className={`whitespace-nowrap py-2 pr-3 text-right font-semibold ${
                          open ? "text-ink-muted" : won ? "text-profit" : "text-loss"
                        }`}
                      >
                        {open ? "—" : signedMoney(net)}
                        {t.pnl_source === "estimate" && (
                          <span
                            className="ml-1 text-warning"
                            title="Angel was unreachable at exit — this figure is an estimate"
                          >
                            ~
                          </span>
                        )}
                        {!open && t.mode === "live" && <Matched t={t} className="mt-0.5 justify-end" />}
                      </td>
                      <td className="py-2 pr-3 text-ink-secondary">
                        {t.reason ?? "—"}
                        <RowNotes review={reviews[String(t.id)]} className="mt-1" />
                        {!open && (
                          <span className="mt-0.5 block">
                            <NoteButton review={reviews[String(t.id)]} onClick={() => setReviewing(t)} />
                          </span>
                        )}
                      </td>
                      <td className="py-2 text-right text-ink-secondary">
                        {minutes(t.hold_min)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
            <MoreRows list={list} />
            <p className="mt-3 text-2xs leading-relaxed text-ink-muted">
              P&amp;L before charges is Angel&apos;s position book. Charges and net are Angel&apos;s own:{" "}
              <span className="text-good">✓ Angel ledger · day</span> is matched per session: the change in your Angel balance from that
              morning&apos;s opening to the next, to the paisa;{" "}
              <span className="text-good">✓ Angel balance · trade</span> is matched per trade: your trading balance right after the trade;{" "}
              <span className="text-ink-secondary">provisional</span> is the program&apos;s own figure until the
              next morning&apos;s opening balance confirms it. A <span className="text-warning">~</span> marks a
              trade Angel could not be reached for at exit.
            </p>
          </>
        )}
      </Card>
      {reviewing && <ReviewDialog trade={reviewing} onClose={() => setReviewing(null)} onSaved={() => notes.reload()} />}
    </div>
  );
}

function NoteButton({ review, onClick }: { review?: TradeReview; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="text-2xs text-brand underline underline-offset-2">
      {review ? "Review" : "Add note"}
    </button>
  );
}

function RowNotes({ review, className = "" }: { review?: TradeReview; className?: string }) {
  if (!review) return null;
  const summary = reviewSummary(review);
  return (
    <span className={`flex flex-wrap items-center gap-1 ${className}`}>
      <TagChips review={review} />
      {summary && <span className="text-[10px] text-ink-muted">{summary}</span>}
    </span>
  );
}

const SELECT =
  "rounded-md border border-hairline bg-surface-raised px-2.5 py-2 text-xs text-ink outline-none focus:border-brand";

/** Narrow the list: result, money, tag (or mistake), reviewed, dates; and saved views of them. */
function BlotterFilterBar({ filters, onChange, tags }: {
  filters: BlotterFilters;
  onChange: (f: BlotterFilters) => void;
  tags: string[];
}) {
  const set = (k: keyof BlotterFilters, v: string) => onChange({ ...filters, [k]: v || undefined });
  const uniq = Array.from(new Set(tags));
  return (
    <div className="mb-4 space-y-3 border-b border-hairline pb-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Result</span>
          <select value={filters.result ?? ""} onChange={(e) => set("result", e.target.value)} className={SELECT}>
            <option value="">All</option>
            <option value="win">Wins</option>
            <option value="loss">Losses</option>
            <option value="open">Open</option>
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Money</span>
          <select value={filters.mode ?? ""} onChange={(e) => set("mode", e.target.value)} className={SELECT}>
            <option value="">Real and paper</option>
            <option value="live">Real money</option>
            <option value="paper">Paper</option>
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Tag</span>
          <select value={filters.tag ?? ""} onChange={(e) => set("tag", e.target.value)} className={SELECT}>
            <option value="">Any</option>
            {uniq.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Reviewed</span>
          <select value={filters.reviewed ?? ""} onChange={(e) => set("reviewed", e.target.value)} className={SELECT}>
            <option value="">Either</option>
            <option value="yes">Reviewed</option>
            <option value="no">Not yet</option>
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">From</span>
          <input type="date" value={filters.from ?? ""} onChange={(e) => set("from", e.target.value)} className={SELECT} />
        </label>
        <label className="flex min-w-0 flex-col gap-1">
          <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">To</span>
          <input type="date" value={filters.to ?? ""} onChange={(e) => set("to", e.target.value)} className={SELECT} />
        </label>
      </div>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <SavedViews page="blotter" current={{ ...filters }} onApply={(f) => onChange(blotterFiltersFrom(f))} />
        {activeCount(filters) > 0 && (
          <button type="button" onClick={() => onChange({})} className="px-2 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted hover:text-ink">
            Clear filters
          </button>
        )}
      </div>
    </div>
  );
}

/** The review form over the Blotter, for one closed trade. */
function ReviewDialog({ trade, onClose, onSaved }: { trade: TradeRow; onClose: () => void; onSaved: () => void }) {
  const box = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    box.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <OverPage>
      <div
        className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-3 sm:items-center"
        onClick={(e) => {
          if (e.target === e.currentTarget) onClose();
        }}
      >
        <div
          ref={box}
          tabIndex={-1}
          role="dialog"
          aria-modal="true"
          aria-labelledby="review-title"
          className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-hairline bg-surface p-5 shadow-2xl outline-none"
        >
          <div className="mb-3 flex items-start justify-between gap-3">
            <h2 id="review-title" className="text-gold text-2xs font-semibold uppercase tracking-[0.2em]">
              {trade.strike} {trade.side} · {tradeTime(trade.entry_ts)}
            </h2>
            <button type="button" onClick={onClose} className="text-2xs uppercase tracking-[0.12em] text-ink-muted hover:text-ink">
              Close
            </button>
          </div>
          <TradeReviewForm tradeId={trade.id} onSaved={onSaved} />
        </div>
      </div>
    </OverPage>
  );
}

/** Whether a real-money trade's charges and net are Angel's own figures. */
function Matched({ t, className = "" }: { t: TradeRow; className?: string }) {
  const match = matchOf(t);
  if (match === "fund_transfer") {
    return (
      <span
        className={`flex items-center gap-1 text-2xs font-normal text-warning ${className}`}
        title={rowMatchTitle(t)}
      >
        {signedMoney(t.ledger_gap ?? null)} moved outside trading
      </span>
    );
  }
  if (match === "matched") {
    return (
      <span
        className={`flex items-center gap-1 text-2xs font-normal text-good ${className}`}
        title={rowMatchTitle(t)}
      >
        ✓ {t.reconciled === "Angel ledger" ? "Angel ledger · day" : "Angel balance · trade"}
      </span>
    );
  }
  return (
    <span
      className={`flex items-center gap-1 text-2xs font-normal text-ink-muted ${className}`}
      title={rowMatchTitle(t)}
    >
      provisional
    </span>
  );
}

function MiniField({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="uppercase tracking-[0.1em] text-ink-muted">{label}</dt>
      <dd className="mt-0.5 truncate text-xs text-ink-secondary">{value}</dd>
    </div>
  );
}
