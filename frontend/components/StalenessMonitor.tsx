"use client";

import { retryText } from "@/lib/reconnectBudget";
import type { ConnectionState } from "@/lib/useLive";
import { staleLimit, tickAge, useRetick, useTickAge } from "@/lib/useTickAge";
import { useLiveClock, useLiveFeed } from "@/lib/LiveContext";

/** The bar's state and its age label at `now`, or null while there is nothing to say. */
function alarm(connection: ConnectionState, lastUpdate: number | null, settlingUntil: number, now: number) {
  const { ageMs, state } = tickAge(lastUpdate, staleLimit(connection), now);
  if (state === "fresh") return null;
  // Opening the app, or coming back to it, takes a moment to reconnect; the
  // alarm is for a feed that has stopped, not one that is starting.
  if (now < settlingUntil && connection !== "live") return null;
  return { state, seconds: ageMs === null ? null : (ageMs / 1000).toFixed(1) };
}

/**
 * Says out loud when the feed stops arriving.
 *
 * Silence is the failure this catches. Everything on the deck still renders a
 * plausible number after the socket dies, so the danger is acting on a price
 * that stopped being true — the bar appears the moment the gap passes 3.5s.
 * While the feed is fresh it draws nothing and no longer redraws on the tick.
 */
export function StalenessMonitor() {
  const { connection } = useLiveFeed();
  const { lastUpdate, settlingUntil } = useLiveClock();
  useRetick((now) => JSON.stringify(alarm(connection, lastUpdate, settlingUntil, now)));
  const shown = alarm(connection, lastUpdate, settlingUntil, Date.now());
  if (!shown) return null;
  const { state, seconds } = shown;
  const limit = staleLimit(connection);

  return (
    <div
      role="alert"
      aria-live="assertive"
      className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-4 py-2.5 text-xs ${
        state === "dead"
          ? "border-critical bg-critical/15 text-critical stale-pulse"
          : "border-warning/50 bg-warning/10 text-warning"
      }`}
    >
      <span className="font-semibold uppercase tracking-[0.12em]">
        {state === "dead" ? "Feed dead" : "Feed stale"}
      </span>
      <span className="tabular-nums">
        {seconds === null
          ? "nothing has arrived yet"
          : `no update for ${seconds}s (threshold ${(limit / 1000).toFixed(1)}s)`}
      </span>
      <span className="ml-auto text-2xs opacity-80">
        {connection === "live"
          ? "socket open but silent"
          : connection === "polling"
            ? "polling fallback"
            : `connection ${connection}`}
      </span>
    </div>
  );
}

/** Compact form for the header — a dot that turns red and pulses. */
export function StalenessDot() {
  const { connection } = useLiveFeed();
  const { lastUpdate, settlingUntil } = useLiveClock();
  const { ageMs, state: raw } = useTickAge(lastUpdate, staleLimit(connection));
  const settling = Date.now() < settlingUntil && connection !== "live";
  const state = settling && raw !== "fresh" ? "fresh" : raw;
  const seconds = ageMs === null || settling ? "" : `${(ageMs / 1000).toFixed(1)}s`;

  return (
    <span className="inline-flex items-center gap-1.5" title={`Last update ${seconds} ago`}>
      <span
        aria-hidden="true"
        className={`h-1.5 w-1.5 rounded-full ${
          state === "fresh"
            ? "bg-good"
            : state === "stale"
              ? "bg-warning stale-pulse"
              : "bg-critical stale-pulse"
        }`}
      />
      <span
        className={`text-2xs tabular-nums ${
          state === "fresh" ? "text-ink-muted" : "text-critical"
        }`}
      >
        {seconds}
      </span>
    </span>
  );
}

/**
 * While the live socket is down: "Reconnecting — next try in 4s · 7 of 20 retries used in 5 min".
 *
 * The figures on screen keep coming from direct reads every 1.5 s meanwhile (StalenessMonitor
 * shouts if those stop too); this line says what the socket is doing and how much of its retry
 * budget is spent (lib/reconnectBudget.ts). Silent while the socket is open, and during the few
 * seconds a fresh open or a return to the app may take.
 */
export function ReconnectNotice() {
  const { connection } = useLiveFeed();
  const { retry, settlingUntil } = useLiveClock();
  const text = (now: number) =>
    !retry || connection === "live" || now < settlingUntil ? "" : retryText(retry, now);
  useRetick(text);
  const shown = text(Date.now());
  if (!shown) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className={`mx-auto max-w-[2200px] px-4 pt-3 text-2xs tabular-nums sm:px-6 xl:px-8 ${
        retry?.exhausted ? "text-warning" : "text-ink-muted"
      }`}
    >
      <span className="font-semibold uppercase tracking-[0.12em]">Reconnecting</span> — {shown}
      {connection === "polling" ? " · figures still updating by direct reads" : ""}
    </div>
  );
}
