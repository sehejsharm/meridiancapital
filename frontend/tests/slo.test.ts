/** The Reliability page's service levels and open critical alerts (lib/reliability.ts). */
import assert from "node:assert/strict";
import test from "node:test";

import { latencyTone, msText, reminderText, targetTone, topGroups } from "../lib/reliability.ts";

test("availability and freshness against their targets", () => {
  assert.equal(targetTone(99.9, 99.5), "good");
  assert.equal(targetTone(99.0, 99.5), "warning");
  assert.equal(targetTone(97, 99.5), "critical");
  assert.equal(targetTone(null, 99.5), "neutral");
});

test("latency against its target", () => {
  assert.equal(latencyTone(120, 800), "good");
  assert.equal(latencyTone(1200, 800), "warning");
  assert.equal(latencyTone(2000, 800), "critical");
  assert.equal(msText(12.4), "12 ms");
  assert.equal(msText(1530), "1.5 s");
  assert.equal(msText(null), "—");
});

test("the busiest route groups first", () => {
  const g = (group: string, requests: number) => ({ group, requests, errors: 0, availability_pct: 100, p50_ms: 1, p95_ms: 2 });
  assert.deepEqual(topGroups([g("b", 1), g("a", 9), g("c", 9)], 2).map((x) => x.group), ["a", "c"]);
});

test("an open alert says how many reminders went and when the next is", () => {
  const policy = { renotify_min: 15, max_renotify: 8 };
  assert.equal(reminderText({ renotified: 2, escalated: true, next_reminder_ts: "2026-11-20T10:45:00" }, policy),
    "2 of 8 reminders sent · escalated · next at 10:45 IST");
  assert.equal(reminderText({ renotified: 8, escalated: true, next_reminder_ts: null }, policy),
    "8 of 8 reminders sent · escalated · no more reminders");
  assert.equal(reminderText({ renotified: 0, escalated: false }, { renotify_min: 0, max_renotify: 8 }), "reminders off");
});
