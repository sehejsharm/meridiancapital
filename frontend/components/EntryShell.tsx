"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { SessionGuard } from "@/components/SessionGuard";

import { Wordmark } from "@/components/Logo";
import { IconSignOut } from "@/components/NavIcons";
import { PresentationProvider, PresentToggle } from "@/components/Presentation";
import { signOut } from "@/lib/client-api";

/**
 * The frame for the signed-in pages outside the desk: the algorithm picker
 * (/operator) and the admin panel (/admin). Same mark, gold rule and grid as
 * the desk, without the desk's navigation.
 */
export function EntryShell({ children }: { children: ReactNode }) {
  return (
    <PresentationProvider>
      <SessionGuard />
      <div className="min-h-screen">
        <div className="pointer-events-none fixed inset-0 plane-grid" aria-hidden="true" />
        <header className="pt-safe relative z-10 border-b border-hairline bg-surface/80 backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
            <Link href="/" className="-my-1.5 shrink-0 py-1.5" aria-label="Meridian Capital — welcome">
              <Wordmark textClassName="max-sm:hidden" />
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
