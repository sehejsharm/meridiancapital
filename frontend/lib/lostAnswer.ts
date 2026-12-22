/**
 * A change that was sent and got no answer: the connection broke, or the server restarted while it was at it. It may
 * have been done. The page used to say "control plane unreachable", "Bad Gateway" or "Failed to fetch", which reads
 * as "it was not", and money entered a second time counts twice. Pure: the tests import it.
 */

/** No answer reached this browser (a failed fetch), or a relay on the way says none reached it (502, 504). */
export function answerWasLost(status: number): boolean {
  return status === 502 || status === 504;
}

// Pressed twice these do the same as once: a second Stop waits for the first one (backend: app/supervisor.py).
const SAFE_AGAIN = /^\/api\/proxy\/(control\/(nuke|halt|engine\/stop)|algos\/[^/]+\/stop)$/;

const UNKNOWN = "No answer came back from the server, so this may or may not have been done.";

export function lostAnswerText(path: string): string {
  return SAFE_AGAIN.test(path)
    ? `${UNKNOWN} It is safe to press it again. If a trade is open, watch it in the Angel One app.`
    : `${UNKNOWN} Reload the page and look before you do it again.`;
}
