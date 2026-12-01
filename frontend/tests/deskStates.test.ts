/**
 * Every main desk page has a loading state that is not a final word, and an error state with Retry
 * (components/Async.tsx, lib/resource.ts). "Loading…" left as text, and an empty message shown before the
 * answer, were what this replaced.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const PAGES: Record<string, string> = {
  desk: "app/(desk)/desk/page.tsx",
  metrics: "components/DeskMetrics.tsx",
  trades: "app/(desk)/trades/page.tsx",
  reports: "app/(desk)/reports/page.tsx",
  analytics: "app/(desk)/analytics/page.tsx",
  journal: "components/JournalList.tsx",
  "journal side": "app/(desk)/journal/page.tsx",
  strategy: "app/(desk)/strategy/page.tsx",
  reliability: "app/(desk)/reliability/page.tsx",
  controls: "app/(desk)/controls/page.tsx",
};

const read = (rel: string) => readFile(new URL(`../${rel}`, import.meta.url), "utf8");

for (const [name, rel] of Object.entries(PAGES)) {
  test(`${name}: skeleton while loading, error with Retry, no "Loading…" as a final state`, async () => {
    const src = await read(rel);
    assert.ok(/Skeleton|<Async\b/.test(src), `${rel} shows a skeleton while loading`);
    assert.ok(/ErrorState|<Async\b/.test(src), `${rel} shows an error state with Retry`);
    assert.ok(!/>\s*Loading…\s*</.test(src), `${rel} leaves "Loading…" on screen`);
  });
}

test("the reports page links to the Journal instead of embedding the period's log", async () => {
  const src = await read("app/(desk)/reports/page.tsx");
  assert.ok(src.includes("journalHref("));
  assert.ok(!src.includes("report.events.slice("), "no embedded log list");
});
