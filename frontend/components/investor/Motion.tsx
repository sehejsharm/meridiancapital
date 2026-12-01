"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

/** Whether the visitor asked for less motion. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(q.matches);
    update();
    q.addEventListener("change", update);
    return () => q.removeEventListener("change", update);
  }, []);
  return reduced;
}

/**
 * A figure that counts up to its value: from zero the first time it is known,
 * then from the figure shown before (a fund switch). Ease-out, so it arrives
 * slowly and lands exactly on the real value. Immediate with reduced motion.
 */
export function useCountUp(target: number | null, durationMs = 1600, delayMs = 0): number | null {
  const [shown, setShown] = useState<number | null>(target === null ? null : 0);
  const from = useRef(0);
  const current = useRef<number | null>(null);
  useEffect(() => {
    if (target === null) {
      setShown(null);
      return;
    }
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      current.current = target;
      setShown(target);
      return;
    }
    from.current = current.current ?? 0;
    let frame = 0;
    let start = 0;
    const startAt = performance.now() + delayMs;
    const step = (now: number) => {
      if (now < startAt) {
        frame = requestAnimationFrame(step);
        return;
      }
      if (!start) start = now;
      const t = Math.min(1, (now - start) / durationMs);
      const eased = t === 1 ? 1 : 1 - 2 ** (-10 * t);
      const v = t === 1 ? target : from.current + (target - from.current) * eased;
      current.current = v;
      setShown(v);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, durationMs, delayMs]);
  return shown;
}

/** Renders `format(value)` counting up. */
export function CountUp({ value, format, duration, delay }: { value: number | null; format: (v: number | null) => string; duration?: number; delay?: number }) {
  const shown = useCountUp(value, duration, delay);
  return <>{format(shown)}</>;
}

/**
 * Fades and lifts its children in when they scroll into view, once. `delay`
 * staggers siblings. Visible straight away with reduced motion, or where the
 * browser has no IntersectionObserver.
 */
export function Reveal({ children, delay = 0, className = "", as = "div", id }: { children: ReactNode; delay?: number; className?: string; as?: "div" | "section"; id?: string }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.05 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  const Tag = as;
  return (
    <Tag ref={ref} id={id} className={`inv-reveal ${inView ? "is-in" : ""} ${className}`} style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </Tag>
  );
}
