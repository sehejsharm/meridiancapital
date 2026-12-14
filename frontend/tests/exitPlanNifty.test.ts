import assert from "node:assert/strict";
import { test } from "node:test";

import { describeNifty } from "../lib/exitPlan.ts";
import type { NiftyExits } from "../lib/types.ts";

const put: NiftyExits = {
  spot: 25898, entry_iv: 0.13, nearest: "previous_day",
  lines: [
    { key: "reverse_breakout", label: "Breakout reversed", level: 26037, armed: true, room: 139, below: false, effect: "far edge" },
    { key: "failed_breakout", label: "Failed breakout", level: 25963.4, armed: true, room: 65.4, below: false, effect: "sigma" },
    { key: "previous_day", label: "Previous-day level lost", level: 25944, armed: true, room: 46, below: false, effect: "level" },
  ],
};

test("the NIFTY lines read nearest first, with the side the close has to cross", () => {
  const v = describeNifty(put);
  assert.deepEqual(v.map((l) => l.key), ["previous_day", "failed_breakout", "reverse_breakout"]);
  assert.equal(v[0].rule, "Sells if NIFTY closes at or above 25,944");
  assert.equal(v[0].room, "46 pts away");
  assert.equal(v[0].nearest, true);
  assert.equal(v[0].tone, "far");
});

test("a line within 25 points is flagged, a line not yet watched waits, and no index price says so", () => {
  const v = describeNifty({
    spot: null, entry_iv: null, nearest: null,
    lines: [
      { key: "previous_day", label: "Previous-day level lost", level: 25700, armed: false, room: 10, below: true, effect: "" },
      { key: "failed_breakout", label: "Failed breakout", level: 25650, armed: true, room: 20, below: true, effect: "" },
      { key: "reverse_breakout", label: "Breakout reversed", level: 25480, armed: true, room: null, below: true, effect: "" },
    ],
  });
  assert.deepEqual(v.map((l) => [l.key, l.tone]), [["failed_breakout", "near"], ["reverse_breakout", "far"], ["previous_day", "waiting"]]);
  assert.equal(v[0].rule, "Sells if NIFTY closes at or below 25,650");
  assert.equal(v[1].room, "no live NIFTY price");
});

test("no lines, nothing to show", () => {
  assert.deepEqual(describeNifty(null), []);
  assert.deepEqual(describeNifty({ spot: 1, entry_iv: null, nearest: null, lines: [] }), []);
});
