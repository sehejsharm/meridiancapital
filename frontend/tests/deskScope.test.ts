/**
 * One desk per algorithm (lib/deskScope.ts, app/(desk)/desk/page.tsx): /desk opens the
 * real-money algorithm's desk, and a paper algorithm never takes it over.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { LAST_DESK_KEY, deskToAskFor, homeAlgo, rememberDesk } from "../lib/deskScope.ts";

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

test("the figures are asked for with the list: the desk in the address, else the one shown last", () => {
  const kept = new Map<string, string>();
  let writes = 0;
  const store = {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => { writes += 1; kept.set(k, v); },
  };
  assert.equal(deskToAskFor(null, store), null, "a first visit asks after the list, as before");
  rememberDesk("ganesh-kavach", store);
  rememberDesk("ganesh-kavach", store);
  assert.equal(writes, 1);
  assert.equal(deskToAskFor(null, store), "ganesh-kavach");
  assert.equal(deskToAskFor("trishul", store), "trishul", "the address wins");
  assert.equal(deskToAskFor("../secrets?x=1", store), null, "never anything but an algorithm's id");
  kept.set(LAST_DESK_KEY, "a b/c");
  assert.equal(deskToAskFor(null, store), null);
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  assert.equal(deskToAskFor(null, blocked), null);
  assert.doesNotThrow(() => rememberDesk("ganesh", blocked));
});

test("nothing asked for early is drawn before the list names the desk", () => {
  const src = readFileSync(new URL("../app/(desk)/desk/page.tsx", import.meta.url), "utf8");
  assert.ok(src.includes("const askId = algos ? scopeId : likely;"));
  assert.ok(src.includes("const own = scopeId ? read : NOT_READ;"), "the snapshot waits for the list");
  assert.ok(src.includes("day && day.id === scopeId ? day : null"), "so do the marks and trades, and only this desk's");
  assert.ok(src.includes("chartFailed.id === scopeId"), "and a failure");
  assert.ok(src.includes("if (gone) return;"), "a late answer for another desk is dropped");
});
