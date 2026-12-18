"use client";

import { useEffect } from "react";

/**
 * The partners' portal: a failing page says so plainly and offers a retry. Unlike the desk's
 * notice it shows no error text and says nothing about servers or brokers: partners are not
 * operators, and an error message is not theirs to read.
 */
export default function PortalError({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <div role="alert" className="mx-auto mt-[12vh] max-w-md rounded-lg border border-hairline bg-surface p-6 text-center">
      <p className="text-2xs font-semibold uppercase tracking-[0.16em] text-brand">Something went wrong</p>
      <p className="mt-2 text-sm text-ink">This page could not be shown. Your account is not affected.</p>
      <p className="mt-1 text-xs text-ink-secondary">Try again in a moment; if it keeps happening, let Meridian know.</p>
      <button
        type="button"
        onClick={() => retry()}
        className="mt-5 inline-flex min-h-[44px] items-center rounded-md border border-brand bg-brand px-5 text-xs font-semibold uppercase tracking-[0.1em] text-[color:var(--plane)]"
      >
        Try again
      </button>
    </div>
  );
}
