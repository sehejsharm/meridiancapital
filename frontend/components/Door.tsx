"use client";

import Link from "next/link";
import { useRef } from "react";

/**
 * One of the welcome page's two doors. A soft gold spotlight follows the pointer
 * across the card (CSS variables set on move); it rises into place on load,
 * staggered by `order`.
 */
export function DoorCard({
  href,
  eyebrow,
  title,
  body,
  order = 0,
}: {
  href: string;
  eyebrow: string;
  title: string;
  body: string;
  order?: number;
}) {
  const ref = useRef<HTMLAnchorElement | null>(null);
  const track = (e: React.PointerEvent<HTMLAnchorElement>) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${e.clientX - r.left}px`);
    el.style.setProperty("--my", `${e.clientY - r.top}px`);
  };
  return (
    <Link
      ref={ref}
      href={href}
      onPointerMove={track}
      className="door-card door-rise group relative flex flex-col justify-between overflow-hidden rounded-2xl border border-hairline bg-surface/60 px-5 py-4 backdrop-blur-xl focus-visible:border-brand focus-visible:outline-none sm:min-h-[200px] sm:p-6 lg:p-7"
      style={{ animationDelay: `${1500 + order * 160}ms` }}
    >
      <span className="door-spotlight pointer-events-none absolute inset-0" aria-hidden="true" />
      <span className="door-sheen pointer-events-none absolute inset-0" aria-hidden="true" />
      <span className="text-gold relative text-2xs font-semibold uppercase tracking-[0.28em]">{eyebrow}</span>
      <span className="relative mt-2 block sm:mt-6">
        <span className="flex items-center justify-between gap-3">
          <span className="text-xl font-light tracking-[0.08em] text-ink sm:text-2xl">{title}</span>
          <span
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-brand/40 text-brand transition-all duration-300 group-hover:translate-x-1 group-hover:border-brand group-hover:bg-brand group-hover:text-[color:var(--plane)] group-hover:shadow-[0_0_24px_rgba(212,175,55,0.45)]"
            aria-hidden="true"
          >
            →
          </span>
        </span>
        <span className="mt-1.5 block text-xs leading-relaxed text-ink-secondary sm:mt-2">{body}</span>
      </span>
    </Link>
  );
}
