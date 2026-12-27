"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ErrorState } from "@/components/Async";
import { JournalList } from "@/components/JournalList";
import { SavedViews } from "@/components/SavedViews";
import { LogDownload } from "@/components/LogDownload";
import { useIsOwner } from "@/components/OwnerAccess";
import { Badge, Card, Empty, Field, Skeleton } from "@/components/ui";
import { fetchAlgos } from "@/lib/algos";
import { apiGet } from "@/lib/client-api";
import { dayLabel, duration, istDateTime, money, percent, signedMoney } from "@/lib/format";
import { parseJournalParams, type JournalFilters } from "@/lib/journal";
import { istToday } from "@/lib/istDay";
import { errorText } from "@/lib/resource";
import type { Algo, CommandRow } from "@/lib/types";
import { pollWhileVisible } from "@/lib/pollWhileVisible";

/** Where the control plane files events that belong to the desk, not one algorithm. */
const SYSTEM = "system";
const ALL = "all";
const SCOPE_KEY = "meridian:journal-scope";

interface EodReport {
  session_date: string;
  algo_id?: string;
  mode: string;
  trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  gross: number;
  charges: number;
  net: number;
  best: number;
  worst: number;
  avg_hold_min: number;
  start_equity: number;
  end_equity: number;
  day_pl: number;
  drawdown_pct: number;
}

interface RunRow {
  id: number;
  started_ts: string;
  stopped_ts: string | null;
  pid: number | null;
  mode: string | null;
  trigger: string | null;
  exit_code: number | null;
  reason: string | null;
  algo_id?: string;
}

function readScope(): string {
  try {
    return window.localStorage.getItem(SCOPE_KEY) || ALL;
  } catch {
    return ALL;
  }
}

function saveScope(scope: string) {
  try {
    window.localStorage.setItem(SCOPE_KEY, scope);
  } catch {
    /* a remembered tab is a convenience; losing it costs nothing */
  }
}

export default function JournalPage() {
  const isOwner = useIsOwner();
  const [algos, setAlgos] = useState<Algo[]>([]);
  const [scope, setScopeState] = useState<string>(ALL);
  // One date for the page: the day's summary and the journal list both follow
  // it. The list used to ignore the picker and scroll back through earlier days.
  // Empty until the page is in the browser: the page is prerendered at build time, and a date read
  // then (the build's day) put different text in the HTML from the first render in the browser
  // (React error #418, a hydration mismatch, on every day after the build).
  const [day, setDayState] = useState<string>("");
  const isToday = !day || day === istToday();
  // The list's range: the day, or a period a link brought (Reports → "Open this period in the Journal").
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [linked, setLinked] = useState<JournalFilters | null>(null);
  const setDay = useCallback((d: string) => {
    setDayState(d);
    setRange(null);
  }, []);
  const from = range?.from ?? day;
  const to = range?.to ?? day;
  // undefined: not read yet. null: read, and there is none. Only the second
  // may say "No session has been closed out yet".
  const [report, setReport] = useState<EodReport | null | undefined>(undefined);
  const [runs, setRuns] = useState<RunRow[] | undefined>(undefined);
  const [commands, setCommands] = useState<CommandRow[] | undefined>(undefined);
  const [failed, setFailed] = useState<{ report?: string; runs?: string; commands?: string }>({});
  const loadRef = useRef<() => void>(() => {});

  useEffect(() => {
    // A link's filters win over the remembered scope.
    const f = parseJournalParams(window.location.search);
    setScopeState(f.algo ?? readScope());
    if (f.from || f.to) {
      const a = f.from ?? f.to ?? istToday();
      const b = f.to ?? f.from ?? istToday();
      setRange({ from: a <= b ? a : b, to: a <= b ? b : a });
      setDayState(a <= b ? b : a);
    } else {
      setDayState(istToday());
    }
    setLinked({ types: f.types, severity: f.severity, q: f.q });
  }, []);
  const setScope = useCallback((next: string) => {
    setScopeState(next);
    saveScope(next);
  }, []);

  useEffect(() => {
    void fetchAlgos()
      .then((list) => setAlgos(list.algos))
      .catch(() => {
        /* the picker still offers All and Desk */
      });
  }, []);

  const names = useMemo(() => {
    const map: Record<string, string> = { [SYSTEM]: "Desk" };
    for (const a of algos) map[a.id] = a.name;
    return map;
  }, [algos]);

  // A scope that no longer exists (the algorithm was removed) falls back to All.
  useEffect(() => {
    if (algos.length && scope !== ALL && scope !== SYSTEM && !names[scope]) setScope(ALL);
  }, [algos, names, scope, setScope]);

  const filter = scope === ALL ? "" : `algo=${encodeURIComponent(scope)}`;
  const isAlgo = scope !== ALL && scope !== SYSTEM;

  useEffect(() => {
    if (!day) return; // the date is set on mount (above)
    let cancelled = false;
    // A new scope has not been read yet: another strategy's figures must not stand in.
    setReport(undefined);
    setRuns(undefined);
    setCommands(undefined);
    setFailed({});
    const load = async () => {
      const q = (base: string, extra = "") =>
        `${base}?${[extra, filter].filter(Boolean).join("&")}`;
      const [eod, runList, cmdList] = await Promise.allSettled([
        scope === SYSTEM
          ? Promise.resolve({ report: null })
          : apiGet<{ report: EodReport | null }>(q("/reports/eod", isToday ? "" : `date=${day}`)),
        apiGet<{ runs: RunRow[] }>(q("/runs")),
        apiGet<{ commands: CommandRow[] }>(q("/commands")),
      ]);
      if (cancelled) return;
      // A failed read is said as such (never a confident "No runs recorded" it did not read).
      if (eod.status === "fulfilled") setReport(eod.value.report);
      if (runList.status === "fulfilled") setRuns(runList.value.runs);
      if (cmdList.status === "fulfilled") setCommands(cmdList.value.commands);
      setFailed({
        report: eod.status === "rejected" ? errorText(eod.reason) : undefined,
        runs: runList.status === "rejected" ? errorText(runList.reason) : undefined,
        commands: cmdList.status === "rejected" ? errorText(cmdList.reason) : undefined,
      });
    };
    loadRef.current = () => void load();
    const stop = pollWhileVisible(() => void load(), 30_000);
    return () => {
      cancelled = true;
      stop();
    };
  }, [scope, filter, day, isToday]);
  const retry = () => loadRef.current();

  const scopeName = scope === ALL ? "All strategies" : (names[scope] ?? scope);
  // The list's filters: the scope and range the page owns, plus any type, severity or text a link brought.
  const listFilters = useMemo<JournalFilters>(
    () => ({ ...(linked ?? {}), algo: scope === ALL ? undefined : scope, from, to }),
    [linked, scope, from, to],
  );
  const live = Boolean(to) && to >= istToday();
  // Saved views: the scope, the list's severity, type and text, and the dates only when a range was chosen
  // (a view without dates follows the day picked).
  const [listQuery, setListQuery] = useState<JournalFilters | null>(null);
  const viewFilters = useMemo(
    () => ({
      algo: scope === ALL ? undefined : scope,
      types: listQuery?.types,
      severity: listQuery?.severity,
      q: listQuery?.q,
      ...(range ? { from: range.from, to: range.to } : {}),
    }),
    [scope, listQuery, range],
  );
  const applyView = useCallback(
    (f: Record<string, unknown>) => {
      const str = (v: unknown) => (typeof v === "string" ? v : undefined);
      const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : undefined);
      setScope(str(f.algo) ?? ALL);
      const a = str(f.from);
      const b = str(f.to);
      if (a && b) {
        setRange({ from: a <= b ? a : b, to: a <= b ? b : a });
        setDayState(a <= b ? b : a);
      } else {
        setRange(null);
      }
      setLinked({ types: list(f.types), severity: list(f.severity), q: str(f.q) });
    },
    [setScope],
  );

  return (
    <div className="space-y-5">
      <ScopePicker
        scope={scope}
        options={[
          { id: ALL, label: "All" },
          ...algos.map((a) => ({ id: a.id, label: a.name })),
          { id: SYSTEM, label: "Desk" },
        ]}
        onPick={setScope}
      />

      {day ? <LogDownload algoId={scope === ALL ? undefined : scope} day={day} onDay={setDay} /> : <Skeleton rows={2} />}
      <SavedViews page="journal" current={viewFilters} onApply={applyView} />
      {range && (
        <p className="text-2xs text-ink-muted">
          The list shows {dayLabel(range.from)} to {dayLabel(range.to)}, from a link.{" "}
          <button type="button" className="text-brand underline underline-offset-2" onClick={() => setRange(null)}>
            Show {dayLabel(day)} only
          </button>
        </p>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        {linked === null ? (
          <Card title="Journal">
            <Skeleton rows={8} />
          </Card>
        ) : (
          <JournalList
            key={JSON.stringify(linked)}
            filters={listFilters}
            live={live}
            canReadRaw={isOwner}
            onQueryChange={setListQuery}
            algoNames={scope === ALL ? names : undefined}
            title={`Journal · ${from === to ? dayLabel(from) : `${dayLabel(from)} – ${dayLabel(to)}`}`}
            subtitle={`${scope === ALL ? "Every strategy" : scopeName}, newest first${live ? " · live" : ""}`}
          />
        )}

        <div className="space-y-5">
          {scope !== SYSTEM && (
          <Card
            title={isToday ? "Last end-of-day report" : `End-of-day report · ${dayLabel(day)}`}
            subtitle={
              report
                ? `Session of ${dayLabel(report.session_date)}${
                    !isAlgo && report.algo_id ? ` · ${names[report.algo_id] ?? report.algo_id}` : ""
                  }`
                : undefined
            }
            action={
              report ? (
                <Badge tone={report.mode === "live" ? "critical" : "neutral"}>
                  {report.mode === "live" ? "Real money" : "Paper"}
                </Badge>
              ) : undefined
            }
          >
            {report === undefined && failed.report ? (
              <ErrorState what="the end-of-day report" error={failed.report} onRetry={retry} />
            ) : report === undefined ? (
              <Skeleton rows={6} />
            ) : !report ? (
              <Empty>{isToday ? "No session has been closed out yet." : "No session was closed out on this date."}</Empty>
            ) : (
              <dl className="divide-y divide-hairline">
                <Field
                  label="Trades"
                  value={`${report.trades} · ${report.wins} won, ${report.losses} lost`}
                />
                <Field
                  label="Win rate"
                  value={report.trades ? percent(report.win_rate, 0) : "—"}
                />
                <Field label="Gross" value={signedMoney(report.gross)} />
                <Field label="Charges" value={money(report.charges)} />
                <Field
                  label="Net"
                  value={signedMoney(report.net)}
                  tone={report.net >= 0 ? "text-profit" : "text-loss"}
                />
                <Field label="Opening balance" value={money(report.start_equity)} />
                <Field label="Closing value" value={money(report.end_equity)} />
                <Field
                  label="Day's trading P&L"
                  value={signedMoney(report.day_pl)}
                  tone={report.day_pl >= 0 ? "text-profit" : "text-loss"}
                />
                <Field label="Drawdown halt meter" value={percent(report.drawdown_pct)} />
                <Field label="Average hold" value={duration(report.avg_hold_min * 60)} />
              </dl>
            )}
          </Card>
          )}

          {scope !== SYSTEM && (
          <>
          <Card title="Engine runs" subtitle="Every start and stop, with why">
            {runs === undefined && failed.runs ? (
              <ErrorState what="the runs" error={failed.runs} onRetry={retry} />
            ) : runs === undefined ? (
              <Skeleton rows={4} />
            ) : runs.length === 0 ? (
              <Empty>No runs recorded.</Empty>
            ) : (
              <ol className="space-y-2.5">
                {runs.map((run) => (
                  <li key={run.id} className="border-b border-hairline pb-2.5 last:border-0 last:pb-0">
                    <div className="flex items-center justify-between gap-3">
                      <span className="text-xs tabular-nums text-ink">
                        {istDateTime(run.started_ts)}
                      </span>
                      <Badge
                        tone={
                          run.stopped_ts === null
                            ? "good"
                            : run.exit_code === 0 || run.exit_code === null
                              ? "neutral"
                              : "critical"
                        }
                      >
                        {run.stopped_ts === null ? "Running" : `exit ${run.exit_code ?? "?"}`}
                      </Badge>
                    </div>
                    <div className="mt-0.5 text-2xs text-ink-muted">
                      {!isAlgo && run.algo_id ? `${names[run.algo_id] ?? run.algo_id} · ` : ""}
                      {run.mode === "live" ? "real money" : run.mode} · triggered by{" "}
                      {run.trigger ?? "—"} · pid {run.pid ?? "—"}
                      {run.reason ? ` · ${run.reason}` : ""}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>

          <Card title="Control commands" subtitle="Instructions sent to the engine">
            {commands === undefined && failed.commands ? (
              <ErrorState what="the commands" error={failed.commands} onRetry={retry} />
            ) : commands === undefined ? (
              <Skeleton rows={3} />
            ) : commands.length === 0 ? (
              <Empty>No commands issued.</Empty>
            ) : (
              <ol className="space-y-2">
                {commands.slice(0, 15).map((cmd) => (
                  <li key={cmd.id} className="flex items-baseline justify-between gap-3 text-xs">
                    <span className="text-ink">
                      <span className="font-medium uppercase tracking-[0.08em]">{cmd.action}</span>
                      <span className="ml-2 text-2xs text-ink-muted">
                        {!isAlgo && cmd.algo_id ? `${names[cmd.algo_id] ?? cmd.algo_id} · ` : ""}
                        {istDateTime(cmd.created_ts)} · {cmd.issued_by ?? "—"}
                      </span>
                    </span>
                    <span
                      className={`shrink-0 text-2xs ${
                        cmd.status === "done"
                          ? "text-good"
                          : cmd.status === "failed"
                            ? "text-critical"
                            : "text-ink-muted"
                      }`}
                      title={cmd.result ?? undefined}
                    >
                      {cmd.status}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </Card>
          </>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * Which strategy's journal to read.
 *
 * A row of chips rather than a select: with two or three strategies every
 * option is visible at once, and on a phone the row scrolls sideways inside
 * itself instead of widening the page.
 */
function ScopePicker({
  scope,
  options,
  onPick,
}: {
  scope: string;
  options: { id: string; label: string }[];
  onPick: (id: string) => void;
}) {
  return (
    // The tabs wrap onto a second row rather than run off the screen edge: a
    // strategy cut in half at the border read as a layout fault.
    <nav aria-label="Strategy">
      <div className="inline-flex max-w-full flex-wrap gap-1 rounded-lg border border-hairline bg-surface p-1">
        {options.map((o) => (
          <button
            key={o.id}
            type="button"
            aria-pressed={scope === o.id}
            onClick={() => onPick(o.id)}
            className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors touch:min-h-[40px] ${
              scope === o.id
                ? "bg-brand-dim text-brand"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            {o.label}
          </button>
        ))}
      </div>
    </nav>
  );
}
