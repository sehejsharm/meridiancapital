import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { LAST_FIGURES_KEY, ageText, alertsHere, forgetLastFigures, keyBytes, parseLastFigures, phoneId, pushSupport } from "../lib/phone.ts";

const base = { hasServiceWorker: true, hasPushManager: true, hasNotification: true, permission: "default", isIos: false, standalone: false };

test("an iPhone must add the desk to its home screen before notifications can be switched on", () => {
  assert.equal(pushSupport({ ...base, isIos: true, hasPushManager: false }), "install-first");
  assert.equal(pushSupport({ ...base, isIos: true, standalone: true }), "ready");
  assert.equal(pushSupport(base), "ready");
  assert.equal(pushSupport({ ...base, hasPushManager: false }), "unsupported");
  assert.equal(pushSupport({ ...base, permission: "denied" }), "blocked");
});

test("the server's key becomes the 65 bytes the browser asks for", () => {
  const key = keyBytes("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4");
  assert.equal(key.length, 65);
  assert.equal(key[0], 4);
});

test("how old the offline figures are", () => {
  const now = Date.parse("2026-11-16T10:00:00Z");
  assert.equal(ageText("2026-11-16T09:59:40Z", now), "under a minute ago");
  assert.equal(ageText("2026-11-16T09:57:00Z", now), "3 min ago");
  assert.equal(ageText("2026-11-16T07:55:00Z", now), "2 h 5 min ago");
  assert.equal(ageText("2026-11-14T09:00:00Z", now), "2 days ago");
  assert.equal(ageText("nonsense", now), "at an unknown time");
});

test("stored figures are read back, and anything damaged is ignored", () => {
  assert.equal(parseLastFigures(null), null);
  assert.equal(parseLastFigures("{oops"), null);
  assert.deepEqual(parseLastFigures(JSON.stringify({ ts: "2026-11-16T09:00:00Z", day_pl: 450, equity: "x", position: null })),
    { ts: "2026-11-16T09:00:00Z", day_pl: 450, equity: null, paper: false, position: null, unrealised: null });
  assert.equal(parseLastFigures(JSON.stringify({ ts: "2026-11-16T09:00:00Z", equity: 100000000, paper: true }))?.paper, true);
});

test("signing out on purpose takes the figures kept for the offline page along", () => {
  const kept = new Map([[LAST_FIGURES_KEY, "{}"], ["other", "1"]]);
  const before = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { removeItem: (k: string) => kept.delete(k) } });
  try {
    forgetLastFigures();
  } finally {
    if (before) Object.defineProperty(globalThis, "localStorage", before);
    else delete (globalThis as { localStorage?: unknown }).localStorage;
  }
  assert.deepEqual([...kept.keys()], ["other"]);
  // The page itself needs no session, so what it may show depends on these two alone.
  assert.match(readFileSync(new URL("../lib/client-api.ts", import.meta.url), "utf8"),
    /await fetch\("\/api\/session", \{ method: "DELETE" \}\);\s+if \(!opts\.returnHere\) forgetLastFigures\(\);/);
  assert.match(readFileSync(new URL("../app/offline/page.tsx", import.meta.url), "utf8"), /presenting \? \(/);
});

test("the service worker never keeps a page or an API answer", () => {
  const sw = readFileSync(new URL("../public/sw.js", import.meta.url), "utf8");
  const puts = sw.match(/cache\.(put|add|addAll)\([^)]*\)/g) ?? [];
  assert.ok(puts.length >= 3);
  for (const p of puts) assert.ok(/OFFLINE|icons|req, res\.clone\(\)|\(f\)/.test(p), p);
  assert.match(sw, /url\.pathname\.startsWith\("\/_next\/static\/"\)/);   // the only thing answered from the cache
  assert.ok(!/\/api/.test(sw.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")));   // the API is not mentioned in code at all
});

test("a phone has the same name here and on the server", async () => {
  // backend/tests/test_webpush.py test_the_dashboard_and_the_server_call_a_phone_the_same
  assert.equal(await phoneId("https://fcm.googleapis.com/fcm/send/phone-number-1"), "8762e5265f44805b");
});

test("alerts are on here only if the server says so", () => {
  const d = { label: "iPhone", added: null, service: null };
  assert.equal(alertsHere([], "a"), "off");                                          // taken off the list on the server
  assert.equal(alertsHere([{ ...d, id: "b", account: "Asha" }], "a"), "off");
  assert.equal(alertsHere([{ ...d, id: "a", account: "Asha" }], null), "off");         // this browser has no subscription
  assert.equal(alertsHere([{ ...d, id: "b", account: "Asha" }, { ...d, id: "a", account: "Ravi" }], "a"), "on");
  assert.equal(alertsHere([{ ...d, id: "a", account: null }], "a"), "claim");         // from before it was recorded whose it is
  assert.equal(alertsHere([d], "a"), "on");                                          // a server that was not updated yet
});
