"use client";

import { memo, useEffect, useState } from "react";

import { MarketLiquidity } from "@/components/MarketLiquidity";
import { OptionChain } from "@/components/OptionChain";
import { OptionFlow } from "@/components/OptionFlow";
import { apiGet } from "@/lib/client-api";
import type { FlowPayload } from "@/lib/flow";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { singleFlight } from "@/lib/singleFlight";
import type { ChainPayload } from "@/lib/types";

const CHAIN_EVERY_MS = 15_000;
const FLOW_EVERY_MS = 30_000;   // the flow moves a minute at a time

/**
 * Option flow, then liquidity and volume, then the chain: one chain request serves all three. While programs trade, the
 * chain is one program's own contract: ``algo`` asks for this desk's, so another one's trade (on paper, say) never
 * stands here as this program's (undefined: not known yet, so nothing is read; null: there is none).
 */
function ChainSectionPanel({ algo }: { algo: string | null | undefined }) {
  const [chain, setChain] = useState<ChainPayload | null>(null);
  const [chainError, setChainError] = useState<string | null>(null);
  const [flow, setFlow] = useState<FlowPayload | null>(null);
  const [flowError, setFlowError] = useState<string | null>(null);

  useEffect(() => {
    if (algo === undefined) return;
    let alive = true;
    setChain(null);
    // One request of each kind at a time (lib/singleFlight.ts): a slow answer can then never land
    // after a newer one and put an older chain back on the screen.
    const loadChain = singleFlight(() =>
      apiGet<ChainPayload>(`/market/chain${algo ? `?algo=${encodeURIComponent(algo)}` : ""}`)
        .then((c) => { if (alive) { setChain(c); setChainError(null); } })
        .catch((e) => { if (alive) setChainError(e instanceof Error ? e.message : "chain unavailable"); }),
    );
    const loadFlow = singleFlight(() =>
      apiGet<FlowPayload>("/market/flow")
        .then((f) => { if (alive) { setFlow(f); setFlowError(null); } })
        .catch((e) => { if (alive) setFlowError(e instanceof Error ? e.message : "not on this server yet"); }),
    );
    const stopChain = pollWhileVisible(() => void loadChain(), CHAIN_EVERY_MS);
    const stopFlow = pollWhileVisible(() => void loadFlow(), FLOW_EVERY_MS);
    return () => {
      alive = false;
      stopChain();
      stopFlow();
    };
  }, [algo]);

  const noChain = chain && !chain.available ? chain : null;
  return (
    <>
      <OptionFlow
        flow={noChain ? { available: false, reason: noChain.reason } : flowError && !flow ? { available: false, reason: "Option flow is not on this server yet: update the server to switch it on." } : flow}
        spot={chain?.spot ?? null}
        atm={chain?.atm ?? null}
        error={null}
      />
      <MarketLiquidity chain={chain} error={chainError} />
      <OptionChain feed={{ chain, error: chainError }} />
    </>
  );
}

/** Memoised: the deck redraws with every engine tick, and nothing this panel shows comes from it. */
export const ChainSection = memo(ChainSectionPanel);
