import type { Algo } from "@/lib/types";

/**
 * A stop that is under way.
 *
 * On Stop a program cancels its stop at the exchange, sells what it holds and exits, which can take a minute
 * on a slow day. The card went on saying "Stop" meanwhile, which invited a second press. The server now joins
 * a second press to the first; the card says what is happening so nobody needs one.
 *
 * The server gives up waiting after 165 s (150 s to sell, 15 s after SIGTERM). After that the button works
 * again, so a program that is stuck is never out of reach.
 */
export const STOP_WAIT_SEC = 170;

export interface StopState {
  label: string;
  /** Pressing now would only wait for the stop that is already under way. */
  waiting: boolean;
  note: string | null;
}

/** Armed, but it ended with an error, and the server starts none again by itself (`restartsADay` 0). */
export function staysDown(algo: Pick<Algo, "enabled" | "runtime">, restartsADay: number | undefined): boolean {
  return algo.enabled && !algo.runtime?.running && !!algo.runtime?.last_exit_code && restartsADay === 0;
}

/** What a stop, a flatten or an emergency stop answers. */
export interface StopAnswer {
  detail?: string;
  /** The contract that was held and has no sale on record. */
  open_trade?: string | null;
}

/**
 * Stopped is not the same as sold. Every answer used to be shown as good news, "sold on its way out" included,
 * whether or not a sale had been booked. This is the text to show as a problem when none was, else null.
 */
export function noSale(answer: unknown): string | null {
  const a = answer as StopAnswer | null | undefined;
  if (!a || typeof a !== "object" || !a.open_trade) return null;
  return a.detail || `Stopped, but no sale of ${a.open_trade} is on record: check the Angel One app now.`;
}

export function stopState(runtime: Algo["runtime"] | null | undefined, nowSec: number): StopState {
  const stopping = runtime?.running ? runtime.stopping : null;
  if (!stopping) return { label: "Stop", waiting: false, note: null };
  const since = Math.max(0, Math.round(nowSec - stopping.since));
  if (since <= STOP_WAIT_SEC) {
    return {
      label: "Stopping…",
      waiting: true,
      note: `Stopping for ${since}s: it sells anything it holds, then exits. Pressing again does not speed it up.`,
    };
  }
  return {
    label: "Stop",
    waiting: false,
    note: `Told to stop ${Math.round(since / 60)} min ago and still running. If it holds a trade, check the Angel One app now.`,
  };
}
