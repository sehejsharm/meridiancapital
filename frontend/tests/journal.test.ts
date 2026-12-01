/** The Journal's filters, paging, collapsed groups and windowed list (lib/journal.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  appendPage,
  eventsPath,
  groupKey,
  groupSpan,
  journalHref,
  lineCount,
  mergeFirstPage,
  parseJournalParams,
  windowSlice,
} from "../lib/journal.ts";
import type { EventRow } from "../lib/types.ts";

const ev = (o: Partial<EventRow>): EventRow => ({
  id: 1, ts: "2026-11-30T10:00:00", level: "info", source: "program", message: "m", extra: null,
  algo_id: "og", type: "program.output", fp: null, ...o,
});

test("the Reports page links to the Journal with its period, and the Journal reads it back", () => {
  const href = journalHref({ from: "2026-11-01", to: "2026-11-30", algo: "og" });
  assert.equal(href, "/journal?from=2026-11-01&to=2026-11-30&algo=og");
  assert.deepEqual(parseJournalParams(href.split("?")[1]), { from: "2026-11-01", to: "2026-11-30", algo: "og" });
  assert.equal(journalHref({}), "/journal");
  assert.deepEqual(parseJournalParams("?from=bad&type=order&type=x;y&severity=error&severity=nope&q=%20ITM%20"), {
    types: ["order"], severity: ["error"], q: "ITM",
  });
});

test("one page's API path carries every filter and the cursor", () => {
  const path = eventsPath(
    { algo: "og", from: "2026-11-01", to: "2026-11-02", types: ["order", "risk.kill_switch"], severity: ["error"], q: "no ITM" },
    { group: true, cursor: 900, limit: 50 },
  );
  const p = new URLSearchParams(path.split("?")[1]);
  assert.equal(path.split("?")[0], "/events");
  assert.equal(p.get("algo"), "og");
  assert.equal(p.get("date_from"), "2026-11-01");
  assert.equal(p.get("date_to"), "2026-11-02");
  assert.deepEqual(p.getAll("type"), ["order", "risk.kill_switch"]);
  assert.deepEqual(p.getAll("severity"), ["error"]);
  assert.equal(p.get("q"), "no ITM");
  assert.equal(p.get("group"), "1");
  assert.equal(p.get("before_id"), "900");
  assert.equal(p.get("limit"), "50");
  assert.equal(new URLSearchParams(eventsPath({}, { fp: "abcd", raw: true }).split("?")[1]).get("raw"), "1");
});

test("a collapsed group keeps its identity as repeats arrive", () => {
  const a = ev({ id: 10, fp: "f1", type: "signal.skipped", count: 4 });
  const b = ev({ id: 25, fp: "f1", type: "signal.skipped", count: 9 });
  assert.equal(groupKey(a), groupKey(b));
  assert.notEqual(groupKey(ev({ id: 10 })), groupKey(ev({ id: 11 })), "a line that never collapses is itself");
  const merged = mergeFirstPage([a, ev({ id: 5 })], [b, ev({ id: 30 })]);
  assert.deepEqual(merged.map((e) => e.id), [30, 25, 5]);
  assert.equal(merged.find((e) => e.id === 25)?.count, 9);
  assert.deepEqual(appendPage([b], [a, ev({ id: 3 })]).map((e) => e.id), [25, 3], "no group twice across pages");
});

test("a group reads as its count and time span", () => {
  const t = (ts: string) => ts.slice(11, 16);
  const g = ev({ count: 212, first_ts: "2026-11-30T09:15:00", last_ts: "2026-11-30T15:24:00" });
  assert.equal(lineCount(g), 212);
  assert.equal(groupSpan(g, t), "×212 · 09:15–15:24");
  assert.equal(groupSpan(ev({}), t), "");
});

test("the windowed list renders only the rows near the viewport, keeping the full height", () => {
  const heights = Array.from({ length: 1000 }, () => 50);
  const w = windowSlice(heights, 5000, 500, 2);
  assert.equal(w.total, 50_000);
  assert.equal(w.start, 98);
  assert.equal(w.end, 112);
  assert.equal(w.offset, 98 * 50);
  const top = windowSlice(heights, 0, 500, 2);
  assert.equal(top.start, 0);
  assert.equal(top.offset, 0);
  // Variable heights (an expanded group is taller).
  const mixed = [50, 300, 50, 50];
  const m = windowSlice(mixed, 320, 60, 0);
  assert.equal(m.start, 1);
  assert.equal(m.offset, 50);
  assert.deepEqual(windowSlice([], 0, 500), { start: 0, end: 0, offset: 0, total: 0 });
});
