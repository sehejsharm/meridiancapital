/**
 * Panels that prefer what the live socket already pushes over polling for it.
 *
 * The socket pushes the snapshot, the status and every new journal line (backend/app/hub.py). A
 * panel that polled an endpoint whose answer only changes when such a line arrives (the trade list
 * after a fill, the journal after a new line) now re-reads when the line arrives, throttled, and
 * keeps a slower poll only as a backstop while the socket is live. When the socket is down it polls
 * exactly as often as before. Pure: the tests import it.
 */

/** The newest event id that matches, or null: a key that changes when such a line is pushed. */
export function newestId<E extends { id: number }>(events: readonly E[], match: (e: E) => boolean = () => true): number | null {
  let best: number | null = null;
  for (const e of events) if (match(e) && (best === null || e.id > best)) best = e.id;
  return best;
}

/** A line that means the trade list has changed: an entry, an exit, a recorded trade or a fill. */
export function isTradeEvent(e: { type?: string | null; message?: string }): boolean {
  const t = e.type ?? "";
  return t.startsWith("trade.") || t === "order.filled";
}

/** How often to poll as a backstop: four times slower while the socket pushes, unchanged otherwise. */
export function backstopMs(connection: string, baseMs: number): number {
  return connection === "live" ? baseMs * 4 : baseMs;
}

/** How long to wait before re-reading after a push, so a burst of lines costs one read per `gapMs`. */
export function throttleDelay(lastFire: number, now: number, gapMs: number): number {
  return Math.max(0, lastFire + gapMs - now);
}
