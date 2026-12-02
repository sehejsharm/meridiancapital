"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { SessionGuard } from "@/components/SessionGuard";
import { SessionTimeout } from "@/components/SessionTimeout";
import { readSignedAt } from "@/lib/awayGuard";

import { Wordmark } from "@/components/Logo";
import { IconSignOut } from "@/components/NavIcons";
import { PresentationProvider, PresentToggle } from "@/components/Presentation";
import { renewSession, signOut } from "@/lib/client-api";

/** A session that ran out: sign in again and come back to this page (lib/returnPath.ts). */
const endSession = () => void signOut({ returnHere: true });

/**
 * The frame for the signed-in pages outside the desk: the algorithm picker
 * (/operator) and the admin panel (/admin). Same mark, gold rule and grid as
 * the desk, without the desk's navigation.
 */
export function EntryShell({ children }: { children: ReactNode }) {
  // Mission control signs out after 5 minutes with no use (its existing rule) and warns before it;
  // the picker and admin only have the 30-minute cap, warned about the same way.
  const management = (usePathname() ?? "").startsWith("/management");
  return (
    <PresentationProvider>
      <SessionGuard />
      <SessionTimeout signedInAt={readSignedAt} renew={renewSession} signOut={endSession} watchIdle={management} />
      <div className="min-h-screen">
        <div className="pointer-events-none fixed inset-0 plane-grid" aria-hidden="true" />
        <header className="pt-safe relative z-10 border-b border-hairline bg-surface/80 backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
            <Link href="/" className="-my-1.5 shrink-0 py-1.5">
              <Wordmark textClassName="max-sm:hidden" label="Meridian Capital, welcome" />
            </Link>
            <div className="ml-auto flex min-w-0 items-center gap-2">
              <PresentToggle />
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-ink"
              >
                <IconSignOut className="h-4 w-4 shrink-0" />
                <span>Sign out</span>
              </button>
            </div>
          </div>
          <div className="h-px rule-gold" />
        </header>
        <main id="main" tabIndex={-1} className="relative z-10 mx-auto max-w-6xl px-4 py-8 outline-none sm:px-6 sm:py-10">
          {children}
        </main>
      </div>
    </PresentationProvider>
  );
}
