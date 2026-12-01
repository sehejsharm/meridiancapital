import type { Metadata } from "next";
import Link from "next/link";

import { BrandLockup, DoorCard, EntranceFrame } from "@/components/Entrance";

export const metadata: Metadata = {
  title: "Partners · Meridian Capital",
};

const PRINCIPLES: [string, string][] = [
  ["Systematic", "Rules decided in advance and tested on real market data, applied the same way every day."],
  ["Disciplined", "Risk limits and stop-losses enforced by the system itself, not left to judgement in the moment."],
  ["Transparent", "Each partner sees their own capital account, statements and letters, net of every fee."],
];

/**
 * Public. The partners' landing: who Meridian is, and the two doors (sign-in and
 * activation). No performance figures or returns appear here, by design: a public
 * page is advertising, and performance is shown only to partners, signed in.
 */
export default function InvestorLanding() {
  return (
    <EntranceFrame>
      <BrandLockup size={84} />
      <p className="entrance-fade mt-5 max-w-xl text-center text-sm leading-relaxed text-ink-secondary sm:mt-7 sm:text-base" style={{ animationDelay: "1250ms" }}>
        Meridian Capital manages a systematic trading strategy in Indian index derivatives for a small circle of partners.
        Participation is by invitation only.
      </p>

      <nav aria-label="Partner access" className="mt-7 grid w-full max-w-2xl grid-cols-1 gap-2.5 sm:mt-10 sm:grid-cols-2 sm:gap-4">
        <DoorCard href="/investor/login" eyebrow="Existing partners" title="Partner sign-in" body="Your capital account, statements and letters, behind two-step sign-in." order={0} />
        <DoorCard href="/investor/activate" eyebrow="New partners" title="Activate your account" body="Use the one-time invite code Meridian sent you to set up secure access." order={1} />
      </nav>

      <ul className="entrance-fade mt-8 grid w-full max-w-3xl grid-cols-1 gap-4 sm:mt-12 sm:grid-cols-3 sm:gap-6" style={{ animationDelay: "1900ms" }}>
        {PRINCIPLES.map(([title, body]) => (
          <li key={title} className="text-center sm:text-left">
            <p className="text-gold text-2xs font-semibold uppercase tracking-[0.28em]">{title}</p>
            <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{body}</p>
          </li>
        ))}
      </ul>

      <p className="entrance-fade mt-8 max-w-2xl text-center text-[10px] leading-relaxed text-ink-muted sm:mt-10" style={{ animationDelay: "2100ms" }}>
        This page is for information only. It is not an offer or solicitation to buy or sell any security or to invest in any fund,
        and nothing here is investment advice. Investing involves risk, including the loss of capital.
      </p>
      <Link href="/" className="entrance-fade mt-4 text-2xs uppercase tracking-[0.18em] text-ink-muted transition-colors hover:text-brand" style={{ animationDelay: "2200ms" }}>
        ← Welcome
      </Link>
    </EntranceFrame>
  );
}
