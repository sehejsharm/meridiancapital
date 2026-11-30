import assert from "node:assert/strict";
import test from "node:test";

import { AWAY_LIMIT_MS, shouldSignOut } from "../lib/awayGuard.ts";

test("a tab that did not sign in itself (new tab, relaunched app, restored browser) signs out", () => {
  assert.equal(shouldSignOut({ tabMarked: false, hiddenAt: null, now: 1 }), true);
});

test("hidden for 30 seconds or more (phone locked, laptop asleep, app switched away) signs out", () => {
  const now = 1_000_000;
  assert.equal(AWAY_LIMIT_MS, 30_000);
  assert.equal(shouldSignOut({ tabMarked: true, hiddenAt: now - 29_000, now }), false);
  assert.equal(shouldSignOut({ tabMarked: true, hiddenAt: now - 30_000, now }), true);
  assert.equal(shouldSignOut({ tabMarked: true, hiddenAt: null, now }), false);
});

test("the session cookie is not kept after the browser closes", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("../lib/server-api.ts", import.meta.url), "utf8");
  assert.match(src, /maxAge: _ignored, \.\.\.whileOpen/);
});
