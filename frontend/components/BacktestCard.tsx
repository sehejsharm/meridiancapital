"use client";

import { useCallback, useEffect, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Badge, Button, Card, Empty, Skeleton, StatTile } from "@/components/ui";
import {
  cumulativePath, detectFormat, fileProblem, type BacktestCompare, type BacktestMeta, type BacktestPreview,
} from "@/lib/backtest";
import { apiDelete, apiGet, apiPost } from "@/lib/client-api";
import { dayLabel, pnlClass, signedMoney } from "@/lib/format";

const W = 400;
const H = 120;

/**
 * Live against an imported backtest, day by day: the owner imports the backtest's own trades
 * (CSV or JSON, checked first), and every account sees how real-money days line up with it.
 */
export function BacktestCard() {
  const owner = useIsOwner();
  const [list, setList] = useState<BacktestMeta[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [cmp, setCmp] = useState<BacktestCompare | null>(null);
  const [importing, setImporting] = useState(false);

  const loadList = useCallback(async (select?: number) => {
    try {
      const d = await apiGet<{ backtests: BacktestMeta[] }>("/backtests");
      setList(d.backtests);
      setError(null);
      setPicked((p) => select ?? (p != null && d.backtests.some((b) => b.id === p) ? p : (d.backtests[0]?.id ?? null)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not load the backtests");
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    setCmp(null);
    if (picked == null) return;
    apiGet<BacktestCompare>(`/backtests/${picked}/compare`)
      .then(setCmp)
      .catch((e) => setError(e instanceof Error ? e.message : "could not compare"));
  }, [picked]);

  const remove = async () => {
    const b = list?.find((x) => x.id === picked);
    if (!b || !window.confirm(`Delete the backtest "${b.name}"? Its imported trades go with it.`)) return;
    try {
      await apiDelete(`/backtests/${b.id}`);
      setPicked(null);
      await loadList();
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not delete");
    }
  };

  const title = "Live vs backtest, day by day";
  if (error === "Not Found") {
    return <Card title={title}><Empty>The server does not take backtest imports yet. Update the server to switch it on.</Empty></Card>;
  }
  if (list === null && !error) return <Card title={title}><Skeleton rows={4} /></Card>;

  return (
    <Card
      title={title}
      subtitle="Real-money results after charges against an imported backtest's own trades, on the days both cover"
      action={
        list && list.length > 0 ? (
          <select
            aria-label="Backtest"
            value={picked ?? ""}
            onChange={(e) => setPicked(Number(e.target.value))}
            className="max-w-[12rem] rounded-md border border-hairline bg-surface-raised px-2 py-1 text-xs text-ink"
          >
            {list.map((b) => (
              <option key={b.id} value={b.id}>{b.name}</option>
            ))}
          </select>
        ) : undefined
      }
    >
      {error && <p role="alert" className="mb-3 text-xs text-critical">{error}</p>}
      {!list?.length ? (
        <Empty>
          {owner
            ? "No backtest is imported. Import the backtest's trades below to compare them with live trading."
            : "No backtest is imported yet. The owner imports one from this card."}
        </Empty>
      ) : !cmp ? (
        <Skeleton rows={4} />
      ) : (
        <Comparison cmp={cmp} />
      )}

      {owner && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={() => setImporting((v) => !v)}>{importing ? "Close the import" : "Import a backtest"}</Button>
          {picked != null && <Button variant="ghost" onClick={() => void remove()}>Delete this backtest</Button>}
        </div>
      )}
      {owner && importing && (
        <ImportForm
          onStored={(id) => {
            setImporting(false);
            void loadList(id);
          }}
        />
      )}
    </Card>
  );
}

function Comparison({ cmp }: { cmp: BacktestCompare }) {
  const b = cmp.backtest;
  const about = `${b.trades_count} trades, ${dayLabel(b.first_day)} to ${dayLabel(b.last_day)}${b.source_note ? ` · ${b.source_note}` : ""}`;
  if (!cmp.totals || !cmp.days.length) {
    return (
      <div className="space-y-2">
        <p className="break-words text-2xs text-ink-muted">{about}</p>
        <Empty>{cmp.note ?? "No day in common yet."}</Empty>
      </div>
    );
  }
  const t = cmp.totals;
  return (
    <div className="space-y-4">
      <p className="break-words text-2xs text-ink-muted">{about}</p>
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatTile label="Live" value={signedMoney(t.live)} tone={t.live >= 0 ? "profit" : "loss"} hint={`${dayLabel(cmp.overlap?.from)} – ${dayLabel(cmp.overlap?.to)}`} />
        <StatTile label="Backtest" value={signedMoney(t.backtest)} tone={t.backtest >= 0 ? "profit" : "loss"} hint="same days" />
        <StatTile label="Live minus backtest" value={signedMoney(t.difference)} tone={t.difference >= 0 ? "profit" : "loss"} />
        <StatTile label="Same direction" value={`${t.same_direction_days} of ${t.days_both}`} hint="days both traded, both won or both lost" />
      </div>
      <div>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block h-40 w-full" role="img" aria-label="Cumulative live and backtest results">
          <path d={cumulativePath(cmp.days, "backtest_cumulative", W, H)} fill="none" stroke="currentColor" className="text-ink-muted" strokeDasharray="4 3" strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
          <path d={cumulativePath(cmp.days, "live_cumulative", W, H)} fill="none" stroke="currentColor" className="text-brand" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        </svg>
        <div className="mt-1 flex flex-wrap justify-between gap-x-4 gap-y-1 text-2xs text-ink-muted">
          <span>{dayLabel(cmp.days[0].day)}</span>
          <span><span className="text-brand">━</span> live, cumulative · ┄ backtest, cumulative</span>
          <span>{dayLabel(cmp.days[cmp.days.length - 1].day)}</span>
        </div>
      </div>
      <ol className="max-h-72 space-y-0.5 overflow-y-auto text-xs">
        {[...cmp.days].reverse().map((d) => (
          <li key={d.day} className="grid grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] gap-2 border-b border-hairline py-1 last:border-0">
            <span className="text-ink-secondary">{dayLabel(d.day)}</span>
            <span className={`text-right tabular-nums ${pnlClass(d.live)}`}>{d.live == null ? "no trade" : signedMoney(d.live)}</span>
            <span className={`text-right tabular-nums ${pnlClass(d.backtest)}`}>{d.backtest == null ? "no trade" : signedMoney(d.backtest)}</span>
            <span className={`text-right tabular-nums ${pnlClass(d.difference)}`}>{signedMoney(d.difference)}</span>
          </li>
        ))}
      </ol>
      <p className="text-2xs text-ink-muted">
        Columns: day, live, backtest, difference. {t.days_live_only} day(s) traded live only and {t.days_backtest_only} in the backtest only.
        Live figures are Angel&apos;s where reconciled, as on the blotter.
      </p>
    </div>
  );
}

function ImportForm({ onStored }: { onStored: (id: number) => void }) {
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [content, setContent] = useState("");
  const [fileName, setFileName] = useState("");
  const [pv, setPv] = useState<BacktestPreview | null>(null);
  const [checked, setChecked] = useState<string | null>(null);   // the content the preview was for
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const readFile = async (f: File | undefined) => {
    setPv(null);
    if (!f) return;
    const issue = fileProblem(f.size);
    if (issue) {
      setProblem(issue);
      return;
    }
    setProblem(null);
    setFileName(f.name);
    setContent(await f.text());
    if (!name) setName(f.name.replace(/\.(csv|json|txt)$/i, ""));
  };

  const send = async (dryRun: boolean) => {
    const issue = fileProblem(new TextEncoder().encode(content).length);
    if (issue) return setProblem(issue);
    if (!name.trim()) return setProblem("Give the backtest a name.");
    setBusy(true);
    setProblem(null);
    try {
      const r = await apiPost<BacktestPreview>("/backtests", {
        name: name.trim(), source_note: note.trim(), format: detectFormat(fileName, content), content, dry_run: dryRun,
      });
      if (r.stored && r.id != null) return onStored(r.id);
      setPv(r);
      setChecked(content);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "the import failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-4 space-y-3 rounded-md border border-hairline p-4">
      <p className="text-2xs leading-relaxed text-ink-muted">
        One row per trade of your real backtest: <span className="font-mono">date, entry_time, exit_time, entry_price, exit_price, qty, pnl, reason</span>
        {" "}(CSV with a header row, or JSON). The file is checked first; nothing is stored until it has no errors.
      </p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-2xs text-ink-muted">Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80}
            className="mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-xs text-ink" />
        </label>
        <label className="text-2xs text-ink-muted">Where it came from
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="e.g. research harness, May 2021 – Jun 2026"
            className="mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-xs text-ink" />
        </label>
      </div>
      <input type="file" accept=".csv,.json,.txt,text/csv,application/json" aria-label="Backtest file"
        onChange={(e) => void readFile(e.target.files?.[0])} className="block w-full text-xs text-ink-secondary" />
      <textarea value={content} onChange={(e) => { setContent(e.target.value); setFileName(""); }} rows={5}
        placeholder="…or paste the CSV or JSON here" aria-label="Backtest trades"
        className="block w-full rounded-md border border-hairline bg-surface-raised px-2 py-1.5 font-mono text-2xs text-ink" />
      {problem && <p role="alert" className="text-xs text-critical">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => void send(true)} disabled={busy || !content}>Check the file</Button>
        <Button variant="primary" onClick={() => void send(false)} disabled={busy || !pv?.ok || checked !== content || !!pv?.duplicate_of}>
          Import {pv?.ok ? `${pv.valid} trades` : ""}
        </Button>
      </div>
      {pv && <PreviewView pv={pv} />}
    </div>
  );
}

function PreviewView({ pv }: { pv: BacktestPreview }) {
  const s = pv.summary;
  return (
    <div className="space-y-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={pv.ok ? "good" : "critical"}>{pv.ok ? "Ready to import" : `${pv.error_count} error${pv.error_count === 1 ? "" : "s"}`}</Badge>
        <span className="text-ink-secondary">
          {pv.rows} row(s) read as {pv.format.toUpperCase()}; {pv.valid} valid
          {s.trades ? ` · ${s.days} days, ${dayLabel(s.first_day)} to ${dayLabel(s.last_day)} · net ${signedMoney(s.net)}` : ""}
        </span>
      </div>
      {pv.duplicate_of && <p className="text-warning">This file is already imported as &ldquo;{pv.duplicate_of.name}&rdquo;.</p>}
      {pv.errors.length > 0 && (
        <ul className="max-h-48 space-y-0.5 overflow-y-auto text-critical">
          {pv.errors.map((e, i) => <li key={`e${i}`} className="break-words">Row {e.row}: {e.message}</li>)}
          {pv.error_count > pv.errors.length && <li>…and {pv.error_count - pv.errors.length} more</li>}
        </ul>
      )}
      {pv.warnings.length > 0 && (
        <ul className="max-h-36 space-y-0.5 overflow-y-auto text-warning">
          {pv.warnings.map((w, i) => <li key={`w${i}`} className="break-words">Row {w.row}: {w.message}</li>)}
          {pv.warning_count > pv.warnings.length && <li>…and {pv.warning_count - pv.warnings.length} more</li>}
        </ul>
      )}
      {pv.sample.length > 0 && (
        <ol className="space-y-0.5 text-2xs text-ink-secondary">
          {pv.sample.map((t, i) => (
            <li key={`s${i}`} className="break-words tabular-nums">
              {t.date} {t.entry_time}→{t.exit_time} · {t.entry_price}→{t.exit_price} × {t.qty} · <span className={pnlClass(t.pnl)}>{signedMoney(t.pnl)}</span>{t.reason ? ` · ${t.reason}` : ""}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
