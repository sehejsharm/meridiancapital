"use client";

import dynamic from "next/dynamic";
import { useRef, type ComponentProps } from "react";

import type { TradePathChart as Chart } from "@/components/TradePathChart";
import { Empty } from "@/components/ui";
import { describePath, type TradePath } from "@/lib/tradePathSeries";
import { useNearViewport } from "@/lib/useNearViewport";

const placeholder = <div className="h-full animate-pulse rounded-md bg-surface-raised" />;

// The chart library loads with the chart, once it is about to be seen (as components/NiftyChart.tsx).
const Deferred = dynamic(() => import("@/components/TradePathChart").then((m) => m.TradePathChart), {
  ssr: false,
  loading: () => placeholder,
});

/** A trade's stored path with the sources it came from written underneath. */
export function LazyTradePathChart(props: Omit<ComponentProps<typeof Chart>, "path"> & { path: TradePath | null | undefined }) {
  const box = useRef<HTMLDivElement | null>(null);
  const near = useNearViewport(box);
  const height = props.height ?? 280;
  const about = describePath(props.path);
  if (!props.path || about.empty) {
    return <Empty>{props.path ? "No prices were kept for this trade's window: nothing was recording then." : about.option}</Empty>;
  }
  return (
    <div>
      <div ref={box} style={{ minHeight: height }}>
        {near ? <Deferred {...props} path={props.path} height={height} /> : placeholder}
      </div>
      <p className="mt-2 break-words text-2xs text-ink-muted">
        <span className="text-brand">━</span> {about.option}
      </p>
      <p className="break-words text-2xs text-ink-muted">
        <span className="text-put">━</span> {about.spot}
      </p>
    </div>
  );
}
