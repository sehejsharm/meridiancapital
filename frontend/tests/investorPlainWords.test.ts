/** The partner portal speaks plainly (lib/investor/plainWords.ts): no fund jargon unexplained, figures untouched. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { JARGON, PLAIN } from "../lib/investor/plainWords.ts";

test("every plain label avoids the jargon it replaces and says what it means", () => {
  for (const [key, t] of Object.entries(PLAIN)) {
    assert.ok(!JARGON.test(t.label), `${key}: "${t.label}" is still jargon`);
    assert.ok(t.hint.length > 20 && t.hint.endsWith("."), `${key}: a sentence of what it means`);
    assert.ok(t.term.length > 0, `${key}: the statement's own term, for matching`);
  }
});

test("the portal shows no bare jargon as a label", () => {
  const src = readFileSync(new URL("../components/investor/Portal.tsx", import.meta.url), "utf8");
  for (const old of ["NAV as of", ">High-water mark<", '["Uncalled"', '["Called"', '"Capital account"', "with a high-water mark",
    "Performance fee accrued", "hurdle` :", "last NAV date"]) {
    assert.ok(!src.includes(old), `still shows: ${old}`);
  }
  // Exact figures: the plain words change labels only; amounts still come from the same formatter and fields.
  for (const fig of ["inr(account.hwm, unit)", "account.committed", "account.called", "account.uncalled", "inr(account.perfAccrued, unit)"]) {
    assert.ok(src.includes(fig), `figure ${fig} still shown`);
  }
});
