import type { ReactNode } from "react";

import { Logo } from "@/components/Logo";
import { PauseWhenHidden } from "@/components/PauseWhenHidden";

export { DoorCard } from "@/components/Door";

/**
 * The public face of meridiancap.app: the welcome and the investor page share
 * this frame. Server-rendered and free of any desk data: nothing here needs a
 * session, and nothing shown is a price. The motion is CSS only (globals.css,
 * "Entrance motion"), stops for anyone who asks for reduced motion, and holds still in a
 * hidden tab.
 *
 * The scene is a trading floor at night:
 *  - a ticker tape running along the top (index names and their shape, no prices)
 *  - a candlestick chart that builds candle by candle, then scrolls like a live feed,
 *    with a last-price line and tag riding its right edge
 *  - order-book depth ladders breathing at both sides (wide screens)
 *  - a terminal grid with a slow scan line
 */
export function EntranceFrame({ children }: { children: ReactNode }) {
  return (
    <main className="relative flex min-h-[100svh] flex-col items-center justify-center overflow-hidden px-4 pb-8 pt-16 sm:pb-10 sm:pt-20 sm:portrait:pb-[24vh] lg:landscape:pb-10">
      <div className="pointer-events-none absolute inset-0 terminal-grid" aria-hidden="true" />
      <div className="scanline pointer-events-none absolute inset-x-0 top-0 h-40" aria-hidden="true" />
      <div className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2" aria-hidden="true">
        <div className="entrance-rose text-brand">
          <Logo size={1000} withFrame={false} />
        </div>
      </div>
      <TickerTape />
      <CandleField />
      <DepthLadder side="bid" />
      <DepthLadder side="ask" />
      <PauseWhenHidden />
      <div className="relative z-10 flex w-full max-w-4xl flex-col items-center">{children}</div>
      <p
        className="entrance-fade relative z-10 mt-8 rounded-full sm:mt-12 border border-hairline bg-plane/70 px-4 py-1.5 text-2xs uppercase tracking-[0.28em] text-ink-muted backdrop-blur"
        style={{ animationDelay: "1900ms" }}
      >
        Meridian Capital · Private
      </p>
    </main>
  );
}

const NAME = "MERIDIAN";

export function BrandLockup({ size = 104 }: { size?: number }) {
  return (
    <div className="flex flex-col items-center text-center">
      <div className="medallion-box relative flex items-center justify-center" style={{ ["--m" as string]: `${size}px` }}>
        <div className="medallion-glow pointer-events-none absolute inset-0 rounded-full" aria-hidden="true" />
        <div className="medallion-halo pointer-events-none absolute inset-[6%] rounded-full" aria-hidden="true" />
        <div className="medallion-in relative">
          <Logo size={size} className="medallion-logo logo-glow text-brand" />
        </div>
      </div>
      <h1 aria-label={NAME} className="relative mt-2 text-[1.7rem] font-light tracking-[0.38em] text-ink min-[400px]:text-3xl sm:mt-3 sm:text-5xl sm:tracking-[0.5em]">
        {NAME.split("").map((ch, i) => (
          <span key={i} aria-hidden="true" className="name-letter inline-block" style={{ animationDelay: `${400 + i * 60}ms` }}>
            {ch}
          </span>
        ))}
      </h1>
      <p className="entrance-fade text-gold mt-3 text-xs font-medium tracking-[0.7em] sm:text-sm" style={{ animationDelay: "950ms" }}>
        CAPITAL
      </p>
      <div
        className="rule-draw mt-5 h-px w-40 sm:mt-6 sm:w-48"
        style={{ background: "linear-gradient(90deg, transparent, var(--brand), transparent)", animationDelay: "1050ms" }}
        aria-hidden="true"
      />
    </div>
  );
}

// ── the scene ────────────────────────────────────────────────────────────────

/** A seeded random walk, so server and browser draw the same picture. */
function walk(seed: number, n: number, drift = 0.08) {
  let s = seed;
  const rnd = () => {
    s = (s * 16807) % 2147483647;
    return s / 2147483647;
  };
  const out: { o: number; h: number; l: number; c: number }[] = [];
  let price = 100;
  for (let i = 0; i < n; i += 1) {
    const o = price;
    const c = o + (rnd() - 0.5 + drift) * 2.4;
    const h = Math.max(o, c) + rnd() * 1.1;
    const l = Math.min(o, c) - rnd() * 1.1;
    out.push({ o, h, l, c });
    price = c;
  }
  return out;
}

const CANDLES = walk(11, 48);

/**
 * The chart. One set of candles is drawn twice side by side inside a strip twice
 * the screen's width; the strip slides left by one set and repeats, so the chart
 * scrolls forever without a seam (the walk's end is joined back to its start).
 */
function CandleField() {
  const W = 1440;
  const H = 300;
  const step = W / CANDLES.length;
  const lo = Math.min(...CANDLES.map((c) => c.l));
  const hi = Math.max(...CANDLES.map((c) => c.h));
  // Ease the trend out so the right edge meets the left edge of the next copy.
  const tilt = (i: number) => ((CANDLES[CANDLES.length - 1].c - CANDLES[0].o) * i) / CANDLES.length;
  const y = (v: number, i: number) => H * 0.12 + ((hi - (v - tilt(i))) / (hi - lo + 4)) * H * 0.72;
  const set = (dx: number, animate: boolean) =>
    CANDLES.map((c, i) => {
      const x = dx + i * step + step / 2;
      const up = c.c >= c.o;
      const top = y(Math.max(c.o, c.c), i);
      const bottom = y(Math.min(c.o, c.c), i);
      return (
        <g
          key={`${dx}-${i}`}
          className={`${up ? "candle-up" : "candle-down"} ${animate ? "candle-in" : ""}`}
          style={animate ? { animationDelay: `${200 + i * 45}ms` } : undefined}
        >
          <line x1={x} x2={x} y1={y(c.h, i)} y2={y(c.l, i)} strokeWidth="1" vectorEffect="non-scaling-stroke" />
          <rect x={x - step * 0.28} width={step * 0.56} y={top} height={Math.max(1.5, bottom - top)} rx="1" />
        </g>
      );
    });
  const closeLine = CANDLES.map((c, i) => `${i ? "L" : "M"}${(i * step + step / 2).toFixed(1)} ${y(c.c, i).toFixed(1)}`).join(" ");
  return (
    <div className="candle-mask pointer-events-none absolute inset-x-0 bottom-0 h-[30vh] min-h-[170px] max-h-[420px] sm:h-[38vh] sm:min-h-[240px] [@media(max-height:500px)]:hidden" aria-hidden="true">
      <div className="candle-strip absolute inset-y-0 left-0 w-[200%]">
        <svg className="h-full w-full" viewBox={`0 0 ${W * 2} ${H}`} preserveAspectRatio="none">
          <g className="candle-set">{set(0, true)}</g>
          <g className="candle-set">{set(W, false)}</g>
          <path className="close-line" d={closeLine} fill="none" vectorEffect="non-scaling-stroke" />
          <path className="close-line" d={closeLine} transform={`translate(${W} 0)`} fill="none" vectorEffect="non-scaling-stroke" />
        </svg>
      </div>
      {/* The last price: a dashed level and a tag that ride up and down the right edge. */}
      <div className="last-price absolute inset-x-0">
        <div className="h-px w-full border-t border-dashed border-brand/50" />
        {/* Drawn by CSS, not as text: it is part of a decorative picture (aria-hidden, faded by a
            mask and an animation), and axe measured its contrast mid-fade as real text (F-2). */}
        <span className="absolute -top-2.5 right-3 rounded-sm bg-brand px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-[color:var(--plane)] before:content-['Last']" />
      </div>
    </div>
  );
}

const TAPE = ["NIFTY 50", "BANK NIFTY", "SENSEX", "FIN NIFTY", "INDIA VIX", "NIFTY IT", "MIDCAP 100", "USD/INR"];

/** The tape: instrument names with the shape of their day, no prices. */
function TickerTape() {
  const item = (name: string, i: number) => {
    const pts = walk(31 + i * 7, 14, i % 3 === 1 ? -0.12 : 0.1);
    const lo = Math.min(...pts.map((p) => p.c));
    const hi = Math.max(...pts.map((p) => p.c));
    const d = pts.map((p, k) => `${k ? "L" : "M"}${k * 4} ${(14 - ((p.c - lo) / (hi - lo || 1)) * 12).toFixed(1)}`).join(" ");
    const up = pts[pts.length - 1].c >= pts[0].c;
    return (
      <span key={`${name}-${i}`} className="flex shrink-0 items-center gap-2 px-4 sm:gap-2.5 sm:px-6">
        <span className="text-2xs font-medium tracking-[0.16em] text-ink-secondary">{name}</span>
        <svg width="52" height="16" viewBox="0 0 52 16" className={`h-3.5 w-11 sm:h-4 sm:w-[52px] ${up ? "text-profit" : "text-loss"}`}>
          <path d={d} fill="none" stroke="currentColor" strokeWidth="1.2" />
        </svg>
        <span className={`text-[9px] ${up ? "text-profit" : "text-loss"}`}>{up ? "▲" : "▼"}</span>
      </span>
    );
  };
  return (
    <div className="tape-in pointer-events-none absolute inset-x-0 top-0 z-10 overflow-hidden border-b border-hairline bg-plane/60 py-2 backdrop-blur sm:py-2.5" aria-hidden="true">
      <div className="ticker-track flex w-max">
        {[...TAPE, ...TAPE].map(item)}
      </div>
    </div>
  );
}

/** A depth ladder: rows of resting size that breathe, bids on the left, asks on the right. */
function DepthLadder({ side }: { side: "bid" | "ask" }) {
  const rows = 14;
  return (
    <div
      className={`depth-in pointer-events-none absolute top-1/2 hidden -translate-y-1/2 flex-col gap-1.5 lg:flex lg:max-xl:[--ds:0.55] ${side === "bid" ? "left-4 items-start xl:left-8" : "right-4 items-end xl:right-8"}`}
      aria-hidden="true"
    >
      {Array.from({ length: rows }, (_, i) => {
        const near = side === "bid" ? i : rows - 1 - i;
        const base = 30 + ((i * 37) % 70) + near * 4;
        return (
          <div key={i} className={`flex items-center gap-2 ${side === "ask" ? "flex-row-reverse" : ""}`}>
            <span className="w-8 text-[9px] tabular-nums text-ink-muted/60" style={{ textAlign: side === "bid" ? "left" : "right" }}>
              {String(near + 1).padStart(2, "0")}
            </span>
            <span
              className={`depth-bar block h-1.5 rounded-full ${side === "bid" ? "bg-profit/30" : "bg-loss/30"}`}
              style={{
                width: `calc(${base}px * var(--ds, 1))`,
                animationDuration: `${2.2 + ((i * 7) % 5) * 0.6}s`,
                animationDelay: `-${(i * 0.37) % 2}s`,
                transformOrigin: side === "bid" ? "left" : "right",
              }}
            />
          </div>
        );
      })}
    </div>
  );
}
