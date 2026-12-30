"use client";

import Link from "next/link";

import { Badge, Breakable, Button } from "@/components/ui";
import { duration, istTime, money, signedMoney, pnlClass, qty } from "@/lib/format";
import { maskMoneyText, sensitive } from "@/lib/presentation";
import { useLiveFeed } from "@/lib/LiveContext";
import { accountFigures, dayLabelOf, valueLabel } from "@/lib/account";
import { gateText } from "@/lib/gate";
import { versionName } from "@/lib/programVersion";
import { recordedAt } from "@/lib/recorded";
import { staysDown, stopState } from "@/lib/stopState";
import type { Algo, AlgoLast, AlgoLine, PositionGreeks, Snapshot } from "@/lib/types";

/**
 * One algorithm on the deck.
 *
 * Mode is the loudest thing on the card. Paper and live are one click apart in
 * the control plane, and the only protection against acting on the wrong one is
 * being able to tell them apart without reading carefully.
 */
export function AlgoCard({
  algo,
  snapshot,
  recorded,
  busy,
  onStart,
  onStop,
  onRemove,
  compact = false,
  wide,
}: {
  algo: Algo;
  snapshot?: Snapshot | null;
  /** Shown when there is no live snapshot: the figures it last recorded. */
  recorded?: AlgoLast | null;
  busy?: boolean;
  onStart?: () => void;
  onStop?: () => void;
  /** Takes it off the desk for good (the owner's; the dialog asks first). */
  onRemove?: () => void;
  compact?: boolean;
  /** From which breakpoint the card is wide enough to lay its four figures
   *  out in one line — earlier when it has the row to itself. */
  wide?: "md" | "xl";
}) {
  const running = algo.runtime?.running ?? false;
  const live = running && algo.runtime?.mode === "live";
  const fromRecord = !snapshot && Boolean(recorded);
  // Running, but this run has not reported yet: the record on file is an
  // earlier run's, and its figures — a ₹0.00 among them — are not this one's.
  const starting = running && !snapshot && (!recorded || recorded.pid !== algo.runtime.pid);
  const account = starting ? null : (snapshot?.account ?? recorded?.account ?? null);
  const position = starting ? null : snapshot ? snapshot.position : (recorded?.position ?? null);
  const figures = accountFigures(account, Boolean(position));
  const paper = !starting && (snapshot ? snapshot.engine?.mode : recorded?.mode) === "paper";
  // What it last said, while it starts up and when it stopped because something
  // went wrong. A normal stop ends with the program's own end-of-day printout,
  // whose "equity" and "drawdown from peak" are measured differently from the
  // desk's figures; showing it beside them was the source of contradictions.
  const recent = algo.recent ?? [];
  const failed = recent.some((l) => l.level === "error" || l.level === "critical");
  const lines = !compact && !snapshot && (starting || (!running && failed)) ? recent : [];
  const stop = stopState(algo.runtime, Date.now() / 1000);
  const stoppedClean = !compact && !snapshot && !running && !failed && recent.length > 0 ? recent.at(-1) : null;

  return (
    <article
      className={`flex min-w-0 flex-col rounded-lg border bg-surface transition-colors ${
        live && running
          ? "border-critical/50 shadow-[0_0_0_1px_rgba(248,113,113,0.15)]"
          : "border-hairline"
      }`}
    >
      {/* The badge wraps under the name rather than truncating it to a stub. */}
      <header className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2 border-b border-hairline px-4 py-3">
        <div className="min-w-[10rem] flex-1">
          <div className="flex items-center gap-2">
            <span
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                running ? "live-dot bg-good" : "bg-ink-muted"
              }`}
              aria-hidden="true"
            />
            <Link
              href={`/algos/${algo.id}`}
              className="-my-3 block py-3 text-sm font-semibold text-ink [overflow-wrap:anywhere] hover:text-brand"
            >
              <Breakable text={algo.name} />
            </Link>
          </div>
          {/* Wraps rather than truncates: the name and version are how a card
              is told apart from the next one. */}
          <p className="mt-0.5 text-2xs text-ink-muted [overflow-wrap:anywhere]">
            {algo.kind === "builtin"
              ? "Built-in build"
              : algo.active
                ? `${versionName(algo.active)}, uploaded ${recordedAt(algo.active.created_ts)}`
                : "no code uploaded"}
            {" · "}
            {running ? `pid ${algo.runtime.pid}` : "stopped"}
          </p>
        </div>
        <ModeBadge algo={algo} />
      </header>

      {!compact && (
        <div
          className={`grid grid-cols-2 gap-x-4 gap-y-3 px-4 py-3 ${
            wide === "md" ? "md:grid-cols-4" : wide === "xl" ? "xl:grid-cols-4" : ""
          }`}
        >
          <Figure label={valueLabel(figures, paper)} value={figures.value != null ? money(figures.value) : "—"} />
          <Figure
            label={dayLabelOf(paper)}
            value={figures.trading != null ? signedMoney(figures.trading) : "—"}
            tone={figures.trading != null ? pnlClass(figures.trading) : undefined}
          />
          <Figure
            label="Position"
            value={
              position
                ? `${position.side ?? ""} ${position.strike ?? ""} × ${qty(position.lots ?? 0)}`
                : starting
                  ? "—"
                  : "flat"
            }
          />
          <Figure
            label={position ? "Contract, live" : "Contract price"}
            value={
              position && (position.live_premium ?? position.entry_premium) != null
                ? `₹${(position.live_premium ?? position.entry_premium)!.toFixed(2)}${
                    position.gain_pct != null ? ` (${sensitive(`${position.gain_pct >= 0 ? "+" : ""}${position.gain_pct.toFixed(1)}%`)})` : ""
                  }`
                : "—"
            }
            tone={
              position?.gain_pct != null ? pnlClass(position.gain_pct) : undefined
            }
          />
          {position && <LiveContract position={position} />}
          {starting ? (
            <p className="col-span-full text-2xs text-ink-muted">
              Starting for {duration(algo.runtime.uptime_sec)} — no figures from this run yet
              {recorded ? ` (the last run's are from ${recordedAt(recorded.ts)} IST)` : ""}
            </p>
          ) : fromRecord && recorded && (
            <p className="col-span-full text-2xs text-ink-muted">
              {running ? `As of ${recordedAt(recorded.ts)} IST` : `Last recorded ${recordedAt(recorded.ts)} IST`}
              {/* A booked sale takes the position off the record, so one still here was never booked as sold. */}
              {!running && recorded.position && (
                <span className={recorded.mode === "live" ? "text-critical" : "text-warning"}>
                  {` · it held ${recorded.position.tsym ?? "a position"} when it stopped and no sale is on record${
                    recorded.mode === "live" ? ": check the Angel One app now" : ""
                  }`}
                </span>
              )}
            </p>
          )}
        </div>
      )}

      {stop.note && (
        <p role="status" className="border-t border-hairline px-4 py-2.5 text-2xs text-warning">{stop.note}</p>
      )}
      {lines.length > 0 && <RecentLines lines={lines} starting={starting} />}
      {stoppedClean && (
        <p className="border-t border-hairline px-4 py-2.5 text-2xs text-ink-muted">
          Stopped normally at {istTime(stoppedClean.ts).slice(0, 5)} IST.
        </p>
      )}

      <footer className="mt-auto flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-hairline px-4 py-2.5">
        <span className="min-w-0 text-2xs text-ink-muted">
          {gateText(algo.gate.status, algo.runtime_kind)}
        </span>
        <span className="ml-auto flex shrink-0 items-center gap-2">
          {algo.kind !== "builtin" && onRemove && (
            <button
              type="button"
              onClick={onRemove}
              disabled={busy}
              className="rounded-md px-2 py-1.5 text-2xs uppercase tracking-[0.1em] text-ink-muted transition-colors hover:text-critical disabled:opacity-50 touch:min-h-[36px]"
            >
              Remove
            </button>
          )}
          {algo.kind !== "builtin" && (
            <Link
              href={`/algos?update=${encodeURIComponent(algo.id)}`}
              className="rounded-md px-2 py-1.5 text-2xs uppercase tracking-[0.1em] text-ink-muted transition-colors hover:text-brand touch:min-h-[36px]"
            >
              Update code
            </Link>
          )}
          {running ? (
            <Button variant="danger" onClick={onStop} disabled={busy || stop.waiting}>
              {stop.label}
            </Button>
          ) : (
            <Button variant="default" onClick={onStart} disabled={busy}>
              Start
            </Button>
          )}
        </span>
      </footer>
    </article>
  );
}

/**
 * Which money an algorithm is trading, said the same way on every page.
 *
 * Paper or real money belongs to a run — it is asked at every Start — so a
 * running algorithm shows the mode its process is actually in, and a stopped
 * one shows no mode unless it is armed: then the mode the scheduler will use
 * when it brings it up before the open, which is the one worth knowing.
 */
export function ModeBadge({ algo }: { algo: Pick<Algo, "mode" | "enabled" | "runtime"> }) {
  const { status } = useLiveFeed();
  // Automation is the master switch: with it off, arming starts nothing.
  const automationOff = status?.schedule ? !status.schedule.enabled : false;
  const running = algo.runtime?.running ?? false;
  if (running) {
    // Trading now: the only state that pulses. "Live now" leads, so it can never be
    // mistaken for the armed-for-tomorrow badge below (both used to read "real money").
    const live = algo.runtime?.mode === "live";
    return (
      <span title={live ? "Running now on real money: orders it places go to Angel One" : "Running now on paper: no orders are sent"}>
        <Badge tone={live ? "critical" : "good"} dot glow={live}>
          {live ? "Live now · real money" : "Running · paper"}
        </Badge>
      </span>
    );
  }
  if (staysDown(algo, status?.schedule?.max_restarts_per_session)) {
    return (
      <span title="It ended with an error and is not started again by itself, today or any other day. Look in Angel for an open trade, then press Start.">
        <Badge tone="critical">Ended with an error · press Start</Badge>
      </span>
    );
  }
  if (algo.enabled && automationOff) {
    return (
      <span title="Armed, but automation is switched off on the Controls page, so it will not start itself">
        <Badge tone="warning">Armed · automation off</Badge>
      </span>
    );
  }
  if (algo.enabled) {
    const live = algo.mode === "live";
    return (
      <span title={`Not running now. Armed: starts itself at 09:05 on the next trading day, on ${live ? "real money" : "paper"}`}>
        <Badge tone={live ? "warning" : "neutral"} dashed>
          Armed · {live ? "real money" : "paper"} at 09:05
        </Badge>
      </span>
    );
  }
  return (
    <span title="Stopped. Press Start to run it; you will be asked paper or real money.">
      <Badge tone="neutral">Off</Badge>
    </span>
  );
}

/**
 * An open position's live mark-to-market and Greeks. The card used to show only
 * "Contract price"; the Greeks lived in the option-chain card further down.
 * They are solved on the server from the premium the program itself reads.
 */
function LiveContract({
  position,
}: {
  position: { unrealised: number | null; entry_premium: number | null; greeks?: PositionGreeks | null };
}) {
  const g = position.greeks;
  return (
    <div className="col-span-full grid grid-cols-2 gap-x-4 gap-y-1 rounded-md border border-hairline bg-surface-raised px-3 py-2 text-2xs sm:grid-cols-4">
      <span className="text-ink-muted">
        Mark-to-market{" "}
        <b className={`tabular-nums ${pnlClass(position.unrealised ?? 0)}`}>{signedMoney(position.unrealised)}</b>
      </span>
      <span className="text-ink-muted">
        Paid <b className="tabular-nums text-ink">{position.entry_premium != null ? `₹${position.entry_premium.toFixed(2)}` : "—"}</b>
      </span>
      {g ? (
        <>
          <span className="text-ink-muted">
            IV <b className="tabular-nums text-ink">{g.iv.toFixed(1)}%</b> · Δ <b className="tabular-nums text-ink">{g.delta.toFixed(2)}</b>
          </span>
          <span className="text-ink-muted" title="Theta: premium lost per calendar day; vega: per point of volatility">
            Θ <b className="tabular-nums text-loss">{g.theta_position != null ? `${signedMoney(g.theta_position)}/day` : g.theta.toFixed(2)}</b> · vega{" "}
            <b className="tabular-nums text-ink">{g.vega.toFixed(2)}</b>
          </span>
        </>
      ) : (
        <span className="col-span-2 text-ink-muted">Greeks need a live premium and the index</span>
      )}
    </div>
  );
}

const LINE_TONE: Record<string, string> = {
  error: "text-critical",
  warn: "text-warning",
  ok: "text-good",
};

/** Its own words, as it printed them: the card is where a failed start is
 *  noticed, so the cause is put there rather than only in the journal. */
function RecentLines({ lines, starting }: { lines: AlgoLine[]; starting: boolean }) {
  return (
    <div className="border-t border-hairline px-4 py-2.5">
      <div className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
        {starting ? "What it is doing" : "Its last words today"}
      </div>
      <ol className="mt-1.5 space-y-0.5 font-mono text-2xs leading-snug">
        {lines.map((line, i) => (
          <li key={`${line.ts}-${i}`} className={`[overflow-wrap:anywhere] ${LINE_TONE[line.level] ?? "text-ink-secondary"}`}>
            <span className="text-ink-muted">{istTime(line.ts).slice(0, 5)}</span> {maskMoneyText(line.message)}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-2xs uppercase tracking-[0.12em] text-ink-muted">{label}</div>
      <div className={`truncate text-sm font-semibold tabular-nums ${tone ?? "text-ink"}`}>
        {value}
      </div>
    </div>
  );
}
