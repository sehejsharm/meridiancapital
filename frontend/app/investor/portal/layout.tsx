import type { Metadata } from "next";

import { PortalShell } from "@/components/investor/PortalShell";

export const metadata: Metadata = {
  title: "Partner portal · Meridian Capital",
};

/** Behind the partner sign-in: proxy.ts opens this only with the investor cookie. */
export default function PortalLayout({ children }: { children: React.ReactNode }) {
  return <PortalShell>{children}</PortalShell>;
}
