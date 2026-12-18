"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { notFoundContext } from "@/lib/notFoundContext";

/** The 404 page's explanation and its two ways back, for the part of the site the visitor was in. */
export function NotFoundActions() {
  const ctx = notFoundContext(usePathname());
  return (
    <>
      <p className="mt-2 text-sm leading-relaxed text-ink-secondary">{ctx.message}</p>

      <div className="mt-8 flex flex-col gap-2.5 sm:flex-row sm:justify-center">
        <Link
          href={ctx.primary.href}
          className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-brand bg-brand px-5 text-xs font-semibold uppercase tracking-[0.1em] text-[color:var(--plane)] transition-colors hover:bg-brand-bright"
        >
          {ctx.primary.label}
        </Link>
        <Link
          href={ctx.secondary.href}
          className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-hairline bg-surface-raised px-5 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50"
        >
          {ctx.secondary.label}
        </Link>
      </div>
    </>
  );
}
