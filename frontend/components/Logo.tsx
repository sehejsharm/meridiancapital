/**
 * Meridian Capital compass-rose mark, redrawn as vector so it stays crisp at
 * favicon size and inherits the brand gold from CSS rather than baking it in.
 */

export const RAY_COUNT = 32;
export const DIAGONALS = [45, 135, 225, 315];
export const CARDINALS = [0, 90, 180, 270];

export function polar(angleDeg: number, radius: number, cx = 100, cy = 100) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return [cx + radius * Math.cos(rad), cy + radius * Math.sin(rad)] as const;
}

export function spike(angle: number, length: number, halfWidth: number) {
  const [tipX, tipY] = polar(angle, length);
  const [leftX, leftY] = polar(angle - 90, halfWidth);
  const [rightX, rightY] = polar(angle + 90, halfWidth);
  return `M ${tipX} ${tipY} L ${leftX} ${leftY} L ${rightX} ${rightY} Z`;
}

export function Logo({
  size = 40,
  className = "",
  withFrame = true,
  decorative = false,
}: {
  size?: number;
  className?: string;
  withFrame?: boolean;
  /** Hidden from assistive technology: something next to it already says the name. */
  decorative?: boolean;
}) {
  // Below ~48px the hairline rays collapse into mush, so the small mark keeps only
  // the parts that still read: the medallion ring and the rose.
  const detailed = size >= 48;
  const rays = detailed
    ? Array.from({ length: RAY_COUNT }, (_, i) => (360 / RAY_COUNT) * i).filter((a) => a % 45 !== 0)
    : [];
  // Each point is drawn as two halves, one lit and one in shadow: the faceted look
  // of an engraved compass rose.
  const half = (angle: number, length: number, width: number, side: 1 | -1) => {
    const [tipX, tipY] = polar(angle, length);
    const [sx, sy] = polar(angle + 90 * side, width);
    return `M 100 100 L ${tipX} ${tipY} L ${sx} ${sy} Z`;
  };

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 200 200"
      className={className}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : "Meridian Capital"}
      aria-hidden={decorative ? true : undefined}
      fill="none"
    >
      {withFrame && (
        <>
          {/* A round medallion: dark plate, a bright outer ring and a fine inner one. */}
          <circle cx="100" cy="100" r="99" fill="var(--logo-plate)" />
          <circle cx="100" cy="100" r="95" stroke="currentColor" strokeWidth={detailed ? 2.5 : 6} />
          {detailed && <circle cx="100" cy="100" r="88" stroke="currentColor" strokeWidth="0.8" opacity="0.45" />}
        </>
      )}

      <g stroke="currentColor" strokeWidth={detailed ? 1 : 4} opacity={detailed ? 0.3 : 0.45} fill="none">
        {!withFrame && <circle cx="100" cy="100" r="92" />}
        {detailed && <circle cx="100" cy="100" r="70" />}
        {detailed && <circle cx="100" cy="100" r="40" />}
      </g>

      {/* Fine rays between the points give the mark its sunburst texture. */}
      <g stroke="currentColor" strokeWidth="0.9" opacity="0.5">
        {rays.map((angle) => {
          const [x1, y1] = polar(angle, 42);
          const [x2, y2] = polar(angle, 84);
          return <line key={angle} x1={x1} y1={y1} x2={x2} y2={y2} />;
        })}
      </g>

      <g fill="currentColor">
        {DIAGONALS.map((angle) => (
          <g key={`d${angle}`}>
            <path d={half(angle, 62, 7, -1)} opacity="0.85" />
            <path d={half(angle, 62, 7, 1)} opacity="0.45" />
          </g>
        ))}
        {CARDINALS.map((angle) => (
          <g key={`c${angle}`}>
            <path d={half(angle, withFrame ? 84 : 94, 10, -1)} />
            <path d={half(angle, withFrame ? 84 : 94, 10, 1)} opacity="0.6" />
          </g>
        ))}
      </g>

      <circle cx="100" cy="100" r={detailed ? 7 : 10} fill="var(--logo-plate)" stroke="currentColor" strokeWidth={detailed ? 1.5 : 3} />
      <circle cx="100" cy="100" r={detailed ? 3 : 4.5} fill="currentColor" />
    </svg>
  );
}

/**
 * The mark and the name. Inside a link, pass `label` (the link's whole name, e.g. "Meridian Capital,
 * deck"): the drawing and the letters are then hidden from assistive technology and the name is read
 * once, from text that starts with the visible words (WCAG 2.5.3: the old aria-label on the link did
 * not contain "MERIDIAN CAPITAL" as axe reads it, because the mark's own "Meridian Capital" came first).
 * The text stays in the name even where a breakpoint hides the letters.
 */
export function Wordmark({ size = 34, textClassName = "", label }: { size?: number; textClassName?: string; label?: string }) {
  return (
    <div className="flex items-center gap-3">
      <Logo size={size} className="logo-glow shrink-0 text-brand" decorative={Boolean(label)} />
      <div className={`leading-none ${textClassName}`} aria-hidden={label ? true : undefined}>
        <div className="text-[15px] font-semibold tracking-[0.22em] text-ink">MERIDIAN</div>
        <div className="text-gold mt-1 text-2xs font-medium tracking-[0.42em]">CAPITAL</div>
      </div>
      {label && <span className="sr-only">{label}</span>}
    </div>
  );
}
