"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { Wordmark } from "@/components/Logo";
import { IconSignOut } from "@/components/NavIcons";
import { PauseWhenHidden } from "@/components/PauseWhenHidden";
import { SessionTimeout } from "@/components/SessionTimeout";
import { investorSignOut } from "@/lib/investor/client";
import type { MoneyUnit } from "@/lib/investor/format";
import {
  INVESTOR_HIDDEN_KEY,
  clockLeft,
  investorShouldSignOut,
  investorTimeLeft,
  readInvestorMarks,
} from "@/lib/investor/guard";

type Portal = { unit: MoneyUnit; setUnit: (u: MoneyUnit) => void; signedInAt: number | null };
const PortalContext = createContext<Portal>({ unit: "full", setUnit: () => undefined, signedInAt: null });
export const usePortal = () => useContext(PortalContext);

const UNIT_KEY = "meridian.investor.unit";

/**
 * Signs a partner out when the page was closed, slept or locked, opened in a new
 * tab, or 30 minutes after sign-in (lib/investor/guard.ts). The same rules as the
 * desk's SessionGuard, with their own keys. Renders nothing; reports the clock.
 */
function useInvestorGuard(): number | null {
  const [signedInAt, setSignedInAt] = useState<number | null>(null);
  useEffect(() => {
    const check = () => {
      const marks = readInvestorMarks();
      if (!marks) return; // storage blocked: the cookie's 30-minute seal still applies
      const now = Date.now();
      if (investorShouldSignOut({ ...marks, now })) {
        void investorSignOut(marks.tabMarked && marks.signedInAt != null && now - marks.signedInAt < 30 * 60_000 ? "away" : "expired");
        return;
      }
      try {
        sessionStorage.removeItem(INVESTOR_HIDDEN_KEY);
      } catch {
        /* ignore */
      }
      setSignedInAt(marks.signedInAt);
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        try {
          sessionStorage.setItem(INVESTOR_HIDDEN_KEY, String(Date.now()));
        } catch {
          /* ignore */
        }
      } else check();
    };
    check();
    const tick = window.setInterval(() => {
      if (document.visibilityState === "visible") check();
    }, 1000);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pageshow", check);
    window.addEventListener("focus", check);
    return () => {
      window.clearInterval(tick);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("focus", check);
    };
  }, []);
  return signedInAt;
}

/** The time now, every `ms` while the page is visible. */
export function useNow(ms = 1000): number {
  const [now, setNow] = useState(0);
  useEffect(() => {
    setNow(Date.now());
    const t = window.setInterval(() => {
      if (document.visibilityState === "visible") setNow(Date.now());
    }, ms);
    return () => window.clearInterval(t);
  }, [ms]);
  return now;
}

/** "28:41": time left before the 30-minute sign-out. */
export function SessionClock({ signedInAt }: { signedInAt: number | null }) {
  const now = useNow();
  if (!signedInAt || !now) return null;
  return <>{clockLeft(investorTimeLeft(signedInAt, now))}</>;
}

export const SECTIONS: [string, string][] = [
  ["overview", "Overview"],
  ["performance", "Performance"],
  ["capital", "Capital"],
  ["fees", "Fees"],
  ["statements", "Statements"],
  ["letters", "Letters"],
  ["documents", "Documents"],
  ["security", "Security"],
];

/** The partners' frame: their own header, sign-out and session clock; none of the desk. */
export function PortalShell({ children }: { children: ReactNode }) {
  const signedInAt = useInvestorGuard();
  const signedAt = useCallback(() => readInvestorMarks()?.signedInAt ?? null, []);
  const renew = useCallback(async () => {
    try {
      return (await fetch("/api/investor/session", { method: "PUT", credentials: "same-origin" })).ok;
    } catch {
      return false;
    }
  }, []);
  const endSession = useCallback((reason: "idle" | "cap") => void investorSignOut(reason === "cap" ? "expired" : "away"), []);
  const [unit, setUnitState] = useState<MoneyUnit>("full");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(UNIT_KEY);
      if (saved === "full" || saved === "lakh" || saved === "crore") setUnitState(saved);
    } catch {
      /* the default is fine */
    }
  }, []);
  const setUnit = (u: MoneyUnit) => {
    setUnitState(u);
    try {
      localStorage.setItem(UNIT_KEY, u);
    } catch {
      /* not worth surfacing */
    }
  };

  return (
    <PortalContext.Provider value={{ unit, setUnit, signedInAt }}>
      <PauseWhenHidden />
      <SessionTimeout signedInAt={signedAt} renew={renew} signOut={endSession} />
      <div className="min-h-[100svh]">
        <div className="pointer-events-none fixed inset-0 plane-grid" aria-hidden="true" />
        <header className="header-glass pt-safe sticky top-0 z-30 border-b">
          <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
            <Link href="/investor/portal" className="-my-1.5 shrink-0 py-1.5" aria-label="Meridian Capital — partner portal">
              <Wordmark textClassName="max-sm:hidden" />
            </Link>
            <span className="hidden rounded-full border border-brand/30 bg-brand-dim px-2.5 py-0.5 text-2xs font-semibold uppercase tracking-[0.22em] text-brand md:inline-flex">
              Partner portal
            </span>
            <div className="ml-auto flex min-w-0 items-center gap-2 sm:gap-3">
              <UnitToggle unit={unit} onChange={setUnit} />
              {signedInAt !== null && (
                <span
                  className="hidden items-center gap-1.5 text-2xs uppercase tracking-[0.14em] text-ink-muted tnum lg:inline-flex"
                  title="For your security the portal signs out 30 minutes after sign-in, or when the page is left for 30 seconds."
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-brand/70" aria-hidden="true" />
                  <SessionClock signedInAt={signedInAt} />
                </span>
              )}
              <button
                type="button"
                onClick={() => void investorSignOut()}
                className="inline-flex min-h-[40px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-ink"
              >
                <IconSignOut className="h-4 w-4 shrink-0" />
                <span className="max-[380px]:hidden">Sign out</span>
              </button>
            </div>
          </div>
          <nav aria-label="Portal sections" className="mx-auto hidden max-w-6xl flex-wrap gap-1 px-4 pb-2 sm:px-6 md:flex">
            {SECTIONS.map(([id, label]) => (
              <a
                key={id}
                href={`#${id}`}
                className="rounded-full px-3 py-1 text-2xs uppercase tracking-[0.16em] text-ink-muted transition-colors hover:bg-brand-dim hover:text-brand"
              >
                {label}
              </a>
            ))}
          </nav>
        </header>
        <main id="main" tabIndex={-1} className="relative z-10 mx-auto max-w-6xl px-4 pb-16 pt-6 outline-none sm:px-6 sm:pt-10">
          {children}
        </main>
      </div>
    </PortalContext.Provider>
  );
}

function UnitToggle({ unit, onChange }: { unit: MoneyUnit; onChange: (u: MoneyUnit) => void }) {
  const opts: [MoneyUnit, string, string][] = [
    ["full", "₹", "Show rupees in full"],
    ["lakh", "L", "Show in lakhs"],
    ["crore", "Cr", "Show in crores"],
  ];
  return (
    <div role="radiogroup" aria-label="Money units" className="flex shrink-0 rounded-full border border-hairline bg-surface/70 p-0.5">
      {opts.map(([u, label, title]) => (
        <button
          key={u}
          type="button"
          role="radio"
          aria-checked={unit === u}
          title={title}
          onClick={() => onChange(u)}
          className={`min-h-[30px] min-w-[34px] rounded-full px-2 text-2xs font-semibold tracking-[0.08em] transition-colors ${unit === u ? "bg-brand text-[color:var(--plane)]" : "text-ink-muted hover:text-ink"}`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
