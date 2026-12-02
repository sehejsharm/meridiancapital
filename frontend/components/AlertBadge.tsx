"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { badgeText, badgeTitle, type AlertCount } from "@/lib/alerts";
import { apiGet } from "@/lib/client-api";
import { pollWhileVisible } from "@/lib/pollWhileVisible";

const REFRESH = "meridian:alerts-changed";

/** Tell the header's badge to count again (the alert centre calls it after an acknowledgement). */
export function alertsChanged(): void {
  window.dispatchEvent(new Event(REFRESH));
}

/**
 * The header's one link to the alert centre, with the number of unacknowledged alerts of the
 * last week. A fixed-size element: it never widens the header (nine and over reads "9+").
 * From sm up only: a phone's header has no room for it, and reaches it from the More sheet.
 */
export function AlertBadge() {
  const [count, setCount] = useState<AlertCount | null>(null);

  useEffect(() => {
    let live = true;
    const load = () => {
      apiGet<AlertCount>("/alerts/count")
        .then((c) => live && setCount(c))
        .catch(() => undefined); // a server without the alert centre: the bell shows no number
    };
    const stop = pollWhileVisible(load, 60_000);
    window.addEventListener(REFRESH, load);
    return () => {
      live = false;
      stop();
      window.removeEventListener(REFRESH, load);
    };
  }, []);

  const text = badgeText(count?.open);
  const title = badgeTitle(count);
  return (
    <Link
      href="/alerts"
      title={title}
      aria-label={title}
      className="relative hidden h-8 w-8 shrink-0 items-center justify-center rounded-md text-ink-muted transition-colors hover:text-ink sm:inline-flex"
    >
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
        <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16Z" strokeLinejoin="round" />
        <path d="M10 20a2 2 0 0 0 4 0" strokeLinecap="round" />
      </svg>
      {text && (
        <span
          aria-hidden="true"
          className={`absolute -right-0.5 -top-0.5 flex h-4 min-w-[1rem] items-center justify-center rounded-full px-1 text-[9px] font-bold leading-none ${
            count && count.critical > 0 ? "bg-critical text-plane" : "bg-warning text-plane"
          }`}
        >
          {text}
        </span>
      )}
    </Link>
  );
}

/** The phone's way in (the More sheet): the alert centre's count, read when the desk opens. */
export function AlertMenuCount() {
  const [count, setCount] = useState<AlertCount | null>(null);
  useEffect(() => {
    let live = true;
    const load = () => {
      apiGet<AlertCount>("/alerts/count")
        .then((c) => live && setCount(c))
        .catch(() => undefined);
    };
    load();
    window.addEventListener(REFRESH, load);
    return () => {
      live = false;
      window.removeEventListener(REFRESH, load);
    };
  }, []);
  const text = badgeText(count?.open);
  if (!text) return null;
  return (
    <span
      title={badgeTitle(count)}
      className={`ml-auto rounded-full px-2 py-0.5 text-2xs font-semibold ${count && count.critical > 0 ? "bg-critical text-plane" : "bg-warning text-plane"}`}
    >
      {text}
    </span>
  );
}
