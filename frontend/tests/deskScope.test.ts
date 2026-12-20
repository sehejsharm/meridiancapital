/**
 * One desk per algorithm (lib/deskScope.ts, app/(desk)/desk/page.tsx): /desk opens the
 * real-money algorithm's desk, and a paper algorithm never takes it over.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { homeAlgo } from "../lib/deskScope.ts";

const algo = (id: string, mode: "paper" | "live", running: boolean, runMode = mode) =>
  ({ id, name: id, mode, runtime: { running, pid: running ? 1 : null, mode: runMode } }) as never;

test("the desk opens on the algorithm trading real money, not the paper one", () => {
  const list = [algo("trishul", "paper", true), algo("ganesh", "live", true)];
  assert.equal(homeAlgo(list)?.id, "ganesh");
});

test("with nothing running, the one set to live; else the first", () => {
  assert.equal(homeAlgo([algo("a", "paper", false), algo("b", "live", false)])?.id, "b");
  assert.equal(homeAlgo([algo("a", "paper", false)])?.id, "a");
  assert.equal(homeAlgo([]), null);
});

test("the desk renders one algorithm's card and reads only its own figures", () => {
  const src = readFileSync(new URL("../app/(desk)/desk/page.tsx", import.meta.url), "utf8");
  assert.equal((src.match(/<AlgoCard\b/g) ?? []).length, 1, "one card per desk");
  assert.ok(!src.includes("list.map((algo)"), "no grid of every algorithm");
  assert.ok(src.includes("/equity?limit=600&daily=0${q}") && src.includes("/trades?limit=80&summary=0${q}"), "curve and trades scoped");
  // The desk's list needs the rows only: the summary reconciles every trade ever made, every half minute.
  assert.ok(!/\/trades\?limit=80\$\{q\}/.test(src), "the desk does not ask for the trades summary");
  assert.ok(src.includes("useAlgoSnapshot("), "its own snapshot, not the headline one");
});
