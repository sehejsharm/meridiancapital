"use client";

/**
 * The control center's data hooks. Reads go through the relay (lib/client-api.ts), are
 * normalised by lib/fund.ts, keep their last good answer when a poll fails, and say so when
 * the VM has no fund books at all (it predates them) instead of failing.
 *
 * Writes are the owner's: client-api asks for the password when the control plane answers
 * 403 "verify password" and repeats the call once (lib/stepUp.ts), exactly as on the
 * Algorithms page.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ClientApiError, apiGet } from "@/lib/client-api";
import { isBooksMissing } from "@/lib/fund";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { singleFlight } from "@/lib/singleFlight";
import { clearDraft, loadDraft, saveDraft, withoutSecrets } from "@/lib/sessionPolicy";

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  /** The server has no /api/fund routes: show the "update the VM" state. */
  missing: boolean;
  loading: boolean;
  updatedAt: number | null;
  reload: () => Promise<void>;
}

export function booksMissing(e: unknown): boolean {
  return e instanceof ClientApiError && isBooksMissing(e.status, e.message);
}

/** What went wrong, in words for the owner. */
export function fundError(e: unknown, what = "this"): string {
  if (e instanceof ClientApiError) {
    if (booksMissing(e)) return "This server does not have the fund books yet — update the VM (git pull, then install.sh).";
    if (e.status === 403) return e.message === "owner only" ? "Only the owner can do this." : e.message;
    if (e.status === 422) return `The server could not accept ${what}: ${e.message}`;
    return e.message;
  }
  return e instanceof Error ? e.message : `could not do ${what}`;
}

/**
 * One fund-books read, optionally polled while the page is visible. `read` turns the raw
 * answer into the page's shape; pass a module-level function so it stays the same object.
 */
export function useFundData<T>(path: string | null, read: (raw: unknown) => T, pollMs = 0): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);
  const [loading, setLoading] = useState(Boolean(path));
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const readRef = useRef(read);
  readRef.current = read;
  const current = useRef(path);
  current.current = path;

  const tick = useMemo(
    () =>
      singleFlight(async () => {
        if (!path) return;
        try {
          const raw = await apiGet<unknown>(path);
          if (current.current !== path) return;
          setData(readRef.current(raw));
          setError(null);
          setMissing(false);
          setUpdatedAt(Date.now());
        } catch (e) {
          if (current.current !== path) return;
          if (booksMissing(e)) setMissing(true);
          else setError(fundError(e, "the books"));
        } finally {
          if (current.current === path) setLoading(false);
        }
      }),
    [path],
  );

  useEffect(() => {
    setLoading(Boolean(path));
    setData(null);
    setError(null);
    setMissing(false);
    if (!path) return;
    if (pollMs > 0) return pollWhileVisible(() => void tick(), pollMs);
    void tick();
  }, [path, pollMs, tick]);

  const reload = useCallback(() => tick(true), [tick]);
  return { data, error, missing, loading, updatedAt, reload };
}

/** Any read, polled, keeping the last good answer (the system strip's existing endpoints). */
export function usePolled<T>(path: string, pollMs: number): { data: T | null; error: string | null; updatedAt: number | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const tick = useMemo(
    () =>
      singleFlight(async () => {
        try {
          setData(await apiGet<T>(path));
          setUpdatedAt(Date.now());
          setError(null);
        } catch (e) {
          setError(e instanceof Error ? e.message : "request failed");
        }
      }),
    [path],
  );
  useEffect(() => pollWhileVisible(() => void tick(), pollMs), [tick, pollMs]);
  return { data, error, updatedAt };
}

export interface MgmtRole {
  role: string;
  label: string;
  can: Set<string>;
  subject: string;
}

function readRole(raw: unknown): MgmtRole | null {
  const o = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
  if (!o || typeof o.role !== "string") return null;
  return {
    role: o.role,
    label: typeof o.role_label === "string" ? o.role_label : o.role,
    can: new Set(Array.isArray(o.can) ? o.can.filter((x): x is string => typeof x === "string") : []),
    subject: typeof o.subject === "string" ? o.subject : "",
  };
}

/**
 * The signed-in account's management role (GET /fund/me): Owner, Fund admin, Compliance,
 * Read-only or Auditor. The control plane enforces it on every call; the page only hides what
 * the role cannot do. Null while loading or on a server without roles.
 */
export function useMgmtRole(): MgmtRole | null {
  return useFundData("/fund/me", readRole).data ?? null;
}

/**
 * Form state kept as a draft in sessionStorage (lib/sessionPolicy.ts): if the session ends
 * mid-entry, signing in again in this tab brings the typed values back. Secrets are never kept.
 */
export function useDraftState<T extends Record<string, unknown>>(key: string, initial: T): [T, (patch: Partial<T>) => void, () => void] {
  const [value, setValue] = useState<T>(initial);
  const loaded = useRef(false);
  useEffect(() => {
    const saved = loadDraft<T>(key);
    if (saved) setValue((v) => ({ ...v, ...saved }));
    loaded.current = true;
  }, [key]);
  const update = useCallback(
    (patch: Partial<T>) =>
      setValue((v) => {
        const next = { ...v, ...patch };
        if (loaded.current) saveDraft(key, withoutSecrets(next));
        return next;
      }),
    [key],
  );
  const reset = useCallback(() => {
    clearDraft(key);
    setValue(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return [value, update, reset];
}

/** A write with its own busy flag and error line. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <R,>(what: string, call: () => Promise<R>): Promise<R | null> => {
    setBusy(true);
    setError(null);
    try {
      return await call();
    } catch (e) {
      setError(fundError(e, what));
      return null;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}

const IST_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });
const IST_CLOCK = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

/** Today's date in India, YYYY-MM-DD. */
export function istToday(now = new Date()): string {
  return IST_DAY.format(now);
}

/** A moment as the IST wall clock reads it, "14:32:05". */
export function istClockAt(ms: number): string {
  return IST_CLOCK.format(new Date(ms));
}

/** The IST wall clock, ticking each second (null until mounted, so server and client agree). */
export function useIstClock(): string | null {
  const [t, setT] = useState<string | null>(null);
  useEffect(() => {
    const update = () => setT(IST_CLOCK.format(new Date()));
    update();
    const h = window.setInterval(update, 1000);
    return () => window.clearInterval(h);
  }, []);
  return t;
}

/** Downloads text the page built itself (a CSV of rows already on screen). */
export function downloadText(filename: string, text: string, type = "text/csv;charset=utf-8"): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** One CSV line, quoted where needed. */
export function csvLine(cells: (string | number | null | undefined)[]): string {
  return cells
    .map((c) => {
      const s = c === null || c === undefined ? "" : String(c);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    })
    .join(",");
}

/** prefers-reduced-motion, live. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);
  return reduced;
}

/** A number that rolls up from zero the first time it appears, then follows the real value. */
export function useRollIn(target: number | null, durationMs = 1200): number | null {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState<number | null>(null);
  const done = useRef(false);
  useEffect(() => {
    if (target === null) {
      setShown(null);
      return;
    }
    if (done.current || reduced) {
      done.current = true;
      setShown(target);
      return;
    }
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - (1 - t) ** 4;
      setShown(target * eased);
      if (t < 1) frame = requestAnimationFrame(step);
      else {
        done.current = true;
        setShown(target);
      }
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, durationMs, reduced]);
  return shown;
}
