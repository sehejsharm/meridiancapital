/**
 * Loading, error, empty and ready (lib/resource.ts): a page never states "no trades yet" before it has read the
 * trades, and never leaves "Loading…" up for good after the read failed.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  errorText,
  initialResource,
  isEmptyValue,
  isStale,
  rejected,
  resolved,
  resourceView,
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
