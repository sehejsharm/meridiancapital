/**
 * The public status page (lib/publicStatus.ts): only three words ever pass, an unknown word is
 * "down", the upstream is read once per 15 s whoever asks, and each visitor is rate limited.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { isPublicPath } from "../lib/publicPaths.ts";
import {
  RateWindow,
  TtlCache,
  componentText,
  headline,
  normaliseStatus,
  publicJson,
  unreachable,
} from "../lib/publicStatus.ts";

test("the status page and its JSON are public; the desk is not", () => {
  assert.equal(isPublicPath("/status"), true);
  assert.equal(isPublicPath("/api/public-status"), true);
  assert.equal(isPublicPath("/statusx"), false);
  assert.equal(isPublicPath("/api/proxy/public/status"), false);
});

test("only the whitelisted keys and words pass; anything else is dropped", () => {
  const s = normaliseStatus({
    status: "up",
    components: { api: "up", feed: "degraded", backup: "up", algo: "gk50k" },
    market_open: true,
    version: "1.0.0",
    ip: "10.0.0.1",
    equity: 123456,
  });
  const out = JSON.stringify(publicJson(s));
  assert.deepEqual(publicJson(s), { status: "degraded", components: { api: "up", feed: "degraded", backup: "up" }, market_open: true });
  assert.ok(!/\d/.test(out), "no figure of any kind");
});

test("an unknown or missing word reads as down, never up", () => {
  const s = normaliseStatus({ components: { api: "fine", feed: "up" } });
  assert.equal(s.components.api, "down");
  assert.equal(s.components.backup, "down");
  assert.equal(s.status, "down");
  assert.equal(normaliseStatus(null).reached, false);
});

test("unreachable: everything down and the headline says so", () => {
  const s = unreachable();
  assert.equal(headline(s), "The trading desk cannot be reached");
  assert.equal(componentText("feed", s), "Down");
});

test("outside market hours the feed says closed", () => {
  const s = normaliseStatus({ components: { api: "up", feed: "up", backup: "up" }, market_open: false });
  assert.equal(componentText("feed", s), "Market closed");
  assert.equal(headline(s), "All systems operational");
});

test("one upstream read per ttl, shared by concurrent askers", async () => {
  const cache = new TtlCache<number>(15_000);
  let calls = 0;
  const load = async () => {
    calls += 1;
    await new Promise((r) => setTimeout(r, 5));
    return calls;
  };
  const [a, b] = await Promise.all([cache.get(load), cache.get(load)]);
  assert.equal(a, 1);
  assert.equal(b, 1);
  assert.equal(await cache.get(load), 1);
  assert.equal(await cache.get(load, Date.now() + 16_000), 2);
});

test("a visitor over 30 a minute is told to wait; memory stays bounded", () => {
  const w = new RateWindow(3, 2);
  const t = 1_000_000;
  assert.equal(w.over("a", t), null);
  assert.equal(w.over("a", t), null);
  assert.equal(w.over("a", t), null);
  assert.ok((w.over("a", t + 1000) ?? 0) >= 1);
  assert.equal(w.over("a", t + 61_000), null);
  w.over("b", t);
  w.over("c", t);
  assert.ok(w.size <= 2);
});
