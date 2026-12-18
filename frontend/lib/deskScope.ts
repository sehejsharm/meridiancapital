import type { Algo } from "@/lib/types";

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
