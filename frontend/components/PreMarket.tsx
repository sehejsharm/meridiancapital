"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Badge, Card, Empty, Skeleton } from "@/components/ui";
import { apiGet, apiPost } from "@/lib/client-api";
import { dayLabel } from "@/lib/format";
import { addDays, checklistLine, dayKind, istClock, istDay, type CheckItem, type Checklist, type PlanDay, type Week } from "@/lib/premarket";
import { errorText } from "@/lib/resource";

const HINT_TONE = { ok: "text-good", warn: "text-warning", info: "text-ink-muted" } as const;

/**
 * The pre-market checklist: what the operator ticks before 09:15 IST, kept per day with who
 * ticked it. Beside each item, what the desk can already see. Read-only with respect to
 * trading: nothing here starts, stops or configures a program.
 */
export function PreMarketChecklist({ day }: { day?: string }) {
  const [data, setData] = useState<Checklist | null>(null);
  const [error, setError] = useState<string | null>(null);
  const q = day ? `?day=${day}` : "";

  useEffect(() => {
    setData(null);
    apiGet<Checklist>(`/premarket${q}`)
      .then(setData)
      .catch((e) => setError(e instanceof Error && e.message === "Not Found" ? "The server does not keep the checklist yet." : errorText(e)));
  }, [q]);

  const tick = async (item: CheckItem, checked: boolean, note: string) => {
    if (!data) return;
    setError(null);
    try {
      setData(await apiPost<Checklist>("/premarket/tick", { day: data.day, item: item.id, checked, note }));
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <Card
      title={`Pre-market checklist · ${data ? dayLabel(data.day) : "today"}`}
      subtitle="Tick each before 09:15 IST. A record of who checked what; it never starts, stops or changes a program."
      action={data ? <Badge tone={data.done === data.total ? "good" : data.before_open ? "warning" : "neutral"}>{data.done}/{data.total}</Badge> : undefined}
    >
      {error && <p role="alert" className="mb-3 text-2xs text-critical">{error}</p>}
      {!data ? (
        error ? null : <Skeleton rows={6} />
      ) : (
        <>
          <p className="mb-3 text-xs text-ink-secondary">{checklistLine(data)}</p>
          <ul className="divide-y divide-hairline">
            {data.items.map((i) => (
              <CheckRow key={i.id} item={i} editable={data.editable} onTick={tick} />
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

function CheckRow({ item, editable, onTick }: {
  item: CheckItem;
  editable: boolean;
  onTick: (i: CheckItem, checked: boolean, note: string) => Promise<void>;
}) {
  const [note, setNote] = useState(item.note);
  const [busy, setBusy] = useState(false);
  useEffect(() => setNote(item.note), [item.note]);
  const id = `pm-${item.id}`;
  const run = async (checked: boolean) => {
    setBusy(true);
    await onTick(item, checked, note);
    setBusy(false);
  };
  return (
    <li className="py-2.5">
      <div className="flex items-start gap-3">
        <input
          id={id}
          type="checkbox"
          checked={item.checked}
          disabled={!editable || busy}
          onChange={(e) => void run(e.target.checked)}
          className="mt-0.5 h-4 w-4 shrink-0 accent-[color:var(--brand)] touch:h-5 touch:w-5"
        />
        <div className="min-w-0 flex-1">
          <label htmlFor={id} className="text-xs font-medium text-ink">
            {item.label}
          </label>
          <p className="text-2xs text-ink-muted">{item.help}</p>
          {item.hint && <p className={`mt-0.5 text-2xs ${HINT_TONE[item.hint.tone]}`}>Desk sees: {item.hint.text}</p>}
          {item.checked && item.by && (
            <p className={`mt-0.5 text-2xs ${item.late ? "text-warning" : "text-ink-muted"}`}>
              ✓ {item.by} at {istClock(item.ts)} IST{item.late ? " (after the open)" : ""}
            </p>
          )}
          {(item.id === "margin" || note || item.note) && (
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              onBlur={() => {
                if (note !== item.note && editable) void run(item.checked);
              }}
              readOnly={!editable}
              maxLength={500}
              aria-label={`Note for ${item.label}`}
              placeholder={item.id === "margin" ? "Margin available, as Angel shows it" : "Note"}
              className="mt-1.5 w-full rounded-md border border-hairline bg-surface-raised px-2.5 py-1.5 text-xs text-ink outline-none focus:border-brand"
            />
          )}
        </div>
      </div>
    </li>
  );
}

const KIND = {
  special: { label: "Special session", cls: "border-brand/50 text-brand" },
  holiday: { label: "NSE holiday", cls: "border-critical/40 text-critical" },
  weekend: { label: "Weekend", cls: "border-hairline text-ink-muted" },
  expiry: { label: "Weekly expiry", cls: "border-warning/50 text-warning" },
  session: { label: "Session", cls: "border-hairline text-ink-secondary" },
} as const;

/** The coming week: sessions, NSE holidays, special sessions, weekly expiries, and a note per day. */
export function WeekAhead() {
  const [start, setStart] = useState(istDay());
  const [week, setWeek] = useState<Week | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    apiGet<Week>(`/planner/week?start=${start}&days=7`)
      .then(setWeek)
      .catch((e) => setError(e instanceof Error && e.message === "Not Found" ? "The server does not keep the planner yet." : errorText(e)));
  }, [start]);
  useEffect(load, [load]);

  return (
    <Card
      title="Week ahead"
      subtitle="From the desk's calendar: NSE holidays, special sessions and weekly expiries (moved back a day when Tuesday is a holiday)."
      action={
        <div className="flex gap-1">
          <button type="button" onClick={() => setStart(addDays(start, -7))} aria-label="Previous week" className="rounded-md border border-hairline px-2 py-1 text-2xs text-ink-secondary hover:text-ink">←</button>
          <button type="button" onClick={() => setStart(istDay())} className="whitespace-nowrap rounded-md border border-hairline px-2 py-1 text-2xs uppercase tracking-[0.1em] text-ink-secondary hover:text-ink">Today</button>
          <button type="button" onClick={() => setStart(addDays(start, 7))} aria-label="Next week" className="rounded-md border border-hairline px-2 py-1 text-2xs text-ink-secondary hover:text-ink">→</button>
        </div>
      }
    >
      {error && <p role="alert" className="mb-3 text-2xs text-critical">{error}</p>}
      {!week ? (
        error ? <Empty>{error}</Empty> : <Skeleton rows={7} />
      ) : (
        <ol data-e2e="calendar" className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-7">
          {week.days.map((d) => (
            <PlanDayCard key={d.day} d={d} onSaved={load} />
          ))}
        </ol>
      )}
    </Card>
  );
}

function PlanDayCard({ d, onSaved }: { d: PlanDay; onSaved: () => void }) {
  const [note, setNote] = useState(d.note?.text ?? "");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setNote(d.note?.text ?? ""), [d.note?.text]);
  const kind = KIND[dayKind(d)];
  const past = d.day < istDay();
  const save = async () => {
    if (note === (d.note?.text ?? "")) return;
    setError(null);
    try {
      await apiPost("/planner/notes", { day: d.day, note });
      onSaved();
    } catch (e) {
      setError(errorText(e));
    }
  };
  return (
    <li className={`flex min-w-0 flex-col gap-1.5 rounded-md border p-2.5 ${d.today ? "border-brand/60" : "border-hairline"}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-ink">{d.weekday.slice(0, 3)} {d.day.slice(8)}</span>
        {d.today && <span className="text-2xs uppercase tracking-[0.1em] text-brand">Today</span>}
      </div>
      <span className={`self-start rounded-full border px-2 py-px text-[10px] ${kind.cls}`}>{kind.label}</span>
      {d.holiday && <span className="text-2xs text-ink-secondary">{d.holiday}</span>}
      {d.special && <span className="text-2xs text-ink-secondary">{d.special.label} {d.special.open}–{d.special.close} IST</span>}
      {d.expiry && dayKind(d) !== "expiry" && <span className="text-2xs text-warning">Weekly expiry</span>}
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        onBlur={() => void save()}
        readOnly={past}
        rows={2}
        maxLength={500}
        aria-label={`Note for ${d.weekday} ${d.day}`}
        placeholder={past ? "" : "Note"}
        className="w-full rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-2xs text-ink outline-none focus:border-brand"
      />
      {d.note && <span className="text-[10px] text-ink-muted">by {d.note.by}</span>}
      {error && <span role="alert" className="text-[10px] text-critical">{error}</span>}
    </li>
  );
}

/** On the deck: the checklist's state in one line, and the way to it. */
export function PreMarketSummary() {
  const [data, setData] = useState<Checklist | null>(null);
  useEffect(() => {
    apiGet<Checklist>("/premarket")
      .then(setData)
      .catch(() => setData(null));
  }, []);
  // Nothing to say on a day without a session, or once all is ticked and the market has opened.
  if (!data || data.trading_day === false || (data.done === data.total && !data.before_open)) return null;
  return (
    <Link
      href="/plan"
      data-e2e="calendar"
      className={`block rounded-md border px-4 py-2.5 text-xs ${
        data.done === data.total ? "border-good/40 text-good" : data.before_open ? "border-warning/50 text-warning" : "border-hairline text-ink-secondary"
      }`}
    >
      Pre-market checklist: {checklistLine(data)} →
    </Link>
  );
}
