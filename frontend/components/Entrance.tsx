import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/Logo";

/**
 * The public face of meridiancap.app: the welcome and the investor page share
 * this frame — the compass rose large and faint behind, a gold glow, the name.
 * Server-rendered and free of any desk data: nothing here needs a session.
 */
export function EntranceFrame({ children }: { children: ReactNode }) {
  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden px-4 py-14">
      <div className="pointer-events-none absolute inset-0 plane-grid" aria-hidden="true" />
      <div
        className="pointer-events-none absolute left-1/2 top-1/2 h-[720px] w-[720px] -translate-x-1/2 -translate-y-1/2 rounded-full opacity-60 blur-3xl"
        style={{ background: "radial-gradient(circle, var(--brand-dim) 0%, transparent 65%)" }}
        aria-hidden="true"
      />
      <div className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 text-brand opacity-[0.07]" aria-hidden="true">
        <Logo size={760} withFrame={false} />
      </div>
      <div className="relative z-10 flex w-full max-w-3xl flex-col items-center">{children}</div>
      <p className="relative z-10 mt-14 text-2xs uppercase tracking-[0.28em] text-ink-muted">
        Meridian Capital · Private
      </p>
    </main>
  );
}

export function BrandLockup({ size = 88 }: { size?: number }) {
  return (
    <div className="flex flex-col items-center text-center">
      <Logo size={size} className="text-brand drop-shadow-[0_0_24px_rgba(212,175,55,0.25)]" />
      <h1 className="mt-6 text-2xl font-semibold tracking-[0.32em] text-ink sm:text-3xl">MERIDIAN</h1>
      <p className="mt-1.5 text-xs tracking-[0.5em] text-brand">CAPITAL</p>
      <div className="mt-6 h-px w-40 rule-gold" aria-hidden="true" />
    </div>
  );
}

export function DoorCard({
  href,
  eyebrow,
  title,
  body,
}: {
  href: string;
  eyebrow: string;
  title: string;
  body: string;
}) {
  return (
    <Link
      href={href}
      className="group relative flex min-h-[168px] flex-col justify-between overflow-hidden rounded-xl border border-hairline bg-surface/80 p-6 backdrop-blur transition-all duration-300 hover:-translate-y-0.5 hover:border-brand/60 hover:bg-surface focus-visible:border-brand focus-visible:outline-none"
    >
      <span
        className="pointer-events-none absolute inset-x-0 top-0 h-px opacity-0 transition-opacity duration-300 rule-gold group-hover:opacity-100"
        aria-hidden="true"
      />
      <span className="text-2xs font-semibold uppercase tracking-[0.24em] text-brand">{eyebrow}</span>
      <span className="mt-6 block">
        <span className="flex items-center justify-between gap-3">
          <span className="text-xl font-semibold tracking-[0.06em] text-ink">{title}</span>
          <span
            className="text-lg text-brand transition-transform duration-300 group-hover:translate-x-1"
            aria-hidden="true"
          >
            →
          </span>
        </span>
        <span className="mt-2 block text-xs leading-relaxed text-ink-secondary">{body}</span>
      </span>
    </Link>
  );
}
