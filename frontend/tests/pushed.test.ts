/**
 * Panels prefer what the socket pushes (lib/pushed.ts): a pushed trade line re-reads the trade list,
 * a burst costs one read per gap, and the poll only slows while the socket is live.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { BURST_MS, backstopMs, isTradeEvent, newestId, throttleDelay } from "../lib/pushed.ts";

const ev = (id: number, type: string | null) => ({ id, type, message: "" });

test("the trigger is the newest matching line", () => {
  const events = [ev(5, "trade.exit"), ev(9, "feed.stale"), ev(7, "order.filled"), ev(3, "trade.entry")];
  assert.equal(newestId(events, isTradeEvent), 7);
  assert.equal(newestId(events), 9);
  assert.equal(newestId([ev(1, "system.info")], isTradeEvent), null);
});

test("only trade lines and fills count as a change to the trade list", () => {
  assert.equal(isTradeEvent(ev(1, "trade.recorded")), true);
  assert.equal(isTradeEvent(ev(1, "order.filled")), true);
  assert.equal(isTradeEvent(ev(1, "order.placed")), false);
  assert.equal(isTradeEvent(ev(1, null)), false);
});

test("the backstop poll slows only while the socket is live", () => {
  assert.equal(backstopMs("live", 30_000), 120_000);
  assert.equal(backstopMs("polling", 30_000), 30_000);
  assert.equal(backstopMs("offline", 30_000), 30_000);
  assert.equal(backstopMs("connecting", 30_000), 30_000);
});

test("a burst of pushed lines costs one read per gap", () => {
  assert.equal(throttleDelay(10_000, 12_000, 5000), 3000);
  assert.equal(throttleDelay(10_000, 16_000, 5000), BURST_MS);
});

test("the first line of a burst waits for the rest of it", () => {
  // The lines arrive as they are printed: a read on the first one missed those a moment behind it.
  assert.equal(throttleDelay(0, 10_000, 5000), BURST_MS);
  assert.ok(BURST_MS >= 100 && BURST_MS <= 500);
});

test("the deck re-reads trades on a pushed trade line, and the journal on any pushed line", () => {
  const deck = readFileSync(new URL("../app/(desk)/desk/page.tsx", import.meta.url), "utf8");
  assert.match(deck, /usePushedTick\(newestId\(events, isTradeEvent\), 1000\)/);
  assert.match(deck, /\[positionKey, chartTick, tradePush, scopeId\]/);
  const journal = readFileSync(new URL("../components/JournalList.tsx", import.meta.url), "utf8");
  assert.match(journal, /usePushedTick\(newestId\(pushed\), 2000\)/);
  assert.match(journal, /backstopMs\(socketLive \? "live" : "polling", 30_000\)/);
});
