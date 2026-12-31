"use client";

import { useCallback, useSyncExternalStore } from "react";

/**
 * Whether a CSS media query holds, kept current. For a list that is cards on a phone and a table on a
 * computer: drawing both and hiding one with CSS builds every row twice.
 * False in the HTML the server renders and until the page has started.
 */
export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (changed: () => void) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", changed);
      return () => list.removeEventListener("change", changed);
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches, () => false);
}

/** Tailwind's md and lg, for the lists that change shape there. */
export const FROM_MD = "(min-width: 768px)";
export const FROM_LG = "(min-width: 1024px)";
