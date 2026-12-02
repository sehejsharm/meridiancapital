/**
 * What a page knows about one thing it reads from the server, and what it may say about it.
 *
 * A desk page must never state a conclusion it has not read: "No trades recorded yet" while the request is
 * still in flight, or "Loading…" left on screen for good after the request failed. Four states, and the
 * empty one only after a successful answer that was empty:
 *
 *   loading — nothing read yet: a skeleton
 *   error   — the read failed and nothing good is held: the reason and a Retry
 *   empty   — read, and there is nothing: the page's own empty text
 *   ready   — read, with data (a later failed refresh keeps it on screen, flagged as stale)
 *
 * Pure: the hook (lib/useResource.ts) and the component (components/Async.tsx) are thin over this.
 */

export interface ResourceState<T> {
  data: T | undefined;
  error: string | null;
  /** True until the first answer (success or failure) arrives, and again after a key change. */
  loading: boolean;
  /** When data was last read successfully (ms since epoch), or null. */
  at: number | null;
}

export type ResourceView = "loading" | "error" | "empty" | "ready";

export function initialResource<T>(): ResourceState<T> {
  return { data: undefined, error: null, loading: true, at: null };
}

export function resolved<T>(_prev: ResourceState<T>, data: T, now: number): ResourceState<T> {
  return { data, error: null, loading: false, at: now };
}

/** A failed read. Data already held stays (a refresh that failed is not a reason to blank the page). */
export function rejected<T>(prev: ResourceState<T>, err: unknown): ResourceState<T> {
  return { ...prev, error: errorText(err), loading: false };
}

export function errorText(err: unknown): string {
  if (err instanceof Error && err.message) return err.message;
  if (typeof err === "string" && err) return err;
  return "could not read this from the server";
}

/** An answer with nothing in it: an empty list, an empty object, null. Numbers and booleans are data. */
export function isEmptyValue(v: unknown): boolean {
  if (v === null || v === undefined) return true;
  if (Array.isArray(v)) return v.length === 0;
  if (typeof v === "object") return Object.keys(v as object).length === 0;
  if (typeof v === "string") return v.trim() === "";
  return false;
}

export function resourceView<T>(s: ResourceState<T>, isEmpty: (d: T) => boolean = isEmptyValue): ResourceView {
  if (s.data === undefined) {
    if (s.error) return "error";
    return "loading";
  }
  return isEmpty(s.data) ? "empty" : "ready";
}

/** A refresh failed while older data is still on screen: say so, quietly. */
export function isStale<T>(s: ResourceState<T>): boolean {
  return s.data !== undefined && s.error !== null;
}
