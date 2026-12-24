/** What the card says while a program is selling and exiting (lib/stopState.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { STOP_WAIT_SEC, noSale, staysDown, stopState } from "../lib/stopState.ts";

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

test("an armed program that ended with an error is not announced for 09:05", () => {
  const down = { running: false, pid: null, mode: "live", last_exit_code: -9 };
  assert.equal(staysDown({ enabled: true, runtime: down }, 0), true);
  assert.equal(staysDown({ enabled: true, runtime: down }, 5), false);                                // started again by itself
  assert.equal(staysDown({ enabled: true, runtime: down }, undefined), false);                        // status not read yet
  assert.equal(staysDown({ enabled: false, runtime: down }, 0), false);                               // off, and says so
  assert.equal(staysDown({ enabled: true, runtime: { ...down, last_exit_code: 0 } }, 0), false);
  assert.equal(staysDown({ enabled: true, runtime: { ...down, last_exit_code: null } }, 0), false);
  assert.equal(staysDown({ enabled: true, runtime: { ...down, running: true } }, 0), false);
});

test("once it is down the note goes", () => {
  assert.equal(stopState({ running: false, pid: null, mode: "live", stopping: { since: 1000, reason: "x" } }, 1012).note, null);
});

test("a stop that booked no sale is a problem, not good news", () => {
  const detail = "Stopped. No sale of NIFTY29DEC2625500CE (65 qty) is on record";
  assert.equal(noSale({ ok: true, open_trade: "NIFTY29DEC2625500CE", detail }), detail);
  assert.match(noSale({ ok: true, open_trade: "NIFTY29DEC2625500CE" })!, /check the Angel One app now/);
});

test("a sale that was booked, nothing held, and a server older than the field say nothing", () => {
  for (const a of [{ ok: true, open_trade: null, detail: "stopped" }, { ok: true, detail: "stopped" }, undefined, null, "ok"]) {
    assert.equal(noSale(a), null);
  }
});
