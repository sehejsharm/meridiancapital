"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Eases a number towards its target so figures glide rather than jump.
 *
 * Purely presentational: the value shown always converges on the real one, and
 * it snaps immediately for a change large enough that animating it would be
 * misleading about how fast the market actually moved.
 */
/**
 * Where an easing towards `target` starts: the figure on screen now, or null to show `target` at
 * once (nothing on screen yet, or a change too large to animate honestly).
 *
 * From the figure on screen, not from where the last easing began: a new figure that arrived
 * mid-way used to restart from the older start, so the number jumped back before climbing again.
 */
export function countUpStart(onScreen: number | null, target: number): number | null {
  if (onScreen === null || !Number.isFinite(onScreen)) return null;
  if (Math.abs(target - onScreen) > Math.max(1, Math.abs(onScreen) * 0.05)) return null;
  return onScreen;
}

export function useCountUp(target: number | null, durationMs = 450): number | null {
  const [display, setDisplay] = useState<number | null>(target);
  const frame = useRef<number | null>(null);
  // The figure on screen now, kept frame by frame: an easing cut short by a new figure goes on from here.
  const shown = useRef<number | null>(target);
  const started = useRef(0);

  useEffect(() => {
    if (target === null) {
      shown.current = null;
      setDisplay(null);
      return;
    }
    const start = countUpStart(shown.current, target);
    if (start === null || start === target) {
      shown.current = target;
      setDisplay(target);
      return;
    }
    started.current = performance.now();

    const step = (now: number) => {
      const t = Math.min(1, (now - started.current) / durationMs);
      const eased = 1 - (1 - t) ** 3;
      const value = t < 1 ? start + (target - start) * eased : target;
      shown.current = value;
      setDisplay(value);
      if (t < 1) frame.current = requestAnimationFrame(step);
    };
    frame.current = requestAnimationFrame(step);
    return () => {
      if (frame.current) cancelAnimationFrame(frame.current);
    };
  }, [target, durationMs]);

  return display;
}

/** "up" | "down" | null for the most recent change — drives flash colouring. */
export function useDirection(value: number | null, resetMs = 900): "up" | "down" | null {
  const [dir, setDir] = useState<"up" | "down" | null>(null);
  const prev = useRef<number | null>(value);

  useEffect(() => {
    if (value === null || prev.current === null || value === prev.current) {
      prev.current = value;
      return;
    }
    setDir(value > prev.current ? "up" : "down");
    prev.current = value;
    const t = setTimeout(() => setDir(null), resetMs);
    return () => clearTimeout(t);
  }, [value, resetMs]);

  return dir;
}
