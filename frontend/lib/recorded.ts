"use client";

import { useEffect, useState } from "react";

import { apiGet } from "@/lib/client-api";
import { useLiveFeed } from "@/lib/LiveContext";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { dateTimeLabel } from "@/lib/format";
import type { Snapshot } from "@/lib/types";

/**
 * The desk's snapshot, and whether it is live.
 *
 * With nothing running the server keeps sending the last snapshot any
 * algorithm published, so the boxes show the last recorded state instead of
 * dashes. It is live only while the process that published it still runs —
 * everything drawn from it says "last recorded" otherwise.
 */
export function useDeskSnapshot(): { snapshot: Snapshot | null; live: boolean } {
  const { snapshot, status } = useLiveFeed();
  const pid = snapshot?.engine?.pid ?? null;
  const live =
    pid != null && Boolean(status?.fleet?.algos?.some((a) => a.running && a.pid === pid));
  return { snapshot, live };
}

/** When a figure was recorded, in the desk's standard format: "06 Nov 2026, 15:24". */
export function recordedAt(ts: string | null | undefined): string {
  return dateTimeLabel(ts);
}

/**
 * One algorithm's own snapshot, for its own desk.
 *
 * The live socket carries the desk's headline algorithm (the real-money one).
 * When that is the algorithm asked for, its pushes are used as they arrive;
 * any other algorithm's snapshot is read from the server every few seconds,
 * so a paper algorithm's figures never stand in for the real-money one's.
 */
export function useAlgoSnapshot(
  algoId: string | null,
  pid: number | null,
  running: boolean,
): { snapshot: Snapshot | null; live: boolean } {
  const { snapshot: pushed } = useLiveFeed();
  const [own, setOwn] = useState<{ id: string; snap: Snapshot | null } | null>(null);
  const fromSocket = pid != null && pushed?.engine?.pid === pid;
  useEffect(() => {
    if (!algoId || fromSocket) return;
    let gone = false;
    const stop = pollWhileVisible(() => {
      apiGet<{ snapshot: Snapshot | null }>(`/snapshot?algo=${encodeURIComponent(algoId)}`)
        .then((r) => {
          // A server older than ?algo= answers with the headline algorithm's
          // snapshot: while this one runs, anything not from its process is dropped.
          const snap = r.snapshot ?? null;
          const mine = !running || pid == null || snap?.engine?.pid === pid;
          if (!gone) setOwn({ id: algoId, snap: mine ? snap : null });
        })
        .catch(() => undefined);
    }, 5_000);
    return () => { gone = true; stop(); };
  }, [algoId, fromSocket, pid, running]);
  const snapshot = fromSocket ? pushed : own && own.id === algoId ? own.snap : null;
  const live = running && pid != null && snapshot?.engine?.pid === pid;
  return { snapshot: snapshot ?? null, live };
}
