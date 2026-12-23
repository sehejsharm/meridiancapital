"use client";

/** Browser-side calls. Everything goes through the Next relay, never direct. */

import { csrfHeaders } from "./csrfClient";
import { EtagCache } from "./etagCache";
import { keptAnswers } from "./resource";
import { signInUrl } from "./returnPath";
import { InFlight } from "./inflight";
import { answerWasLost, lostAnswerText } from "./lostAnswer";
import { forgetLastFigures } from "./phone";
import { REQUEST_ID_HEADER, withReference } from "./requestId";
import { storePresenting } from "./presentation";
import { isStepUp, requestStepUp } from "./stepUp";
import { NoAnswer, answerWithin, readLimitMs } from "./timeLimits";

export class ClientApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// Last answer per GET URL with its ETag: an unchanged poll costs a 304 and returns the same object.
const answers = new EtagCache();
// One GET per URL in flight: two panels reading the same endpoint at once share one request (lib/inflight.ts).
const reads = new InFlight();

function noAnswer(error: unknown): never {
  throw error instanceof NoAnswer ? new ClientApiError(504, error.message) : error;
}

async function request<T>(path: string, init?: RequestInit, steppedUp = false): Promise<T> {
  const isGet = !init?.method || init.method === "GET";
  const etag = isGet ? answers.etag(path) : undefined;
  const given = init?.headers as Record<string, string> | undefined;
  // A change carries this session's CSRF token (lib/csrf.ts); a read carries its ETag.
  const headers = isGet ? (etag ? { ...given, "If-None-Match": etag } : given) : { ...given, ...csrfHeaders() };
  const ask = (signal?: AbortSignal) =>
    fetch(path, { cache: "no-store", ...init, ...(headers ? { headers } : {}), ...(signal ? { signal } : {}) });
  // A change is never given up: it may have been done, and its answer says so. When none comes, that is said.
  const res = await (isGet
    ? answerWithin(readLimitMs(path), ask).catch(noAnswer)
    : ask().catch(() => { throw new ClientApiError(504, lostAnswerText(path)); }));
  if (res.status === 304 && isGet) {
    // Read the (empty) body so the request completes instead of showing as cancelled.
    await res.arrayBuffer().catch(() => undefined);
    if (answers.has(path)) return answers.data(path) as T;
    // The kept copy went (signed out, or dropped as oldest) while the poll was out: ask again
    // without a tag. It cannot loop: with nothing kept no tag is sent, and the server only
    // answers 304 to a tag.
    return request<T>(path, init);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const parsed = (await res.json()) as { detail?: string };
      if (parsed.detail) detail = parsed.detail;
    } catch {
      /* non-JSON error body */
    }
    if (!isGet && answerWasLost(res.status)) detail = lostAnswerText(path);
    // The session ended (30 minutes, or idle): sign in again and come back to this page.
    if (res.status === 401) window.location.href = signInUrl("desk", here());
    // Code, real money and risk settings want the owner's password within five minutes:
    // ask for it, then make the same call once more (lib/stepUp.ts).
    if (!steppedUp && isStepUp(res.status, detail) && (await requestStepUp())) {
      return request<T>(path, init, true);
    }
    throw new ClientApiError(res.status, withReference(detail, res.status, res.headers.get(REQUEST_ID_HEADER)));
  }
  const data = (await res.json()) as T;
  if (isGet) answers.keep(path, res.headers.get("etag"), data);
  return data;
}

/**
 * Builds the relay URL for a control-plane path.
 *
 * The relay re-adds the control plane's own /api prefix, so a caller writing
 * the endpoint out in full — "/api/news" rather than "/news" — would reach
 * /api/api/news and get a 404 that reads on the deck as an outage. Both
 * spellings resolve to the same endpoint so that mistake cannot ship silently.
 */
function relayUrl(path: string): string {
  return `/api/proxy${path.replace(/^\/api(?=\/)/, "")}`;
}

export function apiGet<T>(path: string): Promise<T> {
  const url = relayUrl(path);
  return reads.run(url, () => request<T>(url));
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(relayUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
}

/** Renames and labels (operators, algorithms): the control plane takes PATCH for a partial change. */
export function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(relayUrl(path), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
}

/** A body is optional: the control center's deletions and voids carry their reason in it. */
export function apiDelete<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(relayUrl(path), body === undefined ? { method: "DELETE" }
    : { method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

/** Renews the desk's session within its 30-minute cap ("Stay signed in"). */
export async function renewSession(): Promise<boolean> {
  try {
    return (await fetch("/api/session", { method: "PUT" })).ok;
  } catch {
    return false;
  }
}

/** This page, as a path with its query (what a sign-in may return to: lib/returnPath.ts). */
function here(): string {
  return `${window.location.pathname}${window.location.search}`;
}

/**
 * Ends the session. `returnHere` (a session that ran out, or a tab that was away) sends the sign-in
 * page back to this page afterwards; a deliberate "Sign out" does not, and takes the figures kept for the
 * offline page with it.
 */
export async function signOut(opts: { returnHere?: boolean } = {}): Promise<void> {
  const target = opts.returnHere ? signInUrl("desk", here()) : "/login";
  answers.clear();
  keptAnswers.clear();
  // Leaving presentation mode takes the password: signing out and in again is one way to give it.
  storePresenting(false);
  await fetch("/api/session", { method: "DELETE" });
  if (!opts.returnHere) forgetLastFigures();       // after the answer: the live feed saved them until now
  window.location.href = target;
}
