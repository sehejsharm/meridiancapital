"use client";

import Link from "next/link";
import { useCallback, useState } from "react";

import { alertsChanged } from "@/components/AlertBadge";
import { ErrorState } from "@/components/Async";
import { Badge, Card, Empty, Skeleton } from "@/components/ui";
import { SOURCES, sourceLabel, type AlertItem, type AlertList, type AlertSource } from "@/lib/alerts";
import { apiGet, apiPost } from "@/lib/client-api";
import { istClock } from "@/lib/premarket";
import { errorText, resourceView } from "@/lib/resource";
import { useResource } from "@/lib/useResource";

type State = "open" | "acked" | "all";

const SELECT =
  "rounded-md border border-hairline bg-surface-raised px-2.5 py-2 text-xs text-ink outline-none focus:border-brand";

function stamp(ts: string): string {
  return `${ts.slice(0, 10)} ${ts.slice(11, 16)}`;
}

/**
 * The alert centre: crashes, the server and backups, the journal's errors and the after-close
 * reconciliation, in one list. Acknowledging records who saw it, when, and a note. It is a note
 * only: no kill switch is silenced and nothing about trading changes.
 */
export default function AlertsPage() {
  const [state, setState] = useState<State>("open");
  const [source, setSource] = useState<AlertSource | "">("");
  const [level, setLevel] = useState<"" | "critical" | "warn">("");
  const [days, setDays] = useState(7);
  const q = new URLSearchParams({ state, days: String(days) });
  if (source) q.set("source", source);
  if (level) q.set("level", level);
  const path = `/alerts?${q.toString()}`;
  const load = useCallback(() => apiGet<AlertList>(path), [path]);
  const res = useResource(path, load, { pollMs: 60_000 });
  const view = resourceView(res, (d) => d.alerts.length === 0);
  const counts = res.data?.counts;

  return (
    <div className="space-y-5">
      <Card
        title="Alert centre"
        subtitle="Every alert the desk raised, newest first. Acknowledging one records that you saw it; it never halts, resumes or silences anything."
        action={counts ? <Badge tone={counts.open ? "warning" : "good"}>{counts.open} open</Badge> : undefined}
      >
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <label className="flex min-w-0 flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Show</span>
            <select value={state} onChange={(e) => setState(e.target.value as State)} className={SELECT}>
              <option value="open">Not acknowledged</option>
              <option value="acked">Acknowledged</option>
              <option value="all">All</option>
            </select>
          </label>
          <label className="flex min-w-0 flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">From</span>
            <select value={source} onChange={(e) => setSource(e.target.value as AlertSource | "")} className={SELECT}>
              <option value="">Every source</option>
              {SOURCES.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                  {counts?.by_source[s.id] ? ` (${counts.by_source[s.id]})` : ""}
                </option>
              ))}
            </select>
          </label>
          <label className="flex min-w-0 flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Level</span>
            <select value={level} onChange={(e) => setLevel(e.target.value as "" | "critical" | "warn")} className={SELECT}>
              <option value="">Critical and warnings</option>
              <option value="critical">Critical</option>
              <option value="warn">Warnings</option>
            </select>
          </label>
          <label className="flex min-w-0 flex-col gap-1">
            <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Period</span>
            <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={SELECT}>
              <option value={1}>Today</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
            </select>
          </label>
        </div>
        <ul className="mt-4 space-y-1 text-2xs text-ink-muted">
          {SOURCES.map((s) => (
            <li key={s.id}>
              <span className="text-ink-secondary">{s.label}</span>: {s.hint}
            </li>
          ))}
        </ul>
      </Card>

      <Card title={state === "acked" ? "Acknowledged" : state === "all" ? "All alerts" : "Not acknowledged"}>
        {view === "loading" ? (
          <Skeleton rows={6} />
        ) : view === "error" ? (
          <ErrorState what="the alerts" error={res.error} onRetry={res.reload} />
        ) : view === "empty" ? (
          <Empty>{state === "open" ? "Nothing waiting: every alert in this period has been seen." : "No alert matches these filters."}</Empty>
        ) : (
          <ul className="divide-y divide-hairline">
            {res.data?.alerts.map((a) => (
              <AlertRow key={a.key} alert={a} onAcked={() => { res.reload(); alertsChanged(); }} />
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function AlertRow({ alert, onAcked }: { alert: AlertItem; onAcked: () => void }) {
  const [noting, setNoting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ack = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiPost("/alerts/ack", { key: alert.key, note });
      onAcked();
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={alert.level === "critical" ? "critical" : "warning"}>{alert.level === "critical" ? "Critical" : "Warning"}</Badge>
            <span className="text-2xs uppercase tracking-[0.1em] text-ink-muted">{sourceLabel(alert.source)}</span>
            <span className="text-2xs tabular-nums text-ink-muted">{stamp(alert.ts)}</span>
            {alert.reopened && <span className="text-2xs text-warning">happened again since it was acknowledged</span>}
          </div>
          <p className="mt-1 break-words text-xs text-ink">{alert.title}</p>
          {alert.detail && <p className="mt-0.5 text-2xs text-ink-muted">{alert.detail}</p>}
          {alert.ack && (
            <p className="mt-1 text-2xs text-good">
              ✓ Acknowledged{alert.ack.by ? ` by ${alert.ack.by}` : ""}
              {alert.ack.ts ? ` at ${istClock(alert.ack.ts)} IST on ${new Date(alert.ack.ts * 1000 + 5.5 * 3600 * 1000).toISOString().slice(0, 10)}` : ""}
              {alert.ack.note ? ` — ${alert.ack.note}` : ""}
            </p>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {alert.link && (
            <Link href={alert.link} className="text-2xs text-brand underline underline-offset-2">
              Open
            </Link>
          )}
          {!alert.ack && !noting && (
            <button
              type="button"
              onClick={() => setNoting(true)}
              className="rounded-md border border-hairline px-3 py-1.5 text-2xs font-semibold uppercase tracking-[0.1em] text-ink-secondary hover:border-brand/50 hover:text-ink touch:min-h-[44px]"
            >
              Acknowledge
            </button>
          )}
        </div>
      </div>
      {noting && (
        <form
          className="mt-2 flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void ack();
          }}
        >
          <input
            autoFocus
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={500}
            aria-label="Note (optional)"
            placeholder="Note (optional): what you checked"
            className="min-w-0 flex-1 rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
          />
          <button type="submit" disabled={busy} className="rounded-md border border-brand/60 px-3 py-2 text-2xs font-semibold uppercase tracking-[0.1em] text-brand disabled:opacity-40">
            {busy ? "Saving…" : "Acknowledge"}
          </button>
          <button type="button" onClick={() => setNoting(false)} className="px-2 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted hover:text-ink">
            Cancel
          </button>
          {error && <p role="alert" className="basis-full text-2xs text-critical">{error}</p>}
        </form>
      )}
    </li>
  );
}
