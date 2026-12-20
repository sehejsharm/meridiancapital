/**
 * The deck's figures ease to each new value (lib/useCountUp.ts). A new figure arriving mid-easing
 * used to restart from where the previous easing began, so the number jumped back first
 * (49,800 on screen on its way to 50,000, the next figure 50,100: back to 49,500, then up).
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { countUpStart } from "../lib/useCountUp.ts";

test("an easing cut short goes on from the figure on screen", () => {
  assert.equal(countUpStart(49_800, 50_100), 49_800);
});

test("nothing on screen, or a jump too big to animate honestly, shows the figure at once", () => {
  assert.equal(countUpStart(null, 50_000), null);
  assert.equal(countUpStart(Number.NaN, 50_000), null);
  assert.equal(countUpStart(50_000, 60_000), null, "20% is not eased");
  assert.equal(countUpStart(0, 5), null, "from nothing to something is not eased");
});

test("a small move is eased from where it stands", () => {
  assert.equal(countUpStart(50_000, 50_400), 50_000);
  assert.equal(countUpStart(-1_200, -1_150), -1_200);
});
