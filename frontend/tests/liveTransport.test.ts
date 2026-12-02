/**
 * WebSocket-first data: one GET per URL in flight (lib/inflight.ts), the reconnect budget
 * (lib/reconnectBudget.ts), and the guarantee that neither makes the feed staler than before:
 * POLL_MS stays 1500, POLL_STALE_MS 5000, and the fallback reads do not depend on the budget.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { InFlight } from "../lib/inflight.ts";
import {
  BUDGET_ATTEMPTS,
  FIRST_RETRY_MS,
  MAX_BACKOFF_MS,
  ReconnectBudget,
  SLOW_RETRY_MS,
  retryText,
} from "../lib/reconnectBudget.ts";
import { POLL_STALE_MS, STALE_MS, staleLimit } from "../lib/useTickAge.ts";

function deferred<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

test("two panels reading the same endpoint at once send one request", async () => {
  const f = new InFlight();
  let calls = 0;
  const d = deferred<string>();
  const run = () => {
    calls += 1;
    return d.promise;
  };
  const a = f.run("/api/proxy/trades?limit=80", run);
  const b = f.run("/api/proxy/trades?limit=80", run);
  const other = f.run("/api/proxy/equity", async () => "eq");
  d.resolve("trades");
  assert.equal(await a, "trades");
  assert.equal(await b, "trades");
  assert.equal(await other, "eq");
  assert.equal(calls, 1);
  assert.equal(f.size, 0);
  // Once answered, the next read is a new request.
  await f.run("/api/proxy/trades?limit=80", run);
  assert.equal(calls, 2);
});

test("a failed shared read fails both callers and is not kept", async () => {
  const f = new InFlight();
  const boom = () => Promise.reject(new Error("502"));
  const a = f.run("/x", boom);
  const b = f.run("/x", boom);
  await assert.rejects(a);
  await assert.rejects(b);
  assert.equal(f.size, 0);
});

test("apiGet goes through the shared in-flight cache; writes never do", () => {
  const src = readFileSync(new URL("../lib/client-api.ts", import.meta.url), "utf8");
  assert.match(src, /export function apiGet<T>\(path: string\): Promise<T> \{\s*const url = relayUrl\(path\);\s*return reads\.run\(url/);
  assert.doesNotMatch(src, /apiPost[\s\S]{0,200}reads\.run/);
});

test("the retry schedule is unchanged inside the budget: 250 ms doubling to 5 s", () => {
  const b = new ReconnectBudget();
  const t = 1_000_000;
  const delays = [1, 2, 3, 4, 5, 6, 7].map((i) => b.next(t + i).delay);
  assert.deepEqual(delays, [250, 500, 1000, 2000, 4000, 5000, 5000]);
  assert.equal(FIRST_RETRY_MS, 250);
  assert.equal(MAX_BACKOFF_MS, 5000);
  b.opened();
  assert.equal(b.next(t + 10).delay, 250);   // a fresh drop starts again quickly
});

test("past the budget, retries slow to one every 30 s, and recover as attempts age out", () => {
  const b = new ReconnectBudget();
  const t = 2_000_000;
  let last = b.next(t);
  for (let i = 1; i < BUDGET_ATTEMPTS; i++) last = b.next(t + i);
  assert.equal(last.state.exhausted, false);
  assert.equal(last.state.used, BUDGET_ATTEMPTS);
  const over = b.next(t + 100);
  assert.equal(over.delay, SLOW_RETRY_MS);
  assert.equal(over.state.exhausted, true);
  b.opened();
  const later = b.next(t + 6 * 60_000);       // the window has passed
  assert.equal(later.state.exhausted, false);
  assert.equal(later.delay, 250);
});

test("the notice says when the next try is and how much budget is used", () => {
  const b = new ReconnectBudget();
  const now = 3_000_000;
  for (let i = 0; i < 6; i++) b.next(now);
  const { state } = b.next(now);
  assert.equal(retryText(state, now), "next try in 5s · 7 of 20 retries used in 5 min");
  assert.equal(retryText(state, state.nextAt), "trying now · 7 of 20 retries used in 5 min");
  const spent = { ...state, exhausted: true };
  assert.match(retryText(spent, now), /budget spent, retrying every 30s/);
});

test("the feed is never staler than before: POLL_MS 1500, POLL_STALE_MS 5000, polling ignores the budget", () => {
  const src = readFileSync(new URL("../lib/useLive.ts", import.meta.url), "utf8");
  assert.match(src, /export const POLL_MS = 1500;/);
  assert.equal(POLL_STALE_MS, 5000);
  assert.equal(STALE_MS, 3500);
  assert.equal(staleLimit("polling"), 5000);
  // The fallback read interval is POLL_MS, armed whenever the socket drops, before any retry is scheduled.
  assert.match(src, /setInterval\(\(\) => \{\s*if \(document\.visibilityState === "visible"\) void pollOnce\(\);\s*\}, POLL_MS\)/);
  assert.match(src, /startPolling\(\);\s*scheduleRetry\(\);/);
  // The budget only changes the socket's retry delay, never the polling.
  const startPolling = src.slice(src.indexOf("const startPolling"), src.indexOf("const stopPolling"));
  assert.doesNotMatch(startPolling, /budget|retry/i);
});
