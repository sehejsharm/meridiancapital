"use client";

import dynamic from "next/dynamic";
import { memo, useRef, type ComponentProps } from "react";

import type { MarkedChart as Chart } from "@/components/MarkedChart";
import { useNearViewport } from "@/lib/useNearViewport";

const placeholder = <div className="h-full animate-pulse rounded-md bg-surface-raised" />;

/**
 * The charting library is ~60 KB gzipped — a third of a page's JavaScript on
 * its own — and on a phone the chart sits well below the fold. It loads once
 * the chart is about to be seen, after the page is interactive, so the
 * numbers get on screen first.
 */
const Deferred = dynamic(() => import("@/components/MarkedChart").then((m) => m.MarkedChart), {
  ssr: false,
  loading: () => placeholder,
});

function LazyMarkedChartPanel(props: ComponentProps<typeof Chart>) {
  const box = useRef<HTMLDivElement | null>(null);
  const near = useNearViewport(box);
  // Reserve the chart's height up front so the page does not jump when the
  // library arrives and draws.
  return (
    <div ref={box} style={{ minHeight: props.height ?? 300 }}>
      {near ? <Deferred {...props} /> : placeholder}
    </div>
  );
}

/** Memoised: it redraws when the curve, the fills or the open position change, not with every other tick. */
export const LazyMarkedChart = memo(LazyMarkedChartPanel);
