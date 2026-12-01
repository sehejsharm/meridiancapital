"use client";

import { useEffect, useRef, useState } from "react";

import { type SessionWarning, mmss, sessionWarning } from "@/lib/sessionPolicy";

/**
 * The shared sign-out warning (lib/sessionPolicy.ts): two minutes before the idle limit or the
 * 30-minute cap, a notice with a countdown and "Stay signed in" (renews within the cap). Forms
 * keep their drafts in sessionStorage, so nothing typed is lost when the session does end.
 */
export function SessionTimeout({
  signedInAt,
  renew,
  signOut,
}: {
  signedInAt: () => number | null;
  renew: () => Promise<boolean>;
  signOut: (reason: "idle" | "cap") => void;
}) {
  const lastActivity = useRef(0);
  const [warning, setWarning] = useState<SessionWarning>({ kind: "none" });
  const [busy, setBusy] = useState(false);
  const ended = useRef(false);

  useEffect(() => {
    lastActivity.current = Date.now();
    let lastMark = 0;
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
      const w = sessionWarning(signedInAt(), lastActivity.current, Date.now());
      if (w.kind === "expired") {
        if (!ended.current) {
          ended.current = true;
          signOut(w.reason);
        }
        return;
      }
      setWarning(w);
    }, 1000);
    return () => {
      window.clearInterval(tick);
      for (const e of events) window.removeEventListener(e, active);
    };
  }, [signedInAt, signOut]);

  if (warning.kind !== "idle" && warning.kind !== "cap") return null;
  const stay = async () => {
    setBusy(true);
    const ok = await renew();
    setBusy(false);
    if (ok) {
      lastActivity.current = Date.now();
      setWarning({ kind: "none" });
    }
  };
  return (
    <div role="alertdialog" aria-live="assertive" aria-label="Session ending" data-testid="session-warning"
      className="fixed inset-x-4 bottom-4 z-[80] mx-auto max-w-md rounded-xl border border-warning/50 bg-surface-raised p-4 shadow-2xl sm:inset-x-auto sm:right-6">
      <p className="text-sm font-medium text-ink">
        {warning.kind === "cap" ? "Your 30-minute session ends in " : "You will be signed out for inactivity in "}
        <span className="font-mono tabular-nums text-warning">{mmss(warning.msLeft)}</span>
      </p>
      <p className="mt-1 text-xs text-ink-secondary">
        {warning.kind === "cap"
          ? "For security every session ends 30 minutes after sign-in. Anything you have typed is kept in this tab for when you sign in again."
          : "Anything you have typed is kept in this tab."}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {warning.canRenew && (
          <button type="button" onClick={() => void stay()} disabled={busy}
            className="inline-flex min-h-[40px] items-center rounded-lg border border-brand/60 bg-brand-dim px-4 text-xs font-semibold uppercase tracking-[0.12em] text-brand disabled:opacity-60">
            {busy ? "Renewing…" : "Stay signed in"}
          </button>
        )}
        <button type="button" onClick={() => signOut(warning.kind === "cap" ? "cap" : "idle")}
          className="inline-flex min-h-[40px] items-center rounded-lg border border-hairline px-4 text-xs font-semibold uppercase tracking-[0.12em] text-ink-secondary">
          Sign out now
        </button>
      </div>
    </div>
  );
}
