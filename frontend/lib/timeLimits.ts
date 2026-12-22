/**
 * How long each side waits for an answer: the relay for the control plane, the browser for the relay.
 *
 * Pure, and imports nothing: the relays, the browser's calls and the tests share it.
 */

// Reads that are asked for once, not polled, and can take a while on the small VM the first
// time (a year of research paths, a year's report, the tax year): two minutes, like downloads.
const SLOW_READS = new Set(["research", "reports", "tax", "tearsheet", "replay", "reliability", "logs", "fund"]);

/**
 * How long the relay waits for the control plane. Polled reads should fail fast and let the
 * next poll try again. Downloads (log CSVs, PDF reports) and the slow reads get two minutes.
 * Actions are never cut short here: a stop can take 150 s of grace while a program sells what
 * it holds, and cutting one off would not undo it on the server, only lose its answer. They get
 * as long as the hosting platform allows.
 */
export function relayLimitMs(method: string, segments: string[]): number {
  if (method !== "GET") return 290_000;
  const last = segments[segments.length - 1] ?? "";
  if (/\.(csv|pdf|zip)$/i.test(last) || SLOW_READS.has(segments[0] ?? "") || last === "diff" || last === "shadow") {
    return 120_000;
  }
  return 30_000;
}

/** How long the browser waits for a read to begin to be answered: the relay's own limit and ten seconds. */
export function readLimitMs(path: string): number {
  const segments = path.split("?")[0].split("/").filter(Boolean);
  const own = segments[0] === "api" ? segments.slice(segments[1] === "proxy" ? 2 : 1) : segments;
  return relayLimitMs("GET", own) + 10_000;
}

/** Nothing came back in time. Its message is for the reader. */
export class NoAnswer extends Error {}

/**
 * A read, given up when no answer has begun within `ms`.
 *
 * The relay always answers within its own limit, but the line between it and this device can die without a word: a
 * phone that changed networks, a laptop that slept. Every later read of the same address is handed the one that is
 * out (lib/inflight.ts), so one left hanging froze that panel for as long as the browser cares to wait, which is
 * minutes. Only the wait for the answer to begin is limited: a long one takes as long as the line needs.
 */
export async function answerWithin(ms: number, ask: (signal: AbortSignal) => Promise<Response>): Promise<Response> {
  const giveUp = new AbortController();
  const timer = setTimeout(() => giveUp.abort(), ms);
  try {
    return await ask(giveUp.signal);
  } catch (error) {
    if (giveUp.signal.aborted) throw new NoAnswer(`no answer within ${Math.round(ms / 1000)} s; check this device's connection`);
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
