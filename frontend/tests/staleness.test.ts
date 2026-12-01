import assert from "node:assert/strict";
import test from "node:test";

import { POLL_STALE_MS, STALE_MS, staleLimit } from "../lib/useTickAge.ts";

const POLL_MS = 1500; // lib/useLive.ts

test("over the socket, three missed heartbeats is stale", () => {
  assert.equal(staleLimit("live"), STALE_MS);
});

test("while polling, a reading every 1.5 s never trips the stale alarm", () => {
  assert.equal(staleLimit("polling"), POLL_STALE_MS);
  // A reading lands every POLL_MS plus a slow phone round trip of up to 2 s.
  assert.ok(POLL_MS + 2000 < POLL_STALE_MS);
});

test("a tiny negative percentage that rounds to zero shows no minus sign", async () => {
  const { signedPercent } = await import("../lib/format.ts");
  assert.equal(signedPercent(-0.00001, 2), "0.00%");
  assert.equal(signedPercent(-0.0123, 1), "−1.2%");
  assert.equal(signedPercent(0.0123, 1), "+1.2%");
});
