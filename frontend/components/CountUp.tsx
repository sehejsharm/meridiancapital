"use client";

import { FitMoney } from "@/components/FitMoney";
import { useCountUp } from "@/lib/useCountUp";

/**
 * A money figure that glides to its new value instead of swapping. The hook
 * snaps outright on a large move, so the motion never understates how fast the
 * money actually moved, and the figure always lands on the real one. It is never
 * cut off: on a phone "₹10,01,24,…" stood in a tile too narrow for the figure.
 */
export function CountUpMoney({ value, signed = false }: { value: number | null; signed?: boolean }) {
  const shown = useCountUp(value);
  return <FitMoney value={value} shown={shown} signed={signed} />;
}
