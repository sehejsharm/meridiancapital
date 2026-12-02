import { PageSkeleton } from "@/components/PageSkeleton";

/** Shown at once on a route change while the page loads: the frame stays, no splash (lib/splash.ts). */
export default function Loading() {
  return <PageSkeleton />;
}
