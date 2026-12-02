"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui";
import { fetchMe } from "@/lib/admin";
import { setStepUpHandler } from "@/lib/stepUp";
import { csrfHeaders } from "@/lib/csrfClient";

/**
 * Who is signed in, for the desk's pages: the owner sees the algorithms' code, uploads,
 * real money and the risk settings; an operator sees and runs the desk on paper. The
 * control plane enforces this (owner only, with a password step-up); hiding the controls
 * here only saves an operator a button that would be refused.
 */
type Access = { role: "owner" | "operator" | null };

const AccessContext = createContext<Access>({ role: null });

/** True for the owner; false for an operator and while it is not known yet. */
export function useIsOwner(): boolean {
  return useContext(AccessContext).role === "owner";
}

export function OwnerAccessProvider({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<Access["role"]>(null);
  const [asking, setAsking] = useState(false);
  const answer = useRef<((ok: boolean) => void) | null>(null);

  useEffect(() => {
    let live = true;
    fetchMe()
      .then((me) => live && setRole(me.role))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    setStepUpHandler(
      () =>
        new Promise<boolean>((resolve) => {
          answer.current = resolve;
          setAsking(true);
        }),
    );
    return () => setStepUpHandler(null);
  }, []);

  const finish = useCallback((ok: boolean) => {
    setAsking(false);
    answer.current?.(ok);
    answer.current = null;
  }, []);

  return (
    <AccessContext.Provider value={{ role }}>
      {children}
      {asking && <StepUpDialog onDone={() => finish(true)} onCancel={() => finish(false)} />}
    </AccessContext.Provider>
  );
}

function StepUpDialog({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
      // A raw fetch, not apiPost: a wrong password must not bounce the page to sign-in.
      const res = await fetch("/api/proxy/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...csrfHeaders() },
        body: JSON.stringify({ password }),
        cache: "no-store",
      });
      setPassword("");
      if (res.ok) {
        onDone();
        return;
      }
      const body = (await res.json().catch(() => ({}))) as { detail?: string };
      setError(
        res.status === 401 && body.detail === "invalid password"
          ? "That password is not right."
          : (body.detail ?? "could not check the password"),
      );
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
        aria-labelledby="step-up-title"
        className="w-full max-w-sm rounded-xl border border-hairline bg-surface p-5 shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <h2 id="step-up-title" className="text-sm font-semibold text-ink">
          Confirm it is you
        </h2>
        <p className="mt-1.5 text-xs text-ink-secondary">
          Code, real money and risk settings ask for your password again after five minutes.
        </p>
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
        {error && (
          <p role="alert" className="mt-3 text-xs text-critical">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={busy || !password}>
            {busy ? "Checking…" : "Continue"}
          </Button>
        </div>
      </form>
    </div>
  );
}
