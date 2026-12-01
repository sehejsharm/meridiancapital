"use client";

import { useEffect, useState, type RefObject } from "react";

/**
 * True once the element has come within `margin` of the screen, and true from
 * then on. Heavy client code (the chart library, a third-party embed) waits for
 * it: on a phone the deck's charts sit screens below the fold, and loading them
 * up front competes with the figures the page was opened for. On a desktop they
 * are in view at once, so nothing changes there.
 */
export function useNearViewport(ref: RefObject<Element | null>, margin = "400px 0px"): boolean {
  const [near, setNear] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (!node || near) return;
    if (typeof IntersectionObserver === "undefined") {
      setNear(true);
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setNear(true);
          io.disconnect();
        }
      },
      { rootMargin: margin },
    );
    io.observe(node);
    return () => io.disconnect();
  }, [ref, margin, near]);

  return near;
}
