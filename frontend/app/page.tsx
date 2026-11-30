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
      <p className="entrance-fade mt-6 max-w-md text-center text-sm leading-relaxed text-ink-secondary" style={{ animationDelay: "1300ms" }}>
        A private, systematic trading desk.
      </p>

      <nav aria-label="Choose how to enter" className="mt-12 grid w-full max-w-2xl grid-cols-1 gap-4 sm:grid-cols-2">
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
      </nav>
    </EntranceFrame>
  );
}
