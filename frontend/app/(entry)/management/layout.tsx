import type { Metadata } from "next";
import type { ReactNode } from "react";

import { ManagementFrame } from "@/components/management/Frame";

import "./management.css";

export const metadata: Metadata = {
  title: "Management · Meridian Capital",
};

/**
 * The management control center: signed-in operators (proxy.ts keeps /management behind the
 * operator sign-in). Operators read everything; the owner's writes ask for the password step-up.
 */
export default function ManagementLayout({ children }: { children: ReactNode }) {
  return <ManagementFrame>{children}</ManagementFrame>;
}
