"use client";

import { useEffect, useRef, useState } from "react";

import { throttleDelay } from "@/lib/pushed";

/**
 * A counter that goes up when `trigger` changes (a newer pushed line), at most once per `gapMs`
 * (the last change in a burst always gets its read). Put it in a reading effect's dependencies.
 * The first value of `trigger` (what the socket's hello carried) does not count.
 */
export function usePushedTick(trigger: number | null, gapMs: number): number {
  const [tick, setTick] = useState(0);
  const seen = useRef<number | null>(null);
  const started = useRef(false);
  const last = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!started.current) {
      started.current = true;
      seen.current = trigger;
      return;
    }
    if (trigger === null || trigger === seen.current) return;
    seen.current = trigger;
    if (timer.current) return; // already scheduled: that read will see this line too
    timer.current = setTimeout(() => {
      timer.current = null;
      last.current = Date.now();
      setTick((t) => t + 1);
    }, throttleDelay(last.current, Date.now(), gapMs));
  }, [trigger, gapMs]);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  return tick;
}
