import type { ReactNode } from "react";

import { Logo } from "@/components/Logo";

export { DoorCard } from "@/components/Door";

/**
 * The public face of meridiancap.app: the welcome and the investor page share
 * this frame. Server-rendered and free of any desk data: nothing here needs a
 * session. The motion is CSS only (globals.css, "Entrance motion") and stops for
 * anyone who asks for reduced motion.
 *
 *  - a giant compass rose turning very slowly behind everything
 *  - gold motes drifting upwards
 *  - a market line that draws itself along the bottom, then keeps a light running along it
 */
export function EntranceFrame({ children }: { children: ReactNode }) {
  return (
    <main className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden px-4 py-14">
      <div className="pointer-events-none absolute inset-0 plane-grid" aria-hidden="true" />
      <div
        className="entrance-aurora pointer-events-none absolute left-1/2 top-[38%] h-[820px] w-[820px] -translate-x-1/2 -translate-y-1/2 rounded-full blur-3xl"
        aria-hidden="true"
      />
      <div className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2" aria-hidden="true">
        <div className="entrance-rose text-brand">
          <Logo size={1000} withFrame={false} />
        </div>
      </div>
      <Motes />
      <MarketLine />
      <div className="relative z-10 flex w-full max-w-3xl flex-col items-center">{children}</div>
      <p className="entrance-fade relative z-10 mt-14 text-2xs uppercase tracking-[0.28em] text-ink-muted" style={{ animationDelay: "2100ms" }}>
        Meridian Capital · Private
      </p>
    </main>
  );
}

const NAME = "MERIDIAN";

export function BrandLockup({ size = 112 }: { size?: number }) {
  return (
    <div className="flex flex-col items-center text-center">
      {/* The round medallion spins in, then breathes; a gold halo turns around it. */}
      <div className="relative flex items-center justify-center" style={{ width: size * 1.75, height: size * 1.75 }}>
        <div className="medallion-glow pointer-events-none absolute inset-0 rounded-full" aria-hidden="true" />
        <div className="medallion-halo pointer-events-none absolute inset-[6%] rounded-full" aria-hidden="true" />
        <div className="medallion-ping pointer-events-none absolute inset-[18%] rounded-full border border-brand/50" aria-hidden="true" />
        <div className="medallion-in relative">
          <Logo size={size} className="logo-glow text-brand" />
        </div>
      </div>
      <h1
        aria-label={NAME}
        className="relative mt-4 text-3xl font-light tracking-[0.42em] text-ink sm:text-5xl sm:tracking-[0.5em]"
      >
        {NAME.split("").map((ch, i) => (
          <span
            key={i}
            aria-hidden="true"
            className="name-letter inline-block"
            style={{ ["--in" as string]: `${450 + i * 70}ms`, ["--i" as string]: i }}
          >
            {ch}
          </span>
        ))}
      </h1>
      <p className="entrance-fade text-gold mt-3 text-xs font-medium tracking-[0.7em] sm:text-sm" style={{ animationDelay: "1050ms" }}>
        CAPITAL
      </p>
      <div
        className="rule-draw mt-7 h-px w-48"
        style={{ background: "linear-gradient(90deg, transparent, var(--brand), transparent)", animationDelay: "1150ms" }}
        aria-hidden="true"
      />
    </div>
  );
}

/** Gold motes rising through the frame. Positions are fixed (no randomness), so server and browser agree. */
function Motes() {
  return (
    <div className="pointer-events-none absolute inset-0" aria-hidden="true">
      {Array.from({ length: 26 }, (_, i) => {
        const size = 1 + ((i * 7) % 3);
        return (
          <span
            key={i}
            className="mote absolute rounded-full bg-brand"
            style={{
              left: `${(i * 37 + 11) % 100}%`,
              bottom: `-${10 + ((i * 13) % 30)}px`,
              width: size,
              height: size,
              animationDuration: `${11 + ((i * 5) % 9)}s`,
              animationDelay: `-${(i * 1.7) % 14}s`,
            }}
          />
        );
      })}
    </div>
  );
}

/** A made-up rising market line (a seeded random walk), drawn once, then traced by a running light. */
function MarketLine() {
  const W = 1440;
  const H = 220;
  let seed = 7;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const pts: [number, number][] = [];
  let y = H * 0.78;
  for (let x = 0; x <= W; x += 16) {
    y += (rnd() - 0.56) * 18;
    y = Math.max(H * 0.15, Math.min(H * 0.92, y));
    pts.push([x, y]);
  }
  const line = pts.map(([x, py], i) => `${i ? "L" : "M"}${x} ${py.toFixed(1)}`).join(" ");
  const area = `${line} L${W} ${H} L0 ${H} Z`;
  return (
    <svg
      className="pointer-events-none absolute inset-x-0 bottom-0 h-[180px] w-full sm:h-[220px]"
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="ml-stroke" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="var(--brand)" stopOpacity="0" />
          <stop offset="0.25" stopColor="var(--brand)" stopOpacity="0.55" />
          <stop offset="0.8" stopColor="var(--brand-bright)" stopOpacity="0.9" />
          <stop offset="1" stopColor="var(--brand-bright)" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="ml-fill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--brand)" stopOpacity="0.14" />
          <stop offset="1" stopColor="var(--brand)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path className="market-area" d={area} fill="url(#ml-fill)" />
      <path className="market-draw" d={line} pathLength={1} fill="none" stroke="url(#ml-stroke)" strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
      <path className="market-run" d={line} pathLength={1} fill="none" stroke="var(--brand-bright)" strokeWidth="2.4" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
