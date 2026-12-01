/** The Reports page's side-by-side table cells (lib/metricsTable.ts). */
import assert from "node:assert/strict";
import { test } from "node:test";

import { basisNote, metricCell, spanLabel } from "../lib/metricsTable.ts";

test("cells by kind, and a dash for a figure that does not exist", () => {
  assert.equal(metricCell(13.75, "pct"), "13.75%");
  assert.equal(metricCell(1.625, "ratio"), "1.63");
  assert.equal(metricCell(6, "int"), "6");
  assert.match(metricCell(2500, "money"), /2,500\.00/);
  assert.equal(metricCell(null, "money"), "—");
  assert.equal(metricCell(undefined, "pct"), "—");
});

test("the return basis is stated, or said to be missing", () => {
  assert.match(basisNote({ opening_capital: 40000, opening_capital_date: "2026-10-20" }), /40,000\.00 on 20 Oct 2026/);
  assert.match(basisNote({ opening_capital: null, opening_capital_date: null }), /no return is shown/);
  assert.equal(spanLabel("2026-09-10", "2026-12-01"), "10 Sep 2026 – 01 Dec 2026");
  assert.equal(spanLabel(null, null), "no trades");
});
