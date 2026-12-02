"use client";

import { useEffect, useRef, useState } from "react";

import { type SessionWarning, mmss, sessionWarning, warningAnnouncement } from "@/lib/sessionPolicy";

/**
 * The shared sign-out warning (lib/sessionPolicy.ts): two minutes before the idle limit or the
 * 30-minute cap, a notice with a countdown.
 *
 *  - Idle: "Stay signed in" renews the session (PUT /api/session or /api/investor/session), which
 *    restarts the idle clock and never moves the 30-minute cap.
 *  - Cap: it cannot be renewed; "Sign in again" ends the session now and the sign-in page returns to
 *    this page (lib/returnPath.ts).
 *
 * It never takes focus and never covers a field being typed in (a corner card, not a modal), so a
 * form keeps its input; forms also keep drafts in sessionStorage (lib/sessionPolicy.ts) for after a
 * sign-out. A screen reader hears it once when it appears, not every second of the countdown.
 *
 * `watchIdle` is off on the desk: the desk polls the server while it is open and visible, so the
 * server's idle limit (no request for 5 minutes) cannot run out there, and a desk watched without a
 * touch is normal use. Only the 30-minute cap is warned about on the desk.
 */
export function SessionTimeout({
  signedInAt,
  renew,
  signOut,
  watchIdle = true,
}: {
  signedInAt: () => number | null;
  renew: () => Promise<boolean>;
  signOut: (reason: "idle" | "cap") => void;
  watchIdle?: boolean;
}) {
  const lastActivity = useRef(0);
  const [warning, setWarning] = useState<SessionWarning>({ kind: "none" });
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const ended = useRef(false);

  useEffect(() => {
    lastActivity.current = Date.now();
    let lastMark = 0;
    // Without the idle watch the idle clock never runs: "activity" is always now.
    const activity = () => (watchIdle ? lastActivity.current : Date.now());
    const active = () => {
      const now = Date.now();
      if (now - lastMark < 1000) return;
      lastMark = now;
      // While the warning shows, only the button counts: a stray scroll should not hide it.
      if (sessionWarning(signedInAt(), lastActivity.current, now).kind === "none") lastActivity.current = now;
    };
    const events = ["keydown", "pointerdown", "touchstart", "wheel", "input"] as const;
    for (const e of events) window.addEventListener(e, active, { passive: true });
    const tick = window.setInterval(() => {
      const w = sessionWarning(signedInAt(), activity(), Date.now());
      if (w.kind === "expired") {
        if (!ended.current) {
          ended.current = true;
          signOut(w.reason);
        }
        return;
      }
      setWarning((prev) => (prev.kind === "none" && w.kind === "none" ? prev : w));
    }, 1000);
    return () => {
      window.clearInterval(tick);
      for (const e of events) window.removeEventListener(e, active);
    };
  }, [signedInAt, signOut, watchIdle]);

  const announcement = warningAnnouncement(warning);
  const showing = warning.kind === "idle" || warning.kind === "cap";

  const stay = async () => {
    setBusy(true);
    setFailed(false);
    const ok = await renew();
    setBusy(false);
    if (ok) {
      lastActivity.current = Date.now();
      setWarning({ kind: "none" });
    } else setFailed(true);
  };

  return (
    <>
      {/* Announced once when the warning appears (the text changes only with its kind). */}
      <p className="sr-only" role="status" aria-live="assertive">
        {announcement}
      </p>
      {showing && (
        <section
          aria-labelledby="session-warning-title"
          data-testid="session-warning"
          className="fixed inset-x-4 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-[80] mx-auto max-w-md rounded-xl border border-warning/50 bg-surface-raised p-4 shadow-2xl sm:inset-x-auto sm:right-6 lg:bottom-4"
        >
          <p id="session-warning-title" className="text-sm font-medium text-ink">
            {warning.kind === "cap" ? "Your 30-minute session ends in " : "You will be signed out for inactivity in "}
            <span className="font-mono tabular-nums text-warning">{mmss(warning.msLeft)}</span>
          </p>
          <p className="mt-1 text-xs text-ink-secondary">
            {warning.kind === "cap"
              ? "For security every session ends 30 minutes after sign-in. Sign in again to carry on: you come back to this page, and anything typed into a form is kept in this tab."
              : "Anything you have typed is kept in this tab."}
          </p>
          {failed && (
            <p className="mt-1 text-xs text-critical" role="alert">
              Could not renew the session. Sign in again to carry on.
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {warning.canRenew && !failed ? (
              <button type="button" onClick={() => void stay()} disabled={busy}
                className="inline-flex min-h-[40px] items-center rounded-lg border border-brand/60 bg-brand-dim px-4 text-xs font-semibold uppercase tracking-[0.12em] text-brand disabled:opacity-60">
                {busy ? "Renewing…" : "Stay signed in"}
              </button>
            ) : (
              <button type="button" onClick={() => signOut(warning.kind === "cap" ? "cap" : "idle")}
                className="inline-flex min-h-[40px] items-center rounded-lg border border-brand/60 bg-brand-dim px-4 text-xs font-semibold uppercase tracking-[0.12em] text-brand">
                Sign in again
              </button>
            )}
            {warning.canRenew && !failed && (
              <button type="button" onClick={() => signOut("idle")}
                className="inline-flex min-h-[40px] items-center rounded-lg border border-hairline px-4 text-xs font-semibold uppercase tracking-[0.12em] text-ink-secondary">
                Sign out now
              </button>
            )}
          </div>
        </section>
      )}
    </>
  );
}
