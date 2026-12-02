/**
 * Loading, error, empty and ready (lib/resource.ts): a page never states "no trades yet" before it has read the
 * trades, and never leaves "Loading…" up for good after the read failed.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  AnswerStore,
  KEEP_MS,
  errorText,
  initialResource,
  isEmptyValue,
  isStale,
  rejected,
  resolved,
  resourceView,
  startState,
} from "../lib/resource.ts";

test("before any answer the view is loading, never empty", () => {
  const s = initialResource<number[]>();
  assert.equal(resourceView(s), "loading");
  assert.equal(s.loading, true);
});

test("empty only after a successful answer that was empty", () => {
  const s = resolved(initialResource<number[]>(), [], 1);
  assert.equal(resourceView(s), "empty");
  assert.equal(resourceView(resolved(s, [1], 2)), "ready");
  // The page decides what empty means for its shape.
  const t = resolved(initialResource<{ trades: number[]; n: number }>(), { trades: [], n: 0 }, 1);
  assert.equal(resourceView(t), "ready", "an object with keys is data by default");
  assert.equal(resourceView(t, (d) => d.trades.length === 0), "empty");
});

test("a failed first read is an error with its reason, not an endless loading", () => {
  const s = rejected(initialResource<number[]>(), new Error("502 bad gateway"));
  assert.equal(resourceView(s), "error");
  assert.equal(s.error, "502 bad gateway");
  assert.equal(s.loading, false);
});

test("a failed refresh keeps the data on screen, flagged stale", () => {
  const ok = resolved(initialResource<number[]>(), [1, 2], 5);
  const after = rejected(ok, new Error("timeout"));
  assert.equal(resourceView(after), "ready");
  assert.deepEqual(after.data, [1, 2]);
  assert.equal(isStale(after), true);
  assert.equal(isStale(resolved(after, [3], 6)), false, "the next good answer clears it");
});

test("what counts as empty", () => {
  assert.equal(isEmptyValue(null), true);
  assert.equal(isEmptyValue([]), true);
  assert.equal(isEmptyValue({}), true);
  assert.equal(isEmptyValue(""), true);
  assert.equal(isEmptyValue(0), false, "zero is an answer");
  assert.equal(isEmptyValue(false), false);
  assert.equal(errorText("x"), "x");
  assert.equal(errorText(undefined), "could not read this from the server");
});

// ── stale-while-revalidate across route changes ─────────────────────────────

test("a page visited before starts from its last answer, flagged as revalidating", () => {
  const store = new AnswerStore();
  store.set("trades", { trades: [1] }, 1_000);
  const s = startState<{ trades: number[] }>(store.get("trades"), 1_000 + 30_000);
  assert.deepEqual(s.data, { trades: [1] });
  assert.equal(s.loading, false);
  assert.equal(s.revalidating, true);
  assert.equal(resourceView(s), "ready");
  // the fresh read clears the flag
  assert.equal(resolved(s, { trades: [2] }, 40_000).revalidating, undefined);
  // a failed fresh read keeps the data, shows it as stale, and stops saying "updating"
  const failed = rejected(s, new Error("down"));
  assert.equal(failed.revalidating, false);
  assert.equal(isStale(failed), true);
});

test("never another key's answer, nothing too old, nothing from the future", () => {
  const store = new AnswerStore();
  store.set("trades?day=1", [1], 1_000);
  assert.equal(resourceView(startState(store.get("trades?day=2"), 2_000)), "loading");
  assert.equal(resourceView(startState(store.get("trades?day=1"), 1_000 + KEEP_MS + 1)), "loading");
  assert.equal(resourceView(startState(store.get("trades?day=1"), 500)), "loading");
});

test("the store is bounded and can be cleared (sign-out)", () => {
  const store = new AnswerStore(3);
  for (let i = 0; i < 5; i++) store.set(`k${i}`, i, i);
  assert.equal(store.size, 3);
  assert.equal(store.get("k0"), undefined);
  assert.deepEqual(store.get("k4"), { data: 4, at: 4 });
  store.clear();
  assert.equal(store.size, 0);
});
