"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { initialResource, keptAnswers, rejected, resolved, startState, type ResourceState } from "@/lib/resource";

export interface Resource<T> extends ResourceState<T> {
  /** Read again now (the Retry button). */
  reload: () => void;
}

/**
 * Read something from the server, keep it fresh, and know which of loading / error / empty / ready it is
 * (lib/resource.ts). `key` names what is read: when it changes (another strategy, another date), what was held
 * is dropped and the page shows a skeleton, never the previous answer standing in for the new one.
 *
 *     const trades = useResource(`trades`, () => apiGet<{ trades: TradeRow[] }>("/trades"), { pollMs: 30_000 });
 *     <Async resource={trades} isEmpty={(d) => !d.trades.length} empty="No trades recorded yet.">
 *       {(d) => <Blotter rows={d.trades} />}
 *     </Async>
 */
export function useResource<T>(
  key: string | null,
  fetcher: () => Promise<T>,
  opts: { pollMs?: number } = {},
): Resource<T> {
  // A page visited before in this session starts from its last answer, flagged as revalidating, and
  // reads again at once (stale-while-revalidate); a first visit starts from a skeleton.
  const [state, setState] = useState<ResourceState<T>>(() => (key === null ? initialResource<T>() : startState<T>(keptAnswers.get(key), Date.now())));
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const seq = useRef(0);
  const { pollMs } = opts;

  const run = useCallback(() => {
    if (key === null) return;
    const mine = ++seq.current;
    fetcherRef
      .current()
      .then((data) => {
        if (mine !== seq.current) return;
        const now = Date.now();
        keptAnswers.set(key, data, now);
        setState((prev) => resolved(prev, data, now));
      })
      .catch((err: unknown) => {
        if (mine === seq.current) setState((prev) => rejected(prev, err));
      });
  }, [key]);

  useEffect(() => {
    setState(key === null ? initialResource<T>() : startState<T>(keptAnswers.get(key), Date.now()));
    if (key === null) return;
    if (pollMs) {
      const stop = pollWhileVisible(run, pollMs);
      return () => {
        seq.current++;
        stop();
      };
    }
    run();
    return () => {
      seq.current++;
    };
  }, [key, pollMs, run]);

  const reload = useCallback(() => {
    setState((prev) => (prev.data === undefined ? { ...prev, error: null, loading: true } : prev));
    run();
  }, [run]);

  return { ...state, reload };
}
