import { BrandLockup, DoorCard, EntranceFrame } from "@/components/Entrance";

/**
 * meridiancap.app — the welcome. Public: no session, no desk data. Two doors:
 * investors (coming soon) and the operator sign-in, which leads to the
 * algorithm picker and the desk (moved to /desk).
 */
export default function WelcomePage() {
  return (
    <EntranceFrame>
      <BrandLockup />
      <p className="entrance-fade mt-4 max-w-md text-center text-sm leading-relaxed text-ink-secondary sm:mt-6" style={{ animationDelay: "1300ms" }}>
        A private, systematic trading desk.
      </p>

      <nav aria-label="Choose how to enter" className="mt-6 grid w-full max-w-4xl grid-cols-1 gap-2.5 sm:mt-12 sm:grid-cols-3 sm:gap-4">
        <DoorCard
          href="/investor"
          eyebrow="For partners"
          title="Investor"
          body="Performance and reporting for the people Meridian manages capital for."
          order={0}
        />
        <DoorCard
          href="/login?next=/operator"
          eyebrow="For the desk"
          title="Operator"
          body="Sign in to choose an algorithm and run the trading desk."
          order={1}
        />
        <DoorCard
          href="/login?next=/management"
          eyebrow="For the firm"
          title="Management"
          body="The firm-level view for the team. Operator sign-in."
          order={2}
        />
      </nav>
    </EntranceFrame>
  );
}
