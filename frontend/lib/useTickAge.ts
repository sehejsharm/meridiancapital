"use client";

import { useEffect, useRef, useState } from "react";

/** Beyond this the feed is treated as stale and the desk says so loudly. The
 *  server sends at least one message every second (a heartbeat when nothing
 *  else changes), so 3.5s is three missed beats — not a phone network's jitter. */
export const STALE_MS = 3500;
/** While the socket is down and the desk reads directly every POLL_MS (1.5 s, see
 *  useLive.ts), a reading is due every 1.5 s plus the round trip; three missed
 *  readings is the same alarm as three missed heartbeats. */
export const POLL_STALE_MS = 5000;
/** The stale limit for the transport in use. */
export function staleLimit(connection: string): number {
  return connection === "polling" ? POLL_STALE_MS : STALE_MS;
}
/** Beyond this it is dead. */
export const DEAD_MS = 15_000;
/** How often the age is re-read. */
export const TICK_MS = 500;

export type Freshness = "fresh" | "stale" | "dead";

/**
 * How long since the last update landed.
 *
 * A trading dashboard that quietly stops updating is more dangerous than one
 * that is visibly broken: the numbers still look plausible, so you act on a
 * price that stopped being true a minute ago. This ticks on its own rather than
 * on incoming data, because the whole point is to notice the absence of data.
 */
export function useTickAge(lastUpdate: number | null, staleMs: number = STALE_MS): {
  ageMs: number | null;
  state: Freshness;
} {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    // Twice a second: a stalled feed is flagged within 3.5-4.0 s. At four times a
    // second this was the page's main steady cost (a re-layout of the age label
    // every 250 ms, on every page, all day).
    const t = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(t);
  }, []);

  return tickAge(lastUpdate, staleMs, now);
}

/** The age and freshness of the last update at `now`. */
export function tickAge(lastUpdate: number | null, staleMs: number, now: number): {
  ageMs: number | null;
  state: Freshness;
} {
  if (lastUpdate === null) return { ageMs: null, state: "dead" };

  const ageMs = Math.max(0, now - lastUpdate);
  const state: Freshness =
    ageMs > DEAD_MS ? "dead" : ageMs > staleMs ? "stale" : "fresh";
  return { ageMs, state };
}

/**
 * Re-renders as time passes, but only when `keyAt(now)` changes: for a view that
 * depends on the clock without showing the clock ticking (a label, a banner that
 * is hidden while the feed is fresh). Each of these used to redraw twice a second
 * whatever it showed; now it redraws when what it shows changes. Same 500 ms
 * resolution as useTickAge.
 */
export function useRetick(keyAt: (now: number) => string): void {
  const latest = useRef(keyAt);
  useEffect(() => {
    latest.current = keyAt;
  });
  const [, setKey] = useState("");
  useEffect(() => {
    const t = setInterval(() => setKey(latest.current(Date.now())), TICK_MS);
    return () => clearInterval(t);
  }, []);
}
