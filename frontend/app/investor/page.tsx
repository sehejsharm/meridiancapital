import type { Metadata } from "next";
import Link from "next/link";

import { BrandLockup, EntranceFrame } from "@/components/Entrance";

export const metadata: Metadata = {
  title: "Investors · Meridian Capital",
};

/** Public. A placeholder for the investor view, in the welcome's frame. */
export default function InvestorPage() {
  return (
    <EntranceFrame>
      <BrandLockup size={64} />
      <div className="mt-10 w-full max-w-lg rounded-xl border border-hairline bg-surface/80 px-6 py-8 text-center backdrop-blur sm:px-10">
        <p className="text-2xs font-semibold uppercase tracking-[0.28em] text-brand">Investor view</p>
        <h2 className="mt-4 text-2xl font-semibold tracking-[0.04em] text-ink">Coming soon</h2>
        <p className="mt-4 text-sm leading-relaxed text-ink-secondary">
          A dedicated space for partners — statements, performance and reporting — is being prepared.
          Until it opens, reports are shared with you directly.
        </p>
        <div className="mx-auto mt-8 h-px w-24 rule-gold" aria-hidden="true" />
        <Link
          href="/"
          className="mt-8 inline-flex min-h-[44px] items-center justify-center rounded-md border border-hairline bg-surface-raised px-5 text-xs font-semibold uppercase tracking-[0.12em] text-ink transition-colors hover:border-brand/60 hover:text-brand"
        >
          ← Back
        </Link>
      </div>
    </EntranceFrame>
  );
}
