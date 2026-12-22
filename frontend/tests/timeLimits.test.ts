import assert from "node:assert/strict";
import { test } from "node:test";

import { NoAnswer, answerWithin, readLimitMs, relayLimitMs } from "../lib/timeLimits.ts";

const ok = new Response("{}");
/** A fetch() that never answers, and ends when it is told to, as the browser's does. */
const hangs = (signal: AbortSignal) =>
  new Promise<Response>((_, reject) => signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));

test("an action is never cut short; a polled read fails fast; a report gets two minutes", () => {
  assert.equal(relayLimitMs("POST", ["algos", "og", "stop"]), 290_000);
  assert.equal(relayLimitMs("GET", ["snapshot"]), 30_000);
  for (const slow of [["reports"], ["logs.csv"], ["algos", "og", "diff"], ["algos", "og", "shadow"], ["fund", "x"]]) {
    assert.equal(relayLimitMs("GET", slow), 120_000, slow.join("/"));
  }
});

test("the browser waits longer than the relay, so that the relay's own answer is the one shown", () => {
  assert.equal(readLimitMs("/api/proxy/snapshot?algo=og"), 40_000);
  assert.equal(readLimitMs("/api/proxy/reports?from=2026-01-01"), 130_000);
  assert.equal(readLimitMs("/api/proxy/algos/og/diff?a=1&b=2"), 130_000);
  assert.equal(readLimitMs("/api/session"), 40_000);
});

test("a read that nobody answers ends, with words for the reader", async () => {
  await assert.rejects(answerWithin(20, hangs), (e: unknown) => e instanceof NoAnswer && /no answer within 0 s/.test(e.message));
});

test("an answer in time is handed over, and its body is not cut short afterwards", async () => {
  let given: AbortSignal | undefined;
  const res = await answerWithin(20, async (signal) => ((given = signal), ok));
  await new Promise((r) => setTimeout(r, 40));
  assert.equal(res, ok);
  assert.equal(given?.aborted, false);
});

test("any other failure is the caller's own", async () => {
  await assert.rejects(answerWithin(1000, async () => Promise.reject(new TypeError("Failed to fetch"))), TypeError);
});
