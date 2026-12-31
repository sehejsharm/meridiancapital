/**
 * Calls to the control plane over connections that are kept between clicks.
 *
 * A new connection costs a trip more, and the VM an encryption handshake: a page's twelve calls took 110 to 137 ms on
 * new ones and 80 on kept ones (a copy with a 3 ms trip, 31 Dec 2026). So the VM asks for them to be kept for a minute
 * (backend/deploy/Caddyfile) instead of four seconds. A kept one can die without a word: the hosting platform pauses its
 * functions, a network forgets an idle line. What is sent on it then fails with a reset.
 *
 *  - A read is asked again on another one.
 *  - Anything else may have been carried out, so it is never sent twice. Unless something has just been answered, a
 *    question that changes nothing (/health) finds a live connection first, and the action goes out on that one.
 *
 * Pure: the tests import it and use real sockets.
 */

/** As long as a connection is kept without being asked to: an action runs no more risk than it did before. */
const JUST_NOW_MS = 4_000;
/** An action waits this long for that question at most, then goes out anyway and says itself what is wrong. */
const HEALTH_MS = 1_500;
/** Each try uses up one dead connection. Two are the rule, three when more are left over than calls are out. */
const TRIES = 6;

let answeredAt = 0;

/** The connection ended before an answer began. Not: the server is down, or did not answer in time. */
export function connectionDied(error: unknown): boolean {
  const code = (error as { cause?: { code?: unknown } } | null | undefined)?.cause?.code;
  return code === "ECONNRESET" || code === "EPIPE" || code === "UND_ERR_SOCKET";
}

async function readAgain(url: string | URL, init: RequestInit): Promise<Response> {
  for (let left = TRIES - 1; ; left--) {
    try {
      return await fetch(url, init);
    } catch (error) {
      if (left <= 0 || !connectionDied(error) || init.signal?.aborted) throw error;
    }
  }
}

/**
 * Nobody can choose the connection a call goes out on: it takes the first that is free, and a new one if none is. The one
 * that has answered this is free again a turn of the event loop later, and every one before it has been asked as well.
 */
async function findLive(url: string): Promise<void> {
  try {
    const res = await readAgain(new URL("/health", url), { cache: "no-store", signal: AbortSignal.timeout(HEALTH_MS) });
    await res.arrayBuffer();
    await new Promise((resolve) => setImmediate(resolve));
  } catch { /* the action goes out all the same, and says what is wrong */ }
}

export async function steadyFetch(url: string, init: RequestInit = {}, now: () => number = Date.now): Promise<Response> {
  const read = (init.method ?? "GET") === "GET";
  if (!read && now() - answeredAt > JUST_NOW_MS) await findLive(url);
  const response = await (read ? readAgain(url, init) : fetch(url, init));
  answeredAt = now();
  return response;
}
