import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Management · Meridian Capital",
};

const PLANNED = [
  ["Firm overview", "Capital, results and risk across every algorithm and account, in one place."],
  ["Risk & limits", "Exposure, drawdown and kill-switch status for the whole firm."],
  ["Reporting", "Monthly statements and investor letters, prepared from the desk's own records."],
  ["Team & access", "Who operates what, and the activity log for the firm."],
];

/**
 * Management: the firm-level view. Signed-in only (proxy.ts keeps it behind the
 * operator sign-in, like the algorithm picker). A placeholder until it is built;
 * it shows no figures.
 */
export default function ManagementPage() {
  return (
    <div className="mx-auto max-w-3xl py-6 sm:py-10">
      <div className="text-center">
        <span className="inline-flex items-center gap-2 rounded-full border border-brand/40 bg-brand-dim px-3 py-1 text-2xs font-semibold uppercase tracking-[0.24em] text-brand">
          <span className="live-dot h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
          Coming soon
        </span>
        <h1 className="mt-5 text-3xl font-light tracking-[0.04em] text-ink sm:text-4xl">Management</h1>
        <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-ink-secondary">
          The firm-level view of Meridian Capital is being built. Until it opens, everything lives on each
          algorithm&apos;s desk.
        </p>
      </div>

      <div className="mt-8 grid grid-cols-1 gap-3 sm:mt-10 sm:grid-cols-2 sm:gap-4">
        {PLANNED.map(([title, body]) => (
          <div key={title} className="rounded-xl border border-hairline bg-surface p-5 opacity-80">
            <p className="text-gold text-2xs font-semibold uppercase tracking-[0.22em]">{title}</p>
            <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{body}</p>
          </div>
        ))}
      </div>

      <div className="mt-8 flex flex-wrap justify-center gap-3 sm:mt-10">
        <Link
          href="/operator"
          className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-hairline bg-surface-raised px-5 text-xs font-semibold uppercase tracking-[0.12em] text-ink transition-colors hover:border-brand/60 hover:text-brand"
        >
          Go to the algorithms
        </Link>
        <Link
          href="/"
          className="inline-flex min-h-[44px] items-center justify-center rounded-lg px-5 text-xs font-semibold uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-ink"
        >
          ← Welcome
        </Link>
      </div>
    </div>
  );
}
