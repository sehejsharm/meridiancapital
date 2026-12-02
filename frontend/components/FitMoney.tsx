"use client";

import { useLayoutEffect, useRef, useState } from "react";

import { moneyLadder } from "@/lib/format";

/**
 * A rupee figure that is never cut off: the most exact form of it that fits the cell's width
 * (lib/format.ts moneyLadder: to the paisa, whole rupees, then lakhs or crores with two, one or
 * no decimals). When a shorter form is shown, the exact figure stays in the title and is what a
 * screen reader reads. The server renders the exact form; the fit is measured before paint and
 * again whenever the cell changes width.
 */
export function FitMoney({ value, signed = false, className = "" }: { value: number | null | undefined; signed?: boolean; className?: string }) {
  const ladder = moneyLadder(value, signed);
  const key = ladder.join("|");
  const box = useRef<HTMLSpanElement>(null);
  const probe = useRef<HTMLSpanElement>(null);
  const [index, setIndex] = useState(0);

  useLayoutEffect(() => {
    const el = box.current;
    const p = probe.current;
    if (!el || !p) return;
    const forms = key.split("|");
    const fit = () => {
      const width = el.clientWidth;
      if (!width) return;
      let i = 0;
      for (; i < forms.length - 1; i++) {
        p.textContent = forms[i];
        if (p.scrollWidth <= width + 0.5) break;
      }
      setIndex(i);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(el);
    return () => observer.disconnect();
  }, [key]);

  const exact = ladder[0];
  const shown = ladder[Math.min(index, ladder.length - 1)];
  const short = shown !== exact;
  return (
    <span ref={box} className={`relative block min-w-0 whitespace-nowrap ${className}`} title={short ? exact : undefined} data-fit-money="">
      <span aria-hidden={short ? true : undefined}>{shown}</span>
      {short && <span className="sr-only">{exact}</span>}
      <span ref={probe} aria-hidden="true" className="pointer-events-none invisible absolute left-0 top-0 whitespace-nowrap" />
    </span>
  );
}
