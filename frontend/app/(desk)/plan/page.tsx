"use client";

import { PreMarketChecklist, WeekAhead } from "@/components/PreMarket";

/** Before the open, and the week ahead. A planning page: it never starts, stops or configures a program. */
export default function PlanPage() {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <PreMarketChecklist />
        <WeekAhead />
      </div>
    </div>
  );
}
