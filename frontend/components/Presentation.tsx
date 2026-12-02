"use client";

import { createContext, Fragment, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui";
import { signOut } from "@/lib/client-api";
import { readStoredPresenting, setPresenting, storePresenting, PRESENT_KEY } from "@/lib/presentation";
import { csrfHeaders } from "@/lib/csrfClient";

/**
 * Presentation (external) mode for the whole desk.
 *
 * Turning it on is instant. Turning it off asks for the password again (the
 * control plane checks it), so someone watching over a shared screen cannot
 * reveal the figures with one tap. The switch itself lives in lib/presentation.ts,
 * read by the formatters; this provider sets it before anything below renders
 * and remounts what is below when it changes, so no figure drawn under the
 * other setting stays on screen.
 */

interface PresentationState {
  on: boolean;
  turnOn: () => void;
  askOff: () => void;
}

const PresentationContext = createContext<PresentationState>({
  on: false,
  turnOn: () => undefined,
  askOff: () => undefined,
});

export function usePresentation(): PresentationState {
  return useContext(PresentationContext);
}

/** Recorded on the control plane's activity log; a server without the endpoint is not an error. */
function logPresentation(on: boolean): void {
  void fetch("/api/proxy/audit/presentation", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...csrfHeaders() },
    body: JSON.stringify({ on }),
  }).catch(() => undefined);
}

export function PresentationProvider({ children }: { children: ReactNode }) {
  const [on, setOn] = useState(false);
  const [asking, setAsking] = useState(false);

  // A browser left presenting stays presenting across reloads and new tabs.
  useEffect(() => {
    if (readStoredPresenting()) setOn(true);
    const onStorage = (e: StorageEvent) => {
      if (e.key === PRESENT_KEY) setOn(e.newValue === "1");
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  // Before the children render, so every formatter below reads the current setting.
  setPresenting(on);

  const turnOn = useCallback(() => {
    storePresenting(true);
    setOn(true);
    logPresentation(true);
  }, []);

  const unlocked = useCallback(() => {
    storePresenting(false);
    setOn(false);
    setAsking(false);
    logPresentation(false);
  }, []);

  return (
    <PresentationContext.Provider value={{ on, turnOn, askOff: () => setAsking(true) }}>
      <Fragment key={on ? "presenting" : "desk"}>{children}</Fragment>
      {asking && <UnlockDialog onDone={unlocked} onCancel={() => setAsking(false)} />}
    </PresentationContext.Provider>
  );
}

/** The header's switch: "Present" while off; a badge that asks for the password while on. */
export function PresentToggle({ className = "" }: { className?: string }) {
  const { on, turnOn, askOff } = usePresentation();
  if (on) {
    return (
      <button
        type="button"
        onClick={askOff}
        title="Presentation mode: figures hidden. Tap to show them (asks for your password)."
        className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-brand/40 bg-brand-dim px-2.5 py-0.5 text-2xs font-medium uppercase tracking-[0.1em] text-brand transition-colors hover:border-brand ${className}`}
      >
        <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
        Presentation
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={turnOn}
      title="Presentation mode: hide every money figure, size and account detail"
      className={`inline-flex shrink-0 items-center whitespace-nowrap rounded-md px-2 py-1 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-brand ${className}`}
    >
      Present
    </button>
  );
}

function UnlockDialog({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    input.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);

  const submit = async () => {
    if (!password) return;
    setBusy(true);
    setError(null);
    try {
      // A raw fetch, not apiPost: a refused password must not bounce the page to sign-in mid-sentence.
      const res = await fetch("/api/proxy/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...csrfHeaders() },
        body: JSON.stringify({ password }),
        cache: "no-store",
      });
      if (res.ok) {
        onDone();
        return;
      }
      setPassword("");
      if (res.status === 404) {
        setUnsupported(true);
        setError("This server cannot check a password yet (the VM needs updating). Sign out to leave presentation mode.");
      } else if (res.status === 401) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        if (body.detail === "invalid password") {
          setError("That password is not right. Presentation mode stays on.");
        } else {
          setError("This session has ended: sign in again to continue.");
          setUnsupported(true);
        }
      } else {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setError(body.detail ?? "could not check the password");
      }
    } catch {
      setError("could not reach the server");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-4 backdrop-blur-sm sm:items-center"
      onClick={(e) => {
        if (e.target === e.currentTarget) onCancel();
      }}
    >
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="present-off-title"
        className="w-full max-w-sm rounded-xl border border-hairline bg-surface p-5 shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <h2 id="present-off-title" className="text-sm font-semibold text-ink">
          Show the figures again
        </h2>
        <p className="mt-1.5 text-xs text-ink-secondary">
          Enter your password to leave presentation mode.
        </p>
        {!unsupported && (
          <input
            ref={input}
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            aria-label="Password"
            maxLength={512}
            className="mt-4 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2.5 text-sm text-ink outline-none transition-colors focus:border-brand"
          />
        )}
        {error && (
          <p role="alert" className="mt-3 text-xs text-critical">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={onCancel} disabled={busy}>
            Keep presenting
          </Button>
          {unsupported ? (
            <Button variant="primary" onClick={() => void signOut()}>
              Sign out
            </Button>
          ) : (
            <Button type="submit" variant="primary" disabled={busy || !password}>
              {busy ? "Checking…" : "Show figures"}
            </Button>
          )}
        </div>
      </form>
    </div>
  );
}
