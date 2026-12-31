import type { Algo } from "@/lib/types";

import { validAlgoId } from "./algoSelection.ts";

/** The desk opened with no ?algo=: the real-money algorithm's. The running live
 *  one, else the one set to live, else the first registered. */
export function homeAlgo(list: Algo[]): Algo | null {
  return (
    list.find((a) => a.runtime.running && a.runtime.mode === "live") ??
    list.find((a) => a.mode === "live") ??
    list[0] ??
    null
  );
}

/** The desk this browser's Deck showed last: an algorithm's id, not a figure. */
export const LAST_DESK_KEY = "meridian_last_desk";

/**
 * Whose figures the Deck asks for while the list of algorithms is still on its way: the desk named in the
 * address, else the one shown last. It only starts the reads earlier (they went out one trip to the server
 * later, after the list); the page draws none of them until the list has named the desk.
 */
export function deskToAskFor(asked: string | null, storage: Pick<Storage, "getItem"> | null = safeStorage()): string | null {
  if (asked !== null) return validAlgoId(asked) ? asked : null;
  try {
    const last = storage?.getItem(LAST_DESK_KEY) ?? null;
    return validAlgoId(last) ? last : null;
  } catch {
    return null;
  }
}

/** Kept only for /desk itself: a desk opened by name is asked for by that name. */
export function rememberDesk(id: string, storage: Pick<Storage, "getItem" | "setItem"> | null = safeStorage()): void {
  try {
    if (validAlgoId(id) && storage?.getItem(LAST_DESK_KEY) !== id) storage?.setItem(LAST_DESK_KEY, id);
  } catch {
    /* storage blocked: the Deck asks one trip later, as it always did */
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}
