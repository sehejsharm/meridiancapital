"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { LazyMarkedChart } from "@/components/LazyMarkedChart";
import { ReconciliationStatus } from "@/components/ReconciliationStatus";
import { SavedViews } from "@/components/SavedViews";
import { SlippageCard } from "@/components/SlippageCard";
import { TaxPnl } from "@/components/TaxPnl";
import { TearSheetCard } from "@/components/TearSheetCard";
import { ErrorState } from "@/components/Async";
import { MoreRows, useGrowing } from "@/components/GrowingList";
import { Badge, Button, Card, Empty, Skeleton, StatTile } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { basisNote, metricCell, spanLabel } from "@/lib/metricsTable";
import { contextNote, contextRows } from "@/lib/reportContext";
import { fetchAlgos } from "@/lib/algos";
import { FROM_MD, useMediaQuery } from "@/lib/useMediaQuery";
import { dayLabel, istDateTime, money, pnlClass, qty, signedMoney } from "@/lib/format";
import { journalHref } from "@/lib/journal";
import { sensitive } from "@/lib/presentation";
import type { AlgoList, ReportPayload } from "@/lib/types";

const NO_TRADES: ReportPayload["trades"] = [];

/**
 * Results.
 *
 * The page shows the same payload the CSV and PDF are rendered from, so what is
 * on screen and what downloads cannot disagree. Downloads go through a normal
 * link to the Next relay rather than a fetch-and-blob, which keeps the session
 * cookie doing the authenticating and lets the browser name the file.
 */
export default function ReportsPage() {
  const [algos, setAlgos] = useState<AlgoList | null>(null);
  const [algoId, setAlgoId] = useState<string>("");
  // Empty = from inception (the first trade or balance on record) to today: the server
  // resolves them, and the page fills the boxes from its answer.
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [report, setReport] = useState<ReportPayload | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void fetchAlgos().then(setAlgos).catch(() => setAlgos(null));
  }, []);

  const query = useMemo(() => {
    const p = new URLSearchParams();
    if (start) p.set("start", start);
    if (end) p.set("end", end);
    if (algoId) p.set("algo_id", algoId);
    return p.toString();
  }, [start, end, algoId]);

  const run = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await apiGet<ReportPayload>(`/reports${query ? `?${query}` : ""}`);
      setReport(r);
      if (!start) setStart(r.start);
      if (!end) setEnd(r.end);
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not build the report");
      setReport(null);
    } finally {
      setBusy(false);
    }
  }, [query, start, end]);

  useEffect(() => {
    void run();
    // Only on first mount; afterwards the operator chooses when to re-run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A saved view sets the boxes, then the report is run with them.
  const [applied, setApplied] = useState(false);
  useEffect(() => {
    if (!applied) return;
    setApplied(false);
    void run();
  }, [applied, run]);

  const s = report?.summary;
  const wide = useMediaQuery(FROM_MD);
  const trades = useGrowing(report?.trades ?? NO_TRADES, wide);

  return (
    <div className="space-y-5">
      <Card title="Report" subtitle="Everything recorded for the period, on screen and in the download">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Algorithm</span>
            <select
              value={algoId}
              onChange={(e) => setAlgoId(e.target.value)}
              className="rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
            >
              <option value="">All algorithms</option>
              {(algos?.algos ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">From</span>
            <input
              type="date"
              value={start}
              onChange={(e) => setStart(e.target.value)}
              className="rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">To</span>
            <input
              type="date"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
              className="rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
            />
          </label>
          <div className="flex flex-wrap items-end gap-2">
            <Button variant="primary" onClick={run} disabled={busy}>
              {busy ? "Building…" : "Run"}
            </Button>
            <Button
              onClick={() => {
                setStart(report?.inception ?? "");
                setEnd("");
              }}
              disabled={busy}
            >
              From inception
            </Button>
          </div>
        </div>

        <div className="mt-4 border-t border-hairline pt-4">
          <SavedViews
            page="reports"
            current={{ algo_id: algoId, start, end }}
            onApply={(f) => {
              setAlgoId(typeof f.algo_id === "string" ? f.algo_id : "");
              setStart(typeof f.start === "string" ? f.start : "");
              setEnd(typeof f.end === "string" ? f.end : "");
              setApplied(true);
            }}
          />
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-hairline pt-4">
          <span className="text-2xs text-ink-muted">Download</span>
          <a
            href={`/api/proxy/reports.csv?${query}`}
            className="inline-flex items-center rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50 touch:min-h-[44px] touch:px-4"
          >
            CSV
          </a>
          <a
            href={`/api/proxy/reports.pdf?${query}`}
            className="inline-flex items-center rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50 touch:min-h-[44px] touch:px-4"
          >
            PDF
          </a>
        </div>
      </Card>

      {error && <ErrorState what="the report" error={error} onRetry={() => void run()} />}
      {!error && !report && busy && <Skeleton rows={8} />}

      {s && (
        <>
          {s.scope === "paper" && (
            <div role="note" className="rounded-lg border border-dashed border-warning/50 bg-warning/5 px-4 py-2.5 text-xs text-ink-secondary">
              <strong className="font-semibold text-warning">On paper.</strong>{" "}
              There is no real-money trade in this selection: every figure below is practice money, and none of it is in the fund&apos;s books.
            </div>
          )}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label={s.scope ? `Trading P&L, ${s.scope}` : "Trading P&L"}
              value={signedMoney(s.net_pnl)}
              tone={s.net_pnl > 0 ? "profit" : s.net_pnl < 0 ? "loss" : "neutral"}
              hint={
                `${s.trades} closed trades` +
                (s.not_counted ? ` · ${s.not_counted} paper trade${s.not_counted === 1 ? "" : "s"} listed, not counted` : "")
              }
            />
            <StatTile label="Win rate" value={`${s.win_rate_pct.toFixed(1)}%`} hint={`${s.wins}W / ${s.losses}L`} />
            <StatTile
              label="Profit factor"
              value={s.profit_factor === null ? "n/a" : s.profit_factor.toFixed(2)}
              hint={`${money(s.gross_profit)} vs ${money(s.gross_loss)}`}
            />
            {/* Drawdown only: the error count used to ride in this hint ("34.31% from its
                high · 241 errors logged"), as if it had something to do with the drawdown. */}
            <StatTile
              label="Max drawdown, trading"
              value={s.max_drawdown_rs != null ? signedMoney(-s.max_drawdown_rs) : "—"}
              hint={s.max_drawdown_pct != null && s.opening_capital
                ? `${s.max_drawdown_pct.toFixed(2)}% below the peak · equity = ${money(s.opening_capital)} opening capital + trading P&L`
                : "fall from the period's best point · no opening balance on record for a %"}
            />
          </div>

          {s.period && s.since_inception && (
            <Card
              title="Selected period and since inception"
              subtitle="The same definitions in both columns (one metrics module on the server; the CSV and PDF print this table)"
            >
              <table className="w-full table-fixed text-xs">
                <thead>
                  <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                    <th className="w-2/5 py-2 pr-3 font-medium">Figure</th>
                    <th className="py-2 pr-3 text-right font-medium">
                      Selected period
                      <span className="block font-normal normal-case tracking-normal">{spanLabel(s.period.start, s.period.end)}</span>
                    </th>
                    <th className="py-2 text-right font-medium">
                      Since inception
                      <span className="block font-normal normal-case tracking-normal">{spanLabel(s.since_inception.start, s.since_inception.end)}</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {(s.metric_rows ?? []).map((m) => (
                    <tr key={m.key}>
                      <td className="py-1.5 pr-3 text-ink-secondary">{m.label}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums text-ink">{metricCell(s.period?.[m.key], m.kind)}</td>
                      <td className="py-1.5 text-right tabular-nums text-ink">{metricCell(s.since_inception?.[m.key], m.kind)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-3 text-2xs leading-relaxed text-ink-muted">
                Selected period: {basisNote(s.period)} Since inception: {basisNote(s.since_inception)} Drawdown is opening
                capital plus trading P&amp;L, trade by trade, so money paid in or taken out is never a loss; % is of the
                peak it fell from. Sharpe and Sortino a year are on daily returns (each session&apos;s net over its opening
                balance, 252 sessions, risk-free 0%){s.period.few_sessions ? ` — ${s.period.sessions} sessions in the period, too few to mean much` : ""}.
              </p>
            </Card>
          )}

          {s.context && (
            <Card title="How this matches the Blotter" subtitle={contextNote(s.context) ?? "These dates cover every real-money trade, so the figures are the Blotter's."}>
              <ul className="space-y-1.5 text-xs">
                {contextRows(s.context, report?.start ?? start, report?.end ?? end).map((r) => (
                  <li key={r.label} className={r.strong ? "border-t border-hairline pt-1.5 font-semibold text-ink" : "text-ink-secondary"}>
                    {r.label === "all" ? "= " : r.label === "before" ? "" : "+ "}{r.text}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile label="Average trade" value={signedMoney(s.average_trade)} />
            <StatTile label="Largest win" value={signedMoney(s.largest_win)} />
            <StatTile label="Largest loss" value={signedMoney(s.largest_loss)} />
            <StatTile label="Charges paid" value={money(s.total_charges)} hint={`${s.open_trades} still open`} />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <StatTile
              label="Reliability: errors logged"
              value={String(s.errors)}
              hint="Errors and criticals in the journal over this period — see Reliability for the trend"
            />
          </div>

          {s.scope === "real money" && <ReconciliationStatus rec={s.reconciliation} title="Reconciliation with Angel, this period" />}

          <Card title="Trading P&L over the period" subtitle="After charges, added up trade by trade, with every entry and exit marked">
            <LazyMarkedChart equity={report.pnl_curve ?? report.equity} trades={report.trades} height={300} />
          </Card>

          <Card title="Blotter" subtitle={`${report.trades.length} trades in the period`}>
            {!report.trades.length ? (
              <Empty>No trades in this window.</Empty>
            ) : (
              <>
                {/* A phone gets one card per trade: the table is wider than the screen. */}
                {!wide && (
                <ul className="space-y-2">
                  {trades.rows.map((t) => (
                    <li key={t.id} className="rounded-lg border border-hairline bg-surface-raised p-3 text-xs">
                      <div className="flex items-center justify-between gap-3">
                        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                          <Badge tone={t.mode === "live" ? "critical" : "neutral"}>{t.mode}</Badge>
                          <span className="whitespace-nowrap font-medium text-ink">
                            {[t.strike, t.side].filter((v) => v != null).join(" ") || t.tsym || "—"}
                          </span>
                        </div>
                        <span className={`shrink-0 whitespace-nowrap text-sm font-semibold tabular-nums ${pnlClass(t.net)}`}>
                          {t.net === null ? "—" : signedMoney(t.net)}
                        </span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-2xs tabular-nums text-ink-muted">
                        <span>{dayLabel(t.session_date)}</span>
                        <span>
                          {t.entry_prem?.toFixed(2) ?? "—"} → {t.exit_prem?.toFixed(2) ?? "open"}
                        </span>
                        <span>charges {t.charges != null ? sensitive(t.charges.toFixed(2)) : "—"}</span>
                        {t.reason && <span>{t.reason}</span>}
                      </div>
                    </li>
                  ))}
                </ul>
                )}
                {wide && (
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                        <th className="py-2 pr-3 font-medium">Date</th>
                        <th className="py-2 pr-3 font-medium">Mode</th>
                        <th className="py-2 pr-3 font-medium">Contract</th>
                        {/* The result straight after the contract, where the eye lands. */}
                        <th className="py-2 pr-3 text-right font-medium">Net</th>
                        <th className="hidden py-2 pr-3 text-right font-medium lg:table-cell">Charges</th>
                        <th className="py-2 pr-3 text-right font-medium">Entry</th>
                        <th className="py-2 pr-3 text-right font-medium">Exit</th>
                        <th className="hidden py-2 pr-3 text-right font-medium lg:table-cell">Lots</th>
                        <th className="py-2 font-medium">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-hairline">
                      {trades.rows.map((t) => (
                        <tr key={t.id}>
                          <td className="whitespace-nowrap py-2 pr-3 text-ink-secondary">{dayLabel(t.session_date)}</td>
                          <td className="py-2 pr-3">
                            <Badge tone={t.mode === "live" ? "critical" : "neutral"}>{t.mode}</Badge>
                          </td>
                          <td className="break-all py-2 pr-3 font-mono text-2xs text-ink">
                            {t.tsym ?? ([t.strike, t.side].filter((v) => v != null).join(" ") || "—")}
                          </td>
                          <td className={`whitespace-nowrap py-2 pr-3 text-right font-medium tabular-nums ${pnlClass(t.net)}`}>
                            {t.net === null ? "—" : signedMoney(t.net)}
                          </td>
                          <td className="hidden py-2 pr-3 text-right tabular-nums text-ink-muted lg:table-cell">
                            {t.charges != null ? sensitive(t.charges.toFixed(2)) : "—"}
                          </td>
                          <td className="py-2 pr-3 text-right tabular-nums text-ink-secondary">
                            {t.entry_prem?.toFixed(2) ?? "—"}
                          </td>
                          <td className="py-2 pr-3 text-right tabular-nums text-ink-secondary">
                            {t.exit_prem?.toFixed(2) ?? "open"}
                          </td>
                          <td className="hidden py-2 pr-3 text-right tabular-nums text-ink-secondary lg:table-cell">{qty(t.lots)}</td>
                          <td className="py-2 text-ink-secondary">{t.reason ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                <MoreRows list={trades} />
              </>
            )}
          </Card>

          <SlippageCard slip={report.slippage} />

          {/* The period's log lives on the Journal (filters, collapsed repeats, paging), not embedded here. */}
          <Card title="Event log" subtitle={`${(report.events_total ?? report.events.length).toLocaleString("en-IN")} entries in this period`}>
            <a
              href={journalHref({ from: report.start, to: report.end, algo: algoId || undefined })}
              className="text-xs text-brand underline underline-offset-2"
            >
              Open this period in the Journal
            </a>
          </Card>

          <p className="text-2xs text-ink-muted">
            Generated {istDateTime(report.generated_at)} · {report.algo_id} · {report.start} to {report.end}
          </p>
        </>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <TearSheetCard algoId={algoId} />
        <TaxPnl />
      </div>
    </div>
  );
}
