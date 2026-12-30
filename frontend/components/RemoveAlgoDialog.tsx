"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { OverPage } from "@/components/OverPage";
import { Button } from "@/components/ui";
import { ClientApiError, apiDelete, apiGet } from "@/lib/client-api";
import { removalPath, removalWords, type AlgoToRemove, type Removal } from "@/lib/removeAlgo";

/**
 * Removes one algorithm: the same dialog on the deck, the Algorithms page and the algorithm's own page.
 *
 * It says what goes for good and what stays, and asks for each thing only the owner can know (is the trade really
 * closed at Angel?) on a line of its own. It never stops a run on real money: that sells, so it is done with Stop.
 */
export function RemoveAlgoDialog({
  algo,
  onClose,
  onRemoved,
}: {
  /** The one to remove; null: closed. */
  algo: AlgoToRemove | null;
  onClose: () => void;
  onRemoved: (text: string) => void;
}) {
  // Mounted anew for each algorithm: nothing ticked for one is ever carried over to the next.
  return algo ? <Dialog key={algo.id} algo={algo} onClose={onClose} onRemoved={onRemoved} /> : null;
}

function Dialog({ algo, onClose, onRemoved }: { algo: AlgoToRemove; onClose: () => void; onRemoved: (text: string) => void }) {
  const [what, setWhat] = useState<Removal | null>(null);
  const [asked, setAsked] = useState(false);
  const [yes, setYes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const name = algo.display_name || algo.name;

  const read = useCallback(async () => {
    try {
      setWhat(await apiGet<Removal>(`/algos/${encodeURIComponent(algo.id)}/removal`));
    } catch (e) {
      // A server from before this question: the general words, and its own rules when it removes.
      setWhat(null);
      if (!(e instanceof ClientApiError && e.status === 404)) setError(e instanceof Error ? e.message : "could not ask the server");
    } finally {
      setAsked(true);
    }
  }, [algo.id]);

  useEffect(() => {
    void read();
    panel.current?.focus();
  }, [read]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const words = removalWords(algo, what);
  const open = words.asks.filter((a) => !yes.includes(a.key));

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiDelete(removalPath(algo.id, yes));
      onRemoved(`${name} is removed. Its trades, P&L and journal are kept.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : `could not remove ${name}`);
      await read();        // something may have changed since the dialog opened: ask again before another try
    } finally {
      setBusy(false);
    }
  };

  return (
    <OverPage>
      <div
        className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-4 backdrop-blur-sm sm:items-center"
        onClick={(e) => {
          if (e.target === e.currentTarget && !busy) onClose();
        }}
      >
        <div
          ref={panel}
          role="dialog"
          aria-modal="true"
          aria-labelledby="remove-algo-title"
          tabIndex={-1}
          className="max-h-[88vh] w-full max-w-md overflow-y-auto rounded-xl border border-hairline bg-surface p-5 shadow-2xl outline-none [overflow-wrap:anywhere]"
        >
          <h2 id="remove-algo-title" className="text-sm font-semibold text-ink">
            Remove {name}?
          </h2>

          {!asked ? (
            <p className="mt-3 text-xs text-ink-muted" aria-busy="true">Looking at what would go…</p>
          ) : words.blocked ? (
            <p role="alert" className="mt-3 rounded-lg border border-critical/50 bg-critical/10 px-3 py-2.5 text-xs text-critical">
              {words.blocked}
            </p>
          ) : (
            <>
              <dl className="mt-3 space-y-3 text-xs leading-relaxed">
                <div>
                  <dt className="font-semibold text-critical">Gone for good</dt>
                  <dd className="text-ink-secondary">{words.gone}</dd>
                </div>
                <div>
                  <dt className="font-semibold text-good">Kept</dt>
                  <dd className="text-ink-secondary">{words.kept}</dd>
                </div>
              </dl>
              {words.also.length > 0 && (
                <ul className="mt-3 space-y-1 text-xs text-ink-secondary">
                  {words.also.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              )}
              {words.asks.map((a) => (
                <div key={a.key} className="mt-4 rounded-lg border border-warning/50 bg-warning/5 p-3">
                  <p className="text-xs leading-relaxed text-ink">{a.text}</p>
                  <label className="mt-2.5 flex min-h-[36px] cursor-pointer items-start gap-2.5 text-xs font-semibold text-ink">
                    <input
                      type="checkbox"
                      checked={yes.includes(a.key)}
                      disabled={busy}
                      onChange={(e) => setYes((y) => (e.target.checked ? [...y.filter((k) => k !== a.key), a.key] : y.filter((k) => k !== a.key)))}
                      className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--brand)]"
                    />
                    {a.confirm}
                  </label>
                </div>
              ))}
            </>
          )}

          {error && (
            <p role="alert" className="mt-4 rounded-lg border border-critical/40 bg-critical/10 px-3 py-2 text-xs text-critical">
              {error}
            </p>
          )}

          <div className="mt-5 flex flex-wrap justify-end gap-2">
            <Button onClick={onClose} disabled={busy}>
              {words.blocked ? "Close" : "Keep it"}
            </Button>
            {asked && !words.blocked && (
              <Button variant="danger" onClick={() => void remove()} disabled={busy || open.length > 0}>
                {busy ? (words.also.length && (what?.running ?? algo.runtime?.running) ? "Stopping it, then removing…" : "Removing…") : words.button}
              </Button>
            )}
          </div>
        </div>
      </div>
    </OverPage>
  );
}
