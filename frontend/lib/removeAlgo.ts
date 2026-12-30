import type { Algo } from "@/lib/types";

/**
 * Removing an algorithm: what the owner is told before it, and what is asked. The server decides (GET
 * /algos/{id}/removal says what would go and what stands in the way); this turns its answer into the dialog's words.
 * Pure: the tests import it.
 */
export interface Removal {
  algo_id: string;
  name: string;
  /** The registrations that go: its own, and its paper twin's when it has one. */
  deletes: string[];
  /** Stored versions of its code. */
  versions: number;
  running: boolean;
  fund: string | null;
  /** Why it cannot be removed now (it runs on real money); null when it can. */
  blocked: string | null;
  asks: { key: string; text: string }[];
}

/** What the owner confirms, per question the server asks. */
export const CONFIRM: Record<string, string> = {
  trade: "I looked in the Angel One app: this trade is not open any more",
  fund: "The fund may keep this account at its last value",
};

export type AlgoToRemove = Pick<Algo, "id" | "name" | "display_name" | "runtime">;

export interface RemovalWords {
  /** Set: it cannot be removed now, and this says why and what to do. */
  blocked: string | null;
  gone: string;
  kept: string;
  /** What else happens. */
  also: string[];
  asks: { key: string; text: string; confirm: string }[];
  button: string;
}

/**
 * `what` is null while the server has not said, and for good on a server from before it could: then the one rule that
 * cannot wait for it is applied here, because that server stops a run on real money, which sells what it holds.
 */
export function removalWords(algo: AlgoToRemove, what: Removal | null): RemovalWords {
  const name = algo.display_name || algo.name;
  const running = what ? what.running : Boolean(algo.runtime?.running);
  const live = Boolean(algo.runtime?.running) && algo.runtime?.mode === "live";
  const n = what?.versions ?? null;
  const also: string[] = [];
  if (running) also.push("It is running on paper now: it is stopped first.");
  if (what && what.deletes.length > 1) also.push("Its paper twin (the shadow run) goes with it.");
  if (what?.fund && !what.asks.some((a) => a.key === "fund")) also.push(`It leaves the fund “${what.fund}”, whose books hold no money of it.`);
  return {
    blocked: what?.blocked ?? (!what && live ? `${name} is running on real money. Press Stop first: it sells what it holds and ends. Then remove it.` : null),
    gone: `${name} and ${n === null ? "every stored version" : n === 1 ? "the one stored version" : `all ${n} stored versions`} of its code. Nobody can bring them back, so keep your own copy of the file.`,
    kept: "Its trades, its P&L, its balances and its journal.",
    also,
    asks: (what?.asks ?? []).map((a) => ({ ...a, confirm: CONFIRM[a.key] ?? "I understand" })),
    button: running ? "Stop and remove for good" : "Remove for good",
  };
}

/** The address the removal is sent to: with the questions that were answered. */
export function removalPath(algoId: string, yes: string[]): string {
  const q = new URLSearchParams(yes.map((k) => ["yes", k] as [string, string])).toString();
  return `/algos/${encodeURIComponent(algoId)}${q ? `?${q}` : ""}`;
}
