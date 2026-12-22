/** What the card says while a program is selling and exiting (lib/stopState.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { STOP_WAIT_SEC, stopState } from "../lib/stopState.ts";

const running = { running: true, pid: 42, mode: "live" };

test("no stop under way: the button is Stop", () => {
  assert.deepEqual(stopState(running, 1000), { label: "Stop", waiting: false, note: null });
  assert.deepEqual(stopState(undefined, 1000), { label: "Stop", waiting: false, note: null });
});

test("a server older than this field reads as no stop under way", () => {
  assert.equal(stopState({ ...running, stopping: undefined }, 1000).waiting, false);
});

test("while it sells, the card says so and the button waits", () => {
  const s = stopState({ ...running, stopping: { since: 1000, reason: "manual:op" } }, 1012);
  assert.equal(s.label, "Stopping…");
  assert.equal(s.waiting, true);
  assert.match(s.note!, /Stopping for 12s: it sells anything it holds/);
});

test("a stuck program can be reached again, and the card says to check the broker", () => {
  const s = stopState({ ...running, stopping: { since: 1000, reason: "manual:op" } }, 1000 + STOP_WAIT_SEC + 25);
  assert.equal(s.waiting, false);
  assert.equal(s.label, "Stop");
  assert.match(s.note!, /still running/);
  assert.match(s.note!, /Angel One app/);
});

test("once it is down the note goes", () => {
  assert.equal(stopState({ running: false, pid: null, mode: "live", stopping: { since: 1000, reason: "x" } }, 1012).note, null);
});
