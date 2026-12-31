/**
 * Long lists are drawn once and grow as they are read (lib/growing.ts, components/GrowingList.tsx): a year of trades,
 * drawn twice (cards and a hidden table), held a phone for 1.6 seconds before the first one showed.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { FIRST_ROWS, MORE_ROWS, grown, moreLabel } from "../lib/growing.ts";

test("a list grows by steps and stops at its end", () => {
  let drawn = FIRST_ROWS;
  const seen = [drawn];
  while (drawn < 523) seen.push((drawn = grown(drawn, 523)));
  assert.equal(seen.at(-1), 523);
  assert.equal(seen.length, 1 + Math.ceil((523 - FIRST_ROWS) / MORE_ROWS));
  assert.equal(grown(523, 523), 523);
  assert.equal(grown(40, 7), 7, "a filter left fewer");
  assert.equal(grown(0, 0), 0);
});

test("the button says how many are left", () => {
  assert.equal(moreLabel(40, 523), "Show more (483 left)");
  assert.equal(moreLabel(40, 100_040), "Show more (1,00,000 left)");
});

test("the long lists draw one shape, never both", () => {
  for (const [file, list] of [
    ["app/(desk)/trades/page.tsx", "list.rows.map("],
    ["app/(desk)/reports/page.tsx", "trades.rows.map("],
    ["components/SlippageCard.tsx", "rows.map("],
  ]) {
    const src = readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
    assert.equal(src.split(list).length - 1, 2, `${file}: cards and a table`);
    assert.ok(src.includes("{!wide && (") && src.includes("{wide && ("), `${file}: one or the other`);
    assert.ok(!/<ul[^>]*(md|lg):hidden/.test(src) && !/hidden (md|lg):block/.test(src), `${file}: not both with one hidden by CSS`);
    assert.ok(src.includes("<MoreRows list={"), `${file}: the rest can be reached`);
  }
});

test("printing draws the whole list", () => {
  const src = readFileSync(new URL("../components/GrowingList.tsx", import.meta.url), "utf8");
  assert.ok(src.includes('addEventListener("beforeprint"') && src.includes("flushSync(() => setCount(total))"));
});
