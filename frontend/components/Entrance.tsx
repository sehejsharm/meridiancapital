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
      <div className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 text-brand opacity-[0.035]" aria-hidden="true">
        <Logo size={900} withFrame={false} />
      </div>
      <div className="relative z-10 flex w-full max-w-3xl flex-col items-center">{children}</div>
      <p className="relative z-10 mt-14 text-2xs uppercase tracking-[0.28em] text-ink-muted">
        Meridian Capital · Private
      </p>
    </main>
  );
}

export function BrandLockup({ size = 112 }: { size?: number }) {
  return (
    <div className="flex flex-col items-center text-center">
      {/* The round medallion with a breathing glow and a slowly turning gold halo. */}
      <div className="relative flex items-center justify-center" style={{ width: size * 1.7, height: size * 1.7 }}>
        <div className="medallion-glow pointer-events-none absolute inset-0 rounded-full" aria-hidden="true" />
        <div className="medallion-halo pointer-events-none absolute inset-[6%] rounded-full" aria-hidden="true" />
        <Logo size={size} className="logo-glow relative text-brand" />
      </div>
      <h1 className="mt-4 bg-gradient-to-b from-ink to-ink-secondary bg-clip-text text-3xl font-light tracking-[0.42em] text-transparent sm:text-5xl sm:tracking-[0.5em]">
        MERIDIAN
      </h1>
      <p className="text-gold mt-3 text-xs font-medium tracking-[0.7em] sm:text-sm">CAPITAL</p>
      <div className="mt-7 h-px w-48" style={{ background: "linear-gradient(90deg, transparent, var(--brand), transparent)" }} aria-hidden="true" />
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
      className="door-card group relative flex min-h-[180px] flex-col justify-between overflow-hidden rounded-2xl border border-hairline bg-surface/70 p-7 backdrop-blur-xl focus-visible:border-brand focus-visible:outline-none"
    >
      <span
        className="pointer-events-none absolute inset-x-0 top-0 h-px opacity-0 transition-opacity duration-300 rule-gold group-hover:opacity-100"
        aria-hidden="true"
      />
      <span
        className="pointer-events-none absolute -right-16 -top-16 h-40 w-40 rounded-full opacity-0 blur-2xl transition-opacity duration-500 group-hover:opacity-100"
        style={{ background: "radial-gradient(circle, var(--brand-dim), transparent 70%)" }}
        aria-hidden="true"
      />
      <span className="text-gold text-2xs font-semibold uppercase tracking-[0.28em]">{eyebrow}</span>
      <span className="mt-6 block">
        <span className="flex items-center justify-between gap-3">
          <span className="text-2xl font-light tracking-[0.08em] text-ink">{title}</span>
          <span
            className="flex h-9 w-9 items-center justify-center rounded-full border border-brand/40 text-brand transition-all duration-300 group-hover:translate-x-1 group-hover:border-brand group-hover:bg-brand group-hover:text-[color:var(--plane)]"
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
