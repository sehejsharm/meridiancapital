import assert from "node:assert/strict";
import { test } from "node:test";

import { CONFIRM, removalPath, removalWords, type AlgoToRemove, type Removal } from "../lib/removeAlgo.ts";

const algo = (runtime: Partial<AlgoToRemove["runtime"]> = {}): AlgoToRemove =>
  ({ id: "wave", name: "Wave", display_name: null, runtime: { running: false, ...runtime } }) as unknown as AlgoToRemove;
const answer = (more: Partial<Removal> = {}): Removal => ({
  algo_id: "wave", name: "Wave", deletes: ["wave"], versions: 6, running: false, fund: null, blocked: null, asks: [], ...more,
});

test("it says what goes for good, and what stays", () => {
  const w = removalWords(algo(), answer());
  assert.equal(w.blocked, null);
  assert.match(w.gone, /all 6 stored versions of its code\. Nobody can bring them back/);
  assert.match(w.kept, /trades.*P&L.*journal/);
  assert.equal(w.button, "Remove for good");
  assert.match(removalWords(algo(), answer({ versions: 1 })).gone, /the one stored version of its code/);
});

test("one that runs on paper is stopped first, and the button says so", () => {
  const w = removalWords(algo({ running: true, mode: "paper" }), answer({ running: true, deletes: ["wave-shadow", "wave"] }));
  assert.equal(w.button, "Stop and remove for good");
  assert.equal(w.also.length, 2);
  assert.match(w.also[1], /paper twin/);
});

test("one that runs on real money is not removed, whichever server answers", () => {
  const live = algo({ running: true, mode: "live" });
  assert.equal(removalWords(live, answer({ running: true, blocked: "the server's words" })).blocked, "the server's words");
  // A server from before the question would stop it, which sells: the page does not send it there.
  assert.match(removalWords(live, null).blocked ?? "", /real money\. Press Stop first/);
  assert.equal(removalWords(algo({ running: true, mode: "paper" }), null).blocked, null);
  assert.match(removalWords(algo(), null).gone, /every stored version of its code/);
});

test("each question of the server is confirmed in words of its own", () => {
  const w = removalWords(algo(), answer({ fund: "Fund I", asks: [{ key: "trade", text: "a trade may be open" }, { key: "new-one", text: "?" }] }));
  assert.deepEqual(w.asks.map((a) => a.confirm), [CONFIRM.trade, "I understand"]);
  // It leaves a fund that counts nothing of it; one whose books do count it asks instead.
  assert.match(w.also[0], /leaves the fund “Fund I”/);
  assert.equal(removalWords(algo(), answer({ fund: "Fund I", asks: [{ key: "fund", text: "it counts" }] })).also.length, 0);
});

test("what was answered goes with the removal", () => {
  assert.equal(removalPath("wave", []), "/algos/wave");
  assert.equal(removalPath("wave", ["fund", "trade"]), "/algos/wave?yes=fund&yes=trade");
});
