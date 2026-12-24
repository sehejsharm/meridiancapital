import assert from "node:assert/strict";
import { test } from "node:test";

import { lossExitsCount, type LossExits } from "../lib/lossExits.ts";

const check = (over: Partial<LossExits>): LossExits => ({
  since: "2026-11-11", trades: 12, sold: 3, no_path: 0, as_sold: -900, held_on: 600, difference: 1500,
  v18_better: 2, needed: 280, enough: false, ...over,
});

test("the line says what the comparison rests on", () => {
  assert.equal(lossExitsCount(check({})), "Since 11 Nov 2026 the program has closed 12 trades itself, 3 of them early.");
  assert.equal(lossExitsCount(check({ trades: 1, sold: 1 })), "Since 11 Nov 2026 the program has closed 1 trade itself, 1 of them early.");
});

test("trades left out are said, not hidden", () => {
  assert.equal(
    lossExitsCount(check({ no_path: 2 })),
    "Since 11 Nov 2026 the program has closed 12 trades itself, 3 of them early. Left out: 2 trades sold early on a day whose prices were not kept.",
  );
});

test("with nothing to compare it says why", () => {
  assert.equal(
    lossExitsCount(check({ since: null, trades: 0, sold: 0 })),
    "None of the exits added after v18 has sold a real-money trade yet, so there is nothing to compare.",
  );
  assert.equal(
    lossExitsCount(check({ trades: 4, sold: 0, no_path: 1 })),
    "Nothing to compare yet: 1 trade sold early on a day whose prices were not kept.",
  );
});
