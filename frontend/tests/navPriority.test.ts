/**
 * The desk's section rail (lib/navPriority.ts, components/AppShell.tsx): what does not fit goes
 * behind More, the page you are on is flagged there, Controls is never hidden, and the status badges
 * on the right never shrink.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { isActivePath, railMore, sameSet } from "../lib/navPriority.ts";

const NAV = [
  { href: "/desk", label: "Deck" },
  { href: "/metrics", label: "Metrics" },
  { href: "/replay", label: "Replay" },
  { href: "/reliability", label: "Reliability" },
];

test("More holds the sections that did not fit, in order, and flags the page you are on", () => {
  const m = railMore(NAV, new Set(["/reliability", "/replay"]), "/reliability", false);
  assert.deepEqual(m.items.map((i) => i.href), ["/replay", "/reliability"]);
  assert.equal(m.active, true);
  assert.equal(m.show, true);
  assert.equal(railMore(NAV, new Set(["/replay"]), "/desk", false).active, false);
});

test("More is there for 'Switch algorithm' when there is a choice, and absent otherwise", () => {
  assert.equal(railMore(NAV, new Set(), "/desk", true).show, true);
  assert.equal(railMore(NAV, new Set(), "/desk", false).show, false);
});

test("active paths and set equality", () => {
  assert.equal(isActivePath("/desk", "/desk"), true);
  assert.equal(isActivePath("/desk/x", "/desk"), false);
  assert.equal(isActivePath("/trades/12", "/trades"), true);
  assert.equal(isActivePath("/tradesx", "/trades"), false);
  assert.equal(sameSet(new Set(["a", "b"]), new Set(["b", "a"])), true);
  assert.equal(sameSet(new Set(["a"]), new Set(["a", "b"])), false);
});

test("wired: clipped one-line list, pinned Controls, a right cluster that never shrinks", () => {
  const s = readFileSync("components/AppShell.tsx", "utf8");
  assert.match(s, /<ul ref=\{list\} className="flex h-10 min-w-0 flex-wrap[^"]*overflow-hidden/);
  assert.match(s, /const PINNED = "\/controls"/);
  assert.match(s, /className="ml-auto flex shrink-0 items-center gap-2"/);
  assert.match(s, /tabIndex=\{off \? -1 : undefined\}/);
});

test("fixed extras keep More on screen and flag their page", () => {
  const extras = [{ href: "/plan", label: "Pre-market checklist" }];
  const m = railMore(NAV, new Set(), "/plan", false, extras);
  assert.equal(m.show, true);
  assert.equal(m.active, true);
  assert.deepEqual(m.items, []);
});
