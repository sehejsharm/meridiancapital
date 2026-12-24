"use client";

import { useCallback, useEffect, useState } from "react";

import { DevicesCard } from "@/components/DevicesCard";
import { EmergencyStop } from "@/components/EmergencyStop";
import { RunModeDialog } from "@/components/RunModeDialog";
import { ExitSettingsCard } from "@/components/ExitSettingsCard";
import { ErrorState } from "@/components/Async";
import { Badge, Button, Card, Empty, Field, Pending, Skeleton } from "@/components/ui";
import { apiDelete, apiGet, apiPost } from "@/lib/client-api";
import { BUILTIN_ID, appliesTo, controlTargets, defaultTarget } from "@/lib/controlTargets";
import { istDateTime } from "@/lib/format";
import { errorText } from "@/lib/resource";
import { calendarDay, yearWithoutList } from "@/lib/holidays";
import { useLiveFeed } from "@/lib/LiveContext";
import { noSale } from "@/lib/stopState";
import type { Holiday, SpecialSession } from "@/lib/types";

type Notice = { tone: "good" | "critical"; text: string } | null;

export default function ControlsPage() {
  const { snapshot, status, refresh } = useLiveFeed();
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const run = useCallback(
    async (key: string, action: () => Promise<{ detail?: string }>, success: string) => {
      setBusy(key);
      setNotice(null);
      try {
        const result = await action();
        const unsold = noSale(result);
        setNotice({ tone: unsold ? "critical" : "good", text: unsold ?? (result.detail || success) });
        refresh();
      } catch (e) {
        setNotice({ tone: "critical", text: e instanceof Error ? e.message : "request failed" });
      } finally {
        setBusy(null);
      }
    },
    [refresh],
  );

  const running = status?.engine.running ?? false;
  const live = running && status?.engine.mode === "live";
  const schedule = status?.schedule;
  const missingYear = yearWithoutList(schedule);
  // The desk's snapshot can be a program's, or the last one recorded after
  // everything stopped. This page acts on the built-in engine, so it reads
  // only the built-in's live snapshot.
  const own = running && snapshot?.engine.pid === status?.engine.pid ? snapshot : null;
  const hasPosition = Boolean(own?.position);
  // A position held by a standalone program: this box cannot exit it, and
  // "the book is empty" beside a live trade would read as nothing at risk.
  const heldElsewhere =
    !own && snapshot?.position
      ? `${snapshot.engine.banner ?? "A running program"} holds ${snapshot.position.side} ${snapshot.position.strike}`
      : null;
  // Starting asks paper or real money here too, exactly as the deck does.
  const [asking, setAsking] = useState(false);
  // Which engine the in-session controls act on. It opens on the one trading
  // real money; the operator can pick another, and the card says which.
  const targets = controlTargets(status?.fleet?.algos);
  const [picked, setPicked] = useState<string | null>(null);
  const targetId = picked && targets.some((t) => t.algoId === picked) ? picked : defaultTarget(targets);
  const target = targets.find((t) => t.algoId === targetId);
  const isProgram = target?.kind === "uploaded";
  // A program's own position, from the desk's snapshot when it is that program's.
  const programSnap = isProgram && snapshot && target?.pid != null && snapshot.engine.pid === target.pid ? snapshot : null;
  const [resuming, setResuming] = useState(false);

  return (
    <div className="space-y-5">
      <RunModeDialog
        name="the built-in engine"
        open={asking}
        busy={busy !== null}
        onPick={(mode) => {
          setAsking(false);
          void run(
            "start",
            () => apiPost(`/algos/${BUILTIN_ID}/start`, { mode }),
            mode === "live" ? "started on real money" : "started on paper",
          );
        }}
        onCancel={() => setAsking(false)}
      />
      <RunModeDialog
        name={target?.name ?? "this program"}
        open={resuming}
        busy={busy !== null}
        onPick={(mode) => {
          setResuming(false);
          const id = target?.algoId;
          if (!id) return;
          void run(
            "resume",
            () => apiPost(`/algos/${id}/start`, { mode }),
            mode === "live" ? "started again on real money" : "started again on paper",
          );
        }}
        onCancel={() => setResuming(false)}
      />
      {notice && (
        <div
          role="status"
          className={`rounded-lg border px-4 py-3 text-xs ${
            notice.tone === "good"
              ? "border-good/40 bg-good/10 text-good"
              : "border-critical/40 bg-critical/10 text-critical"
          }`}
        >
          {notice.text}
        </div>
      )}

      <EmergencyStop onDone={refresh} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 2xl:grid-cols-3">
        {!status?.builtin_retired && (
        <Card
            title="Built-in engine"
            subtitle="Ganesh Kavach 50K. Uploaded algorithms are started from the deck."
            action={
              !status ? (
                <Pending width="4.5rem" />
              ) : (
                <Badge tone={live ? "critical" : running ? "good" : "neutral"} dot={running}>
                  {live ? "Real money" : running ? "Paper" : "Stopped"}
                </Badge>
              )
            }
          >
            <dl className="divide-y divide-hairline">
              <Field
                label="Trading"
                value={
                  !status
                    ? <Pending width="8rem" />
                    : !running
                    ? "Off — you pick paper or real money when you start it"
                    : live
                      ? "Real money — orders go to Angel One"
                      : "Paper — simulated, no orders"
                }
                mono={false}
              />
              <Field label="Process id" value={status?.engine.pid ?? "—"} />
              <Field
                label="Stopped by operator"
                value={!schedule ? <Pending /> : schedule.manual_override ? "Yes — automation will not restart it" : "No"}
              />
              <Field label="Restarts this session" value={!status ? <Pending /> : (status.engine.restarts_this_session ?? 0)} />
              {status?.engine.last_stop_reason && (
                <Field label="Last stop" value={status.engine.last_stop_reason} mono={false} />
              )}
            </dl>
  
            {status?.engine.last_output?.length ? (
              <div className="mt-4">
                <p className="text-2xs uppercase tracking-wide text-ink-muted">
                  What the engine said before it died
                </p>
                <pre className="mt-1.5 max-h-40 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-surface-raised p-2.5 text-2xs leading-relaxed text-warning">
                  {status.engine.last_output.join("\n")}
                </pre>
              </div>
            ) : null}
  
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                variant="primary"
                disabled={running || busy !== null}
                onClick={() => setAsking(true)}
              >
                {busy === "start" ? "Starting…" : "Start"}
              </Button>
              <Button
                disabled={!running || busy !== null}
                onClick={() =>
                  void run(
                    "stop",
                    () => apiPost("/control/engine/stop", { reason: "operator stop" }),
                    "engine stopped",
                  )
                }
              >
                {busy === "stop" ? "Stopping…" : "Stop"}
              </Button>
              <Button
                disabled={!running || busy !== null}
                onClick={() =>
                  void run("restart", () => apiPost("/control/engine/restart"), "engine restarted")
                }
              >
                Restart
              </Button>
            </div>
            {hasPosition && (
              <p className="mt-3 text-2xs text-warning">
                A position is open. Stopping is refused until it is flat — flatten it first, or square
                off in the Angel One app.
              </p>
            )}
          </Card>
        )}

        <Card
          title="Automation"
          subtitle="Master switch. When armed, every algorithm you have started comes up at 09:05 and stops at 15:25 IST on NSE trading days; when disarmed, nothing starts itself. On a special session (Muhurat trading) nothing starts itself: what you start runs until 5 minutes before its close."
          action={
            !schedule ? (
              <Pending width="4.5rem" />
            ) : (
              <Badge tone={schedule.enabled ? "good" : "warning"}>
                {schedule.enabled ? "Armed" : "Disarmed"}
              </Badge>
            )
          }
        >
          <dl className="divide-y divide-hairline">
            <Field
              label="Today is a trading day"
              value={
                !schedule
                  ? <Pending />
                  : schedule.is_trading_day
                    ? "Yes"
                    : schedule.closures?.today
                      ? `No — ${schedule.closures.today.label}`
                      : "No"
              }
            />
            <Field label="Inside session window" value={!schedule ? <Pending /> : schedule.in_session_window || schedule.in_special_window ? "Yes" : "No"} />
            {schedule?.special_today && (
              <Field
                label="Special session today"
                value={`${schedule.special_today.label} ${schedule.special_today.open}–${schedule.special_today.close} · start from ${schedule.special_today.runs_from}, stops ${schedule.special_today.stops_at}`}
                mono={false}
              />
            )}
            <Field
              label="Next transition"
              value={
                schedule?.next.at
                  ? `${schedule.next.action} at ${istDateTime(schedule.next.at)}`
                  : "nothing scheduled"
              }
            />
            <Field label="Last check" value={istDateTime(schedule?.last_tick)} />
            <Field label="Decision" value={schedule?.last_decision ?? "—"} mono={false} />
          </dl>

          <div className="mt-4 flex gap-2">
            <Button
              variant={schedule?.enabled ? "default" : "primary"}
              disabled={busy !== null || !schedule}
              onClick={() =>
                void run(
                  "schedule",
                  () => apiPost("/control/schedule", { enabled: !schedule?.enabled }),
                  schedule?.enabled ? "automation disarmed" : "automation armed",
                )
              }
            >
              {schedule?.enabled ? "Disarm automation" : "Arm automation"}
            </Button>
          </div>

          {missingYear !== null && (
            <p className="mt-3 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-2xs text-warning">
              NSE&apos;s holidays for {missingYear} are not loaded. On one of them every armed algorithm would start
              on a closed market. NSE publishes each year&apos;s list in December and it arrives with a server update;
              until then, add the days in the NSE holiday calendar below.
            </p>
          )}
        </Card>

        <Card title="In-session risk" subtitle={appliesTo(target)}>
          {targets.length > 1 && (
            <div className="mb-3 flex flex-wrap gap-1" role="radiogroup" aria-label="Engine these controls act on">
              {targets.map((t) => (
                <button
                  key={t.algoId}
                  type="button"
                  role="radio"
                  aria-checked={t.algoId === targetId}
                  onClick={() => setPicked(t.algoId)}
                  className={`rounded-md border px-2.5 py-1 text-2xs font-medium touch:min-h-[36px] ${
                    t.algoId === targetId ? "border-brand/60 bg-brand-dim text-brand" : "border-hairline text-ink-muted hover:text-ink"
                  }`}
                >
                  {t.name}
                  {t.running && <span className={`ml-1.5 ${t.mode === "live" ? "text-critical" : "text-good"}`}>●</span>}
                </button>
              ))}
            </div>
          )}

          {!isProgram ? (
            <dl className="divide-y divide-hairline">
              <Field label="Entries halted" value={own ? (own.guards.halted ? "Yes" : "No") : "—"} />
              <Field label="Weekly kill active" value={own ? (own.guards.week_halted ? "Yes" : "No") : "—"} />
              <Field label="Open position" value={own ? (own.position?.tsym ?? "flat") : "—"} />
            </dl>
          ) : (
            <dl className="divide-y divide-hairline">
              <Field label="Running" value={target?.running ? (target.mode === "live" ? "Yes — real money" : "Yes — paper") : "No"} />
              {target?.controlFile && <Field label="Entries halted" value={target.entriesHalted ? "Yes" : "No"} />}
              <Field label="Open position" value={programSnap ? (programSnap.position?.tsym ?? "flat") : "—"} />
              <Field label="Weekly kill" value="kept by the program itself" mono={false} />
            </dl>
          )}

          <div className="mt-4 space-y-2">
            <ControlRow
              label="Halt new entries"
              does={target?.halt ?? ""}
              disabled={!target?.running || busy !== null}
              onClick={() =>
                void run(
                  "halt",
                  () => apiPost("/control/halt", { algo_id: target?.algoId }),
                  "no new entries will be taken",
                )
              }
            />
            <ControlRow
              label="Resume"
              does={target?.resume ?? ""}
              disabled={busy !== null || !target?.resumes}
              onClick={() =>
                target?.resumes === "start"
                  ? setResuming(true)
                  : void run("resume", () => apiPost("/control/resume", { algo_id: target?.algoId }), "entries allowed again")
              }
            />
            <ControlRow
              label="Clear weekly kill"
              does={target?.clearWeek ?? "Not available for an uploaded program: it keeps its weekly kill in its own state."}
              disabled={!target?.clearWeek || !target?.running || busy !== null}
              onClick={() => void run("resume-week", () => apiPost("/control/resume", { week: true, algo_id: target?.algoId }), "weekly kill cleared")}
            />
          </div>

          <FlattenControl
            running={Boolean(target?.running)}
            hasPosition={isProgram ? true : hasPosition}
            heldElsewhere={isProgram ? null : heldElsewhere}
            busy={busy}
            onRun={run}
            algoId={target?.algoId}
            program={isProgram}
            does={target?.flatten ?? ""}
          />
        </Card>
      </div>

      {isProgram && target?.algoId && <ExitSettingsCard algoId={target.algoId} name={target.name} />}

      <SpecialSessions onNotice={setNotice} today={schedule?.now_ist?.slice(0, 10)} onChange={refresh} />
      <HolidayCalendar onNotice={setNotice} today={schedule?.now_ist?.slice(0, 10)} />
      <DevicesCard />
    </div>
  );
}

function ControlRow({ label, does, disabled, onClick }: { label: string; does: string; disabled: boolean; onClick: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <Button disabled={disabled} onClick={onClick}>
        {label}
      </Button>
      <span className="min-w-0 flex-1 text-2xs leading-relaxed text-ink-muted">{does}</span>
    </div>
  );
}

function FlattenControl({
  running,
  hasPosition,
  heldElsewhere,
  busy,
  onRun,
  algoId,
  program,
  does,
}: {
  running: boolean;
  hasPosition: boolean;
  heldElsewhere: string | null;
  busy: string | null;
  onRun: (k: string, a: () => Promise<{ detail?: string }>, s: string) => Promise<void>;
  algoId: string | undefined;
  /** An uploaded program: flatten stops it (it sells on its way out). */
  program: boolean;
  does: string;
}) {
  const [confirm, setConfirm] = useState("");

  return (
    <div className="mt-5 rounded-md border border-critical/40 bg-critical/5 p-3">
      <div className="text-2xs font-semibold uppercase tracking-[0.14em] text-critical">
        Emergency flatten
      </div>
      <p className="mt-1 text-2xs text-ink-secondary">
        {does} Type{" "}
        <code className="rounded bg-surface-raised px-1 py-0.5 text-critical">FLATTEN</code> to
        confirm.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        <input
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          placeholder="FLATTEN"
          aria-label="Type FLATTEN to confirm"
          disabled={!running || !hasPosition}
          className="min-w-0 flex-1 rounded-md border border-hairline bg-surface-raised px-3 py-2 text-sm tracking-[0.1em] text-ink outline-none placeholder:text-ink-muted focus:border-critical disabled:opacity-40"
        />
        <Button
          variant="danger"
          disabled={confirm !== "FLATTEN" || !running || !hasPosition || busy !== null}
          onClick={() =>
            void onRun(
              "flatten",
              () => apiPost("/control/flatten", { confirm, algo_id: algoId }),
              program ? "stopped; check the blotter for the sale" : "exit order queued",
            ).then(() => setConfirm(""))
          }
        >
          {busy === "flatten" ? "Sending…" : "Flatten now"}
        </Button>
        {program && (
          <Button
            variant="danger"
            disabled={confirm !== "FLATTEN" || !running || busy !== null}
            onClick={() =>
              void onRun(
                "sell-now",
                () => apiPost("/control/sell-now", { confirm, algo_id: algoId }),
                "told to sell now; it keeps running",
              ).then(() => setConfirm(""))
            }
          >
            {busy === "sell-now" ? "Sending…" : "Sell now, keep running"}
          </Button>
        )}
      </div>
      {program && (
        <p className="mt-2 text-2xs text-ink-muted">
          Sell now, keep running: the program sells the open trade through its own exit and stays up (programs from
          v13, which read the desk&apos;s control file; older versions are refused and need Flatten). With v13, Halt
          also works while a trade is open: no new entries, the open trade is still managed.
        </p>
      )}
      {!hasPosition &&
        (heldElsewhere ? (
          <p className="mt-2 text-2xs text-warning">
            {heldElsewhere}. This box acts on the built-in engine only: Stop everything, at the top of this page,
            exits that position too.
          </p>
        ) : (
          <p className="mt-2 text-2xs text-ink-muted">Nothing to flatten — the book is empty.</p>
        ))}
    </div>
  );
}

type Specials = { sessions: SpecialSession[]; lead_min: number; stop_before_min: number };

/**
 * Sessions NSE holds outside its calendar (Muhurat trading). On such a day
 * nothing starts on its own; what the operator starts runs from the lead time
 * before the open until a few minutes before the close. Published closing
 * times can differ, so each session can be corrected here.
 */
function SpecialSessions({ onNotice, today, onChange }: { onNotice: (n: Notice) => void; today?: string; onChange: () => void }) {
  const [data, setData] = useState<Specials | null>(null);
  const [edit, setEdit] = useState<SpecialSession | null>(null);
  const [busy, setBusy] = useState(false);
  // A failed read used to stand in as "None ahead": an empty calendar the desk had not read.
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoadError(null);
    apiGet<Specials>("/control/special-sessions")
      .then(setData)
      .catch((e: unknown) => setLoadError(errorText(e)));
  }, []);
  useEffect(() => load(), [load]);

  const save = async (s: SpecialSession) => {
    setBusy(true);
    try {
      setData(await apiPost<Specials>("/control/special-sessions", s));
      setEdit(null);
      onNotice({ tone: "good", text: `${s.label} on ${calendarDay(s.day, true)} set to ${s.open}–${s.close} IST` });
      onChange();
    } catch (e) {
      onNotice({ tone: "critical", text: e instanceof Error ? e.message : "could not save" });
    } finally {
      setBusy(false);
    }
  };
  const remove = async (s: SpecialSession) => {
    try {
      setData(await apiDelete<Specials>(`/control/special-sessions/${s.day}`));
      onNotice({ tone: "good", text: `${s.label} removed from the calendar` });
      onChange();
    } catch (e) {
      onNotice({ tone: "critical", text: e instanceof Error ? e.message : "could not remove" });
    }
  };

  const now = today ?? "";
  const sessions = (data?.sessions ?? []).filter((s) => s.day >= now);
  const input = "mt-1 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-sm text-ink outline-none focus:border-brand";

  return (
    <Card
      title="Special sessions"
      subtitle={
        data
          ? `Muhurat trading and other sessions outside the calendar. Nothing starts on its own: start what you want traded from ${data.lead_min} minutes before the open; it runs until ${data.stop_before_min} minutes before the close.`
          : "Muhurat trading and other sessions outside the calendar."
      }
    >
      {!data && loadError ? (
        <ErrorState what="the special sessions" error={loadError} onRetry={load} />
      ) : !data ? (
        <Skeleton rows={3} />
      ) : (
        <ul className="space-y-2">
          {sessions.length === 0 && <li className="text-xs text-ink-muted">None ahead.</li>}
          {sessions.map((s) =>
            edit?.day === s.day ? (
              <li key={s.day} className="rounded-md border border-brand/50 px-3 py-3">
                <p className="text-xs font-medium text-ink">{calendarDay(s.day, true)}</p>
                <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <label className="col-span-2 text-2xs uppercase tracking-[0.12em] text-ink-muted">
                    Name
                    <input value={edit.label} onChange={(e) => setEdit({ ...edit, label: e.target.value })} className={input} />
                  </label>
                  <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
                    Opens
                    <input type="time" value={edit.open} onChange={(e) => setEdit({ ...edit, open: e.target.value })} className={input} />
                  </label>
                  <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
                    Closes
                    <input type="time" value={edit.close} onChange={(e) => setEdit({ ...edit, close: e.target.value })} className={input} />
                  </label>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="primary" disabled={busy} onClick={() => void save(edit)}>Save</Button>
                  <Button variant="ghost" onClick={() => setEdit(null)}>Cancel</Button>
                </div>
              </li>
            ) : (
              <li
                key={s.day}
                className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 ${s.day === now ? "border-brand/60 bg-brand-dim" : "border-hairline"}`}
              >
                <span className="min-w-0 text-xs">
                  <span className="block font-medium text-ink">
                    {s.label}
                    {s.day === now && <span className="ml-2 text-2xs uppercase tracking-[0.1em] text-brand">today</span>}
                  </span>
                  <span className="block tabular-nums text-ink-muted">
                    {calendarDay(s.day, true)} · {s.open}–{s.close} IST
                  </span>
                </span>
                <span className="flex gap-1">
                  <Button variant="ghost" onClick={() => setEdit({ ...s })}>Edit</Button>
                  <Button variant="ghost" onClick={() => void remove(s)}>Remove</Button>
                </span>
              </li>
            ),
          )}
        </ul>
      )}
      <p className="mt-3 text-2xs text-ink-muted">
        NSE announces each special session&apos;s times in a circular; if they change or sources disagree, set the
        earlier close here so nothing is left running past it.
      </p>
    </Card>
  );
}

interface Calendar {
  holidays: Holiday[];
  published_years?: number[];
}

function HolidayCalendar({ onNotice, today }: { onNotice: (n: Notice) => void; today?: string }) {
  const [holidays, setHolidays] = useState<Holiday[] | null>(null);
  const [years, setYears] = useState<number[]>([]);
  const [day, setDay] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [showPast, setShowPast] = useState(false);

  const take = (data: Calendar) => {
    setHolidays(data.holidays);
    setYears(data.published_years ?? []);
  };

  // A failed read used to leave "Loading the calendar…" on screen for good.
  const [loadError, setLoadError] = useState<string | null>(null);
  const load = useCallback(async () => {
    setLoadError(null);
    try {
      take(await apiGet<Calendar>("/control/holidays"));
    } catch (e) {
      setLoadError(errorText(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const add = async () => {
    if (!day) return;
    setBusy(true);
    try {
      take(await apiPost<Calendar>("/control/holidays", { day, label }));
      setDay("");
      setLabel("");
      onNotice({ tone: "good", text: `${calendarDay(day, true)} added to the holiday calendar` });
    } catch (e) {
      onNotice({ tone: "critical", text: e instanceof Error ? e.message : "could not add" });
    } finally {
      setBusy(false);
    }
  };

  const remove = async (h: Holiday) => {
    const what = `${calendarDay(h.day, true)}${h.label ? ` (${h.label})` : ""}`;
    if (!window.confirm(`Remove ${what}? Armed algorithms would start that day.`)) return;
    try {
      take(await apiDelete<Calendar>(`/control/holidays/${h.day}`));
      onNotice({ tone: "good", text: `${what} removed — that day now trades` });
    } catch (e) {
      onNotice({ tone: "critical", text: e instanceof Error ? e.message : "could not remove" });
    }
  };

  const now = today ?? new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
  const all = holidays ?? [];
  const upcoming = all.filter((h) => h.day >= now);
  const past = all.filter((h) => h.day < now);
  const next = upcoming.find((h) => h.day > now) ?? null;
  const shown = showPast ? all : upcoming;
  const published = years.length ? years.join(", ") : null;

  return (
    <Card
      title="NSE holiday calendar"
      subtitle={
        published
          ? `NSE's published list for ${published}, loaded automatically. The scheduler keeps every algorithm off on these days.`
          : "Days the scheduler keeps every algorithm off."
      }
      action={
        holidays === null ? undefined : (
          <Badge tone={upcoming.length ? "good" : "neutral"}>
            {upcoming.length} ahead{past.length ? ` · ${past.length} past` : ""}
          </Badge>
        )
      }
    >
      {next && (
        <p className="mb-3 text-xs text-ink-secondary">
          Next closure{" "}
          <span className="font-semibold text-ink">{calendarDay(next.day, true)}</span>
          {next.label ? ` — ${next.label}` : ""}
        </p>
      )}

      {holidays === null && loadError ? (
        <ErrorState what="the holiday calendar" error={loadError} onRetry={() => void load()} />
      ) : holidays === null ? (
        <Skeleton rows={4} />
      ) : shown.length === 0 ? (
        <Empty>
          {all.length
            ? "No closures left this year."
            : "No holidays loaded — the server predates the built-in NSE list. Update it and they load themselves."}
        </Empty>
      ) : (
        <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((h) => {
            const isToday = h.day === now;
            const isPast = h.day < now;
            return (
              <li
                key={h.day}
                className={`flex min-w-0 items-center justify-between gap-3 rounded-md border px-3 py-2 ${
                  isToday ? "border-warning/60 bg-warning/10" : "border-hairline"
                } ${isPast ? "opacity-55" : ""}`}
              >
                <span className="min-w-0 text-xs">
                  <span className="block tabular-nums font-medium text-ink">
                    {calendarDay(h.day, true)}
                    {isToday && <span className="ml-2 text-2xs uppercase tracking-[0.1em] text-warning">today</span>}
                  </span>
                  <span className="block text-ink-muted">
                    {h.label || "Exchange holiday"}
                    {h.source && h.source !== "NSE" && " · added by you"}
                  </span>
                </span>
                <button
                  type="button"
                  onClick={() => void remove(h)}
                  aria-label={`Remove ${h.day}`}
                  className="-my-2 shrink-0 px-1 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted transition-colors hover:text-critical touch:-my-3 touch:py-3"
                >
                  Remove
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {past.length > 0 && (
        <button
          type="button"
          onClick={() => setShowPast((v) => !v)}
          className="mt-1 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted transition-colors hover:text-ink touch:py-3"
        >
          {showPast ? "Hide past closures" : `Show ${past.length} past closure${past.length === 1 ? "" : "s"}`}
        </button>
      )}

      <details className="mt-4 rounded-md border border-hairline px-3 py-2">
        <summary className="cursor-pointer text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Add a closure NSE announces at short notice
        </summary>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="w-full min-w-0 text-2xs uppercase tracking-[0.12em] text-ink-muted sm:w-auto sm:flex-1">
            Date
            <input
              type="date"
              value={day}
              onChange={(e) => setDay(e.target.value)}
              className="mt-1 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-sm text-ink outline-none focus:border-brand"
            />
          </label>
          <label className="w-full min-w-0 text-2xs uppercase tracking-[0.12em] text-ink-muted sm:w-auto sm:flex-[2]">
            Reason
            <input
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="e.g. Election in Maharashtra"
              className="mt-1 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-sm text-ink outline-none placeholder:text-ink-muted focus:border-brand"
            />
          </label>
          <Button variant="primary" onClick={() => void add()} disabled={!day || busy}>
            Add
          </Button>
        </div>
      </details>
    </Card>
  );
}
