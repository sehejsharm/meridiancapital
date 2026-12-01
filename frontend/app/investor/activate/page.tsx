import type { Metadata } from "next";

import { BrandLockup, EntranceFrame } from "@/components/Entrance";
import { ActivateFlow } from "@/components/investor/ActivateFlow";

export const metadata: Metadata = {
  title: "Activate your account · Meridian Capital",
};

/** Public. A partner activates with the invite code: username, password, authenticator. */
export default function InvestorActivatePage() {
  return (
    <EntranceFrame>
      <BrandLockup size={56} />
      <ActivateFlow />
    </EntranceFrame>
  );
}
