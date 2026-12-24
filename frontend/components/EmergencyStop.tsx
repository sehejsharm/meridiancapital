"use client";

import { useCallback, useState } from "react";

import { apiPost } from "@/lib/client-api";

const PHRASE = "NUKE ALL";

/** Every list is optional: this panel must draw whatever the server answered, never fail over a missing one. */
interface NukeResult {
  engines_stopped?: { algo_id: string }[];
  had_open_positions?: string[];
  /** Programs with no fresh status, so what they held is unknown. Absent
   *  from control planes older than this field. */
  position_unknown?: string[];
  /** Which of them ran on paper: nothing of theirs is at Angel. Absent from older ones. */
  paper?: string[];
  /** Stopped, with no sale on record of what they held with real money. Absent from older ones. */
  still_open?: { algo_id: string; tsym: string }[];
  /** Still running, and stopped by force before it finished selling: both named in `detail`. */
  did_not_stop?: string[];
  cut_off?: string[];
  automation_disarmed: boolean;
  detail: string;
}

/**
 * The last resort.
 *
 * Deliberately two steps: the button arms a panel, the panel wants the phrase.
 * Something that stops every engine and market-exits every position must not be
 * reachable by one mis-tap on a phone in a pocket.
 *
 * The result is kept on screen afterwards rather than flashed as a toast,
 * because the one thing worth reading is which algorithms were holding a
 * position when it fired — those exits need checking in the broker's own app.
 */
export function EmergencyStop({ onDone }: { onDone?: () => void }) {
  const [armed, setArmed] = useState(false);
  const [phrase, setPhrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<NukeResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fire = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await apiPost<NukeResult>("/control/nuke", { confirm: phrase });
      setResult(out);
      setArmed(false);
      setPhrase("");
      onDone?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "the emergency stop failed");
    } finally {
      setBusy(false);
    }
  }, [phrase, onDone]);

  const unfinished =
    (result?.did_not_stop?.length ?? 0) + (result?.cut_off?.length ?? 0) + (result?.still_open?.length ?? 0) > 0;
  const held = (result?.had_open_positions ?? []).filter((id) => !result?.paper?.includes(id));

  return (
    <section
      aria-labelledby="estop-heading"
      className="rounded-lg border-2 border-critical/70 bg-critical/5 p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2
            id="estop-heading"
            className="text-sm font-bold uppercase tracking-[0.16em] text-critical"
          >
            Emergency stop
          </h2>
          <p className="mt-1 max-w-[60ch] text-2xs leading-relaxed text-ink-secondary">
            Tells everything that is running to sell what it holds and stop, all at once, and
            disarms automation so nothing restarts. Afterwards it says which trades have no sale
            on record: sell those in the Angel One app.
          </p>
        </div>
        {!armed && !result && (
          <button
            type="button"
            onClick={() => setArmed(true)}
            className="min-h-[44px] shrink-0 rounded-md border-2 border-critical bg-critical px-5 py-2.5 text-sm font-bold uppercase tracking-[0.14em] text-[color:var(--plane)] transition-colors hover:brightness-110"
          >
            Stop everything
          </button>
        )}
      </div>

      {armed && (
        <div className="mt-4 space-y-3 border-t border-critical/40 pt-4">
          <p className="text-xs text-critical">
            Type <code className="font-mono font-bold">{PHRASE}</code> to confirm. This
            cannot be undone, and it will not restart on its own.
          </p>
          <div className="flex flex-wrap gap-2">
            <input
              id="estop-phrase"
              aria-label="Confirmation phrase"
              value={phrase}
              // The box shows capitals whatever is typed, so what is typed must count as capitals too.
              onChange={(e) => setPhrase(e.target.value.toUpperCase())}
              placeholder={PHRASE}
              autoComplete="off"
              autoCapitalize="characters"
              className="min-h-[44px] w-full min-w-0 rounded-md border border-critical/60 bg-surface px-3 py-2 font-mono text-sm uppercase tracking-widest text-ink outline-none focus:border-critical sm:w-auto sm:flex-1"
            />
            <button
              type="button"
              onClick={fire}
              disabled={busy || phrase !== PHRASE}
              className="min-h-[44px] rounded-md border-2 border-critical bg-critical px-5 py-2 text-sm font-bold uppercase tracking-[0.14em] text-[color:var(--plane)] transition-opacity disabled:cursor-not-allowed disabled:opacity-40"
            >
              {busy ? "Stopping…" : "Confirm"}
            </button>
            <button
              type="button"
              onClick={() => {
                setArmed(false);
                setPhrase("");
              }}
              disabled={busy}
              className="min-h-[44px] rounded-md px-4 py-2 text-xs uppercase tracking-[0.12em] text-ink-secondary hover:text-ink"
            >
              Cancel
            </button>
          </div>
          {busy && (
            <p role="status" className="max-w-[60ch] text-xs text-ink-secondary">
              Each program is selling what it holds and stopping. That takes a few seconds, or up to three
              minutes when Angel is slow. Don&apos;t sell the same trade by hand meanwhile: it could be sold twice.
            </p>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="mt-3 text-xs text-critical">
          {error}
        </p>
      )}

      {result && (
        <div className="mt-4 space-y-2 border-t border-critical/40 pt-4 text-xs">
          <p role="alert" className={`font-semibold ${unfinished ? "text-critical" : "text-ink"}`}>
            {result.detail}
          </p>
          {(result.still_open?.length ?? 0) > 0 && (
            <p role="alert" className="font-semibold text-critical">
              No sale on record:{" "}
              <span className="font-mono">{result.still_open!.map((o) => o.tsym).join(", ")}</span>. Open the
              Angel One app now: if the position is there, square it off, and cancel any stop order left for it.
            </p>
          )}
          {held.length > 0 && (
            <p className="text-critical">
              Verify in the Angel One app that the exit filled for:{" "}
              <span className="font-mono">{held.join(", ")}</span>.
              The desk asks for the sale; it cannot guarantee it filled.
            </p>
          )}
          {(result.position_unknown?.length ?? 0) > 0 && (
            <p className="text-critical">
              Standalone program{result.position_unknown!.length === 1 ? "" : "s"}{" "}
              <span className="font-mono">{result.position_unknown!.join(", ")}</span> had no recent status,
              so what {result.position_unknown!.length === 1 ? "it" : "they"} held is unknown.{" "}
              {result.position_unknown!.length === 1 ? "It was" : "They were"} told to sell on stop — open the
              Angel One app and confirm nothing is left open.
            </p>
          )}
          <button
            type="button"
            onClick={() => setResult(null)}
            className="text-2xs uppercase tracking-[0.12em] text-ink-muted hover:text-ink"
          >
            Dismiss
          </button>
        </div>
      )}
    </section>
  );
}
