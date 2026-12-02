/**
 * The live socket's reconnect schedule, with a visible budget.
 *
 * Retries start a quarter second after a drop and double up to five seconds apart (as before:
 * a restarted server is picked up within 5 s of coming back). Each retry costs a ticket from the
 * dashboard's relay and a handshake with the VM, so they come out of a budget: BUDGET_ATTEMPTS in
 * any BUDGET_WINDOW_MS. With the budget spent (a long outage, or a socket that keeps flapping)
 * retries slow to one every SLOW_RETRY_MS until attempts age out of the window.
 *
 * The data on screen never depends on this: while the socket is down the desk reads directly every
 * POLL_MS (1.5 s, lib/useLive.ts), whatever the budget says, so the feed is no staler than before.
 * The UI shows the next try and the budget used (components/StalenessMonitor.tsx, ReconnectNotice).
 * Pure: the tests import it.
 */

export const FIRST_RETRY_MS = 250;
export const MAX_BACKOFF_MS = 5000;
export const BUDGET_ATTEMPTS = 20;
export const BUDGET_WINDOW_MS = 5 * 60_000;
export const SLOW_RETRY_MS = 30_000;

export interface RetryState {
  /** When the next attempt is due (ms since epoch). */
  nextAt: number;
  /** Attempts in a row since the socket was last open. */
  attempt: number;
  /** Attempts in the current window, against the budget. */
  used: number;
  budget: number;
  exhausted: boolean;
}

export class ReconnectBudget {
  private stamps: number[] = [];
  private streak = 0;
  private readonly budget: number;
  private readonly windowMs: number;

  constructor(budget = BUDGET_ATTEMPTS, windowMs = BUDGET_WINDOW_MS) {
    this.budget = budget;
    this.windowMs = windowMs;
  }

  private prune(now: number): void {
    this.stamps = this.stamps.filter((t) => now - t < this.windowMs);
  }

  /** Schedules one more attempt: returns its delay and the state to show. */
  next(now = Date.now()): { delay: number; state: RetryState } {
    this.prune(now);
    this.streak += 1;
    const exhausted = this.stamps.length >= this.budget;
    const delay = exhausted ? SLOW_RETRY_MS : Math.min(FIRST_RETRY_MS * 2 ** (this.streak - 1), MAX_BACKOFF_MS);
    this.stamps.push(now);
    return {
      delay,
      state: { nextAt: now + delay, attempt: this.streak, used: this.stamps.length, budget: this.budget, exhausted },
    };
  }

  /** The socket opened: the next drop starts again at a quarter second. The window keeps counting. */
  opened(): void {
    this.streak = 0;
  }

  used(now = Date.now()): number {
    this.prune(now);
    return this.stamps.length;
  }
}

/** "next try in 4s · 7 of 20 retries used in 5 min" */
export function retryText(s: RetryState, now: number): string {
  const secs = Math.max(0, Math.ceil((s.nextAt - now) / 1000));
  const when = secs <= 0 ? "trying now" : `next try in ${secs}s`;
  const mins = Math.round(BUDGET_WINDOW_MS / 60_000);
  return `${when} · ${s.used} of ${s.budget} retries used in ${mins} min${s.exhausted ? " — budget spent, retrying every 30s" : ""}`;
}
