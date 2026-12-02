import type { Metadata } from "next";
import { headers } from "next/headers";

import { Logo } from "@/components/Logo";
import { COMPONENTS, LABELS, componentText, headline, type Level } from "@/lib/publicStatus";
import { overLimit, readPublicStatus } from "@/lib/statusSource";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Status · Meridian Capital",
  description: "Whether the Meridian Capital desk is up",
};

const DOT: Record<Level, string> = {
  up: "bg-good",
  degraded: "bg-warning",
  down: "bg-critical",
};
const TEXT: Record<Level, string> = {
  up: "text-good",
  degraded: "text-warning",
  down: "text-critical",
};

/**
 * The public status page: no sign-in, and only up / degraded / down for the control plane,
 * the market data feed and the last backup. No figure, no algorithm, no address, no version
 * (lib/publicStatus.ts drops anything else). Read at most every 15 s from the control plane,
 * and at most 30 times a minute per visitor (lib/statusSource.ts).
 */
export default async function StatusPage() {
  const wait = overLimit(await headers());
  if (wait !== null) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-5 py-10">
        <Logo />
        <h1 className="text-lg font-semibold text-ink">Too many requests</h1>
        <p className="text-sm text-ink-secondary">Try again in {wait} seconds.</p>
      </main>
    );
  }
  const status = await readPublicStatus();
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-6 px-5 py-10">
      <Logo />
      <div>
        <h1 className="text-lg font-semibold text-ink">System status</h1>
        <p className={`mt-2 text-sm font-medium ${TEXT[status.status]}`} role="status">
          {headline(status)}
        </p>
      </div>
      <ul className="divide-y divide-hairline rounded-lg border border-hairline bg-surface">
        {COMPONENTS.map((name) => {
          const level = status.components[name];
          return (
            <li key={name} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span className="text-ink">{LABELS[name]}</span>
              <span className="flex items-center gap-2">
                <span aria-hidden="true" className={`h-2 w-2 rounded-full ${DOT[level]}`} />
                <span className={TEXT[level]}>{componentText(name, status)}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <p className="text-2xs leading-relaxed text-ink-muted">
        Refreshed at most every 15 seconds. Open positions are held at the broker and do not depend on this site.
      </p>
    </main>
  );
}
