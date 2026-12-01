import type { Metadata } from "next";
import { Suspense } from "react";

import { BrandLockup, EntranceFrame } from "@/components/Entrance";
import { LoginForm } from "@/components/investor/LoginForm";

export const metadata: Metadata = {
  title: "Partner sign-in · Meridian Capital",
};

/** Public. Partner sign-in: username, password and an authenticator code. */
export default function InvestorLoginPage() {
  return (
    <EntranceFrame>
      <BrandLockup size={56} />
      <Suspense fallback={null}>
        <LoginForm />
      </Suspense>
    </EntranceFrame>
  );
}
