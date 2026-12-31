"use client";

import { startTransition, useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { FIRST_ROWS, grown, moreLabel } from "@/lib/growing";

/**
 * The part of a long list to draw (lib/growing.ts), and what goes under it.
 *
 *     const list = useGrowing(trades, wide);
 *     {list.rows.map(...)}
 *     <MoreRows list={list} />
 *
 * `whole`: draw the rest by itself, in the background, once the first rows are on screen (a computer). Else it
 * grows as the end comes near the screen, or when the button under it is pressed. Printing draws all of it.
 */
export interface Growing<T> {
  rows: T[];
  drawn: number;
  total: number;
  more: () => void;
}

export function useGrowing<T>(items: T[], whole: boolean, first: number = FIRST_ROWS): Growing<T> {
  const total = items.length;
  const [count, setCount] = useState(first);
  const more = useCallback(() => setCount((n) => grown(n, total)), [total]);

  useEffect(() => {
    if (whole && count < total) startTransition(() => setCount(total));
  }, [whole, count, total]);

  useEffect(() => {
    const all = () => flushSync(() => setCount(total));
    window.addEventListener("beforeprint", all);
    return () => window.removeEventListener("beforeprint", all);
  }, [total]);

  const drawn = Math.min(count, total);
  return { rows: drawn === total ? items : items.slice(0, drawn), drawn, total, more };
}

export function MoreRows<T>({ list }: { list: Growing<T> }) {
  const { drawn, total, more } = list;
  const ref = useRef<HTMLButtonElement | null>(null);
  const left = drawn < total;

  // Asked again after each growth: while the end is still near the screen, the list goes on growing.
  useEffect(() => {
    const el = ref.current;
    if (!el || !left || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((seen) => {
      if (seen.some((e) => e.isIntersecting)) more();
    }, { rootMargin: "1200px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [drawn, left, more]);

  if (!left) return null;
  return (
    <button
      ref={ref}
      type="button"
      onClick={more}
      className="mt-3 w-full rounded-lg border border-hairline bg-surface-raised px-3.5 py-2.5 text-xs text-ink-secondary hover:border-brand/50 hover:text-ink touch:min-h-[44px]"
    >
      {moreLabel(drawn, total)}
    </button>
  );
}
