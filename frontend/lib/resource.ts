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
  /**
   * The data on screen is the last answer kept from an earlier visit to this page (SWR-style:
   * shown at once on a route change, read again straight away). True until that read answers.
   */
  revalidating?: boolean;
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
  return { ...prev, error: errorText(err), loading: false, revalidating: false };
}

// ── the last answer per key, across route changes (stale-while-revalidate) ──

/** A kept answer older than this is not shown at all: the page starts from a skeleton instead. */
export const KEEP_MS = 5 * 60_000;

export interface Kept {
  data: unknown;
  at: number;
}

/**
 * The state a page starts in: the last answer for this same key, if one is young enough, flagged
 * as revalidating (the page reads again at once); otherwise loading. Never another key's answer.
 */
export function startState<T>(kept: Kept | undefined, now: number, keepMs = KEEP_MS): ResourceState<T> {
  if (!kept || now - kept.at > keepMs || now < kept.at) return initialResource<T>();
  return { data: kept.data as T, error: null, loading: false, at: kept.at, revalidating: true };
}

/** The kept answers, by key. Cleared on sign-out (lib/client-api.ts). Bounded. */
export class AnswerStore {
  private map = new Map<string, Kept>();
  private max: number;
  constructor(max = 100) {
    this.max = max;
  }
  get(key: string): Kept | undefined {
    return this.map.get(key);
  }
  set(key: string, data: unknown, at: number): void {
    this.map.delete(key);
    this.map.set(key, { data, at });
    while (this.map.size > this.max) this.map.delete(this.map.keys().next().value as string);
  }
  clear(): void {
    this.map.clear();
  }
  get size(): number {
    return this.map.size;
  }
}

export const keptAnswers = new AnswerStore();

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
