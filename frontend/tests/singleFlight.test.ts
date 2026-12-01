/**
 * One request out at a time (lib/singleFlight.ts): the desk's fallback poll every
 * 1.5 s, the chain and flow polls and the panel polls never stack requests on a
 * slow link, and a refresh after a control action is never lost to one in flight.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { singleFlight } from "../lib/singleFlight.ts";
import { tickAge, DEAD_MS, STALE_MS } from "../lib/useTickAge.ts";

function deferred() {
  let resolve!: () => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<void>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
const settle = () => new Promise((r) => setImmediate(r));

test("a poll that fires while one is out sends nothing", async () => {
  const out: ReturnType<typeof deferred>[] = [];
  const poll = singleFlight(() => { const d = deferred(); out.push(d); return d.promise; });
  void poll();
  void poll();
  void poll();
  assert.equal(out.length, 1, "three ticks of a slow poll: one request");
  out[0].resolve();
  await settle();
  void poll();
  assert.equal(out.length, 2, "the next tick after it lands reads again");
});

test("a refresh during a read gets one more read after it, however many arrive", async () => {
  const out: ReturnType<typeof deferred>[] = [];
  const poll = singleFlight(() => { const d = deferred(); out.push(d); return d.promise; });
  void poll();
  void poll(true);
  void poll(true);
  assert.equal(out.length, 1);
  out[0].resolve();
  await settle();
  assert.equal(out.length, 2, "the read that may predate the action is followed by one that does not");
  out[1].resolve();
  await settle();
  assert.equal(out.length, 2, "and no more");
});

test("a failed read does not wedge the poll", async () => {
  let calls = 0;
  const poll = singleFlight(async () => { calls += 1; throw new Error("network"); });
  await assert.rejects(poll());
  await assert.rejects(poll());
  assert.equal(calls, 2);
});

test("the feed's age reads the same at any clock", () => {
  assert.deepEqual(tickAge(null, STALE_MS, 10_000), { ageMs: null, state: "dead" });
  assert.equal(tickAge(10_000, STALE_MS, 10_000 + STALE_MS).state, "fresh");
  assert.equal(tickAge(10_000, STALE_MS, 10_001 + STALE_MS).state, "stale");
  assert.equal(tickAge(10_000, STALE_MS, 10_001 + DEAD_MS).state, "dead");
  assert.equal(tickAge(10_000, STALE_MS, 9_000).ageMs, 0, "a clock behind the update is not a negative age");
});
