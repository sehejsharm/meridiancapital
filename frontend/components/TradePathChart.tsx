"use client";

import { useEffect, useRef } from "react";
import {
  createChart,
  createSeriesMarkers,
  ColorType,
  LineSeries,
  type IChartApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";

import { chartSeconds, toSeries, type TradePath } from "@/lib/tradePathSeries";

function themeColor(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

/**
 * One trade's stored path: the option's premium (right scale) and NIFTY (left scale) from
 * entry to exit, with the buy and the sell marked. Loaded only through LazyTradePathChart.
 */
export function TradePathChart({
  path,
  entryPrice,
  exitPrice,
  height = 280,
}: {
  path: TradePath;
  entryPrice?: number | null;
  exitPrice?: number | null;
  height?: number;
}) {
  const holder = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const node = holder.current;
    if (!node) return;
    const day = path.session_date;
    const option = toSeries(day, path.option);
    const spot = toSeries(day, path.spot);
    const text = themeColor("--text-muted", "#929087");
    const grid = themeColor("--gridline", "#24241f");
    const chart: IChartApi = createChart(node, {
      height,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: text, fontSize: 11, attributionLogo: false },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      rightPriceScale: { visible: option.length > 0, borderVisible: false, scaleMargins: { top: 0.1, bottom: 0.1 } },
      leftPriceScale: { visible: spot.length > 0, borderVisible: false, scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: path.option_resolution === "tick" },
      crosshair: { mode: 0 },
    });
    if (spot.length) {
      const s = chart.addSeries(LineSeries, {
        color: themeColor("--series-put", "#3f7fd6"), lineWidth: 1, priceScaleId: "left",
        // No in-pane title and no price line: the title box sat on the last price and covered the
        // SELL label beside it. The axis tag keeps the last value; the legend names the lines.
        priceLineVisible: false, priceFormat: { type: "price", precision: 1, minMove: 0.05 },
      });
      s.setData(spot.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
    }
    if (option.length) {
      const o = chart.addSeries(LineSeries, {
        color: themeColor("--brand", "#d4af37"), lineWidth: 2, priceScaleId: "right",
        priceLineVisible: false, priceFormat: { type: "price", precision: 2, minMove: 0.05 },
      });
      o.setData(option.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })));
      // Markers sit on the nearest stored point at or after each fill's time.
      const at = (hms: string | null) => {
        if (!hms) return null;
        const s = chartSeconds(day, hms);
        const hit = option.find((p) => p.time >= s) ?? option[option.length - 1];
        return hit ? (hit.time as Time) : null;
      };
      const markers: SeriesMarker<Time>[] = [];
      const inT = at(path.entry);
      const outT = at(path.exit);
      if (inT != null) {
        markers.push({ time: inT, position: "belowBar", shape: "arrowUp", color: themeColor("--profit", "#2fbf4f"),
          text: entryPrice != null ? `BUY ${entryPrice.toFixed(2)}` : "BUY" });
      }
      if (outT != null) {
        markers.push({ time: outT, position: "aboveBar", shape: "arrowDown", color: themeColor("--loss", "#e66767"),
          text: exitPrice != null ? `SELL ${exitPrice.toFixed(2)}` : "SELL" });
      }
      markers.sort((a, b) => Number(a.time) - Number(b.time));
      createSeriesMarkers(o, markers);
    }
    chart.timeScale().fitContent();
    // Room either side, so a BUY or SELL label on the first or last reading is not pressed
    // against (or drawn under) the price axis and its last-price tag.
    const n = new Set([...option, ...spot].map((p) => p.time)).size;
    if (n > 1) {
      const pad = Math.max(1, Math.ceil(n * 0.06));
      chart.timeScale().setVisibleLogicalRange({ from: -pad, to: n - 1 + pad });
    }
    const resize = () => chart.applyOptions({ width: node.clientWidth });
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(node);
    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [path, entryPrice, exitPrice, height]);

  return <div ref={holder} style={{ height }} className="w-full" role="img" aria-label="Option premium and NIFTY through the trade" />;
}
