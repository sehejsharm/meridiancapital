/** Following one click: the id made by the relay, shown with the server's own failures, and the relay's log line. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { failureReason, newRequestId, relayFailure, withReference } from "../lib/requestId.ts";
import { queueText } from "../lib/reliability.ts";

test("every id is new, and one the control plane keeps", () => {
  const ids = new Set(Array.from({ length: 2000 }, newRequestId));
  assert.equal(ids.size, 2000);
  // backend/app/telemetry.py REQUEST_ID: anything else is replaced by an id of its own, and the trail is lost.
  for (const id of ids) assert.match(id, /^[A-Za-z0-9._-]{8,64}$/);
});

test("the server's own failures end with the id; a refusal does not", () => {
  assert.equal(withReference("control plane unreachable", 502, "3fa9c1d20b7e"), "control plane unreachable (ref 3fa9c1d20b7e)");
  assert.equal(withReference("invalid path", 400, "3fa9c1d20b7e"), "invalid path");
  assert.equal(withReference("confirm your password", 403, "3fa9c1d20b7e"), "confirm your password");
  assert.equal(withReference("internal error", 500, null), "internal error");
});

test("the relay's log line says what failed, and nothing private", () => {
  const down = new TypeError("fetch failed https://api.example/api/algos/my-secret-algo");
  (down as Error & { cause?: unknown }).cause = { code: "ECONNREFUSED", address: "203.0.113.9" };
  const line = JSON.parse(relayFailure({ id: "3fa9c1d20b7e", method: "POST", area: "control", status: 502, reason: failureReason(down), ms: 12.6 }));
  assert.deepEqual(line, { level: "error", event: "relay_failure", request_id: "3fa9c1d20b7e", method: "POST", area: "control", status: 502, reason: "TypeError ECONNREFUSED", duration_ms: 13 });
  const odd = JSON.parse(relayFailure({ id: "x", method: "GET", area: "../../etc\npasswd", status: 502, reason: failureReason("?"), ms: 0 }));
  assert.deepEqual([odd.area, odd.reason], ["other", "unknown"]);
});

test("both relays send the id on, give it back and log a failure", () => {
  for (const path of ["app/api/proxy/[...path]/route.ts", "app/api/investor-proxy/[...path]/route.ts"]) {
    const code = readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
    assert.ok((code.match(/\[REQUEST_ID_HEADER\]: id/g) ?? []).length >= 3, `${path}: sent on, on the answer, on a failure`);
    assert.match(code, /relayFailure\(/);
    // No failure of the call itself leaves without its id and its line.
    const caught = code.slice(code.indexOf("} catch (error) {"));
    assert.doesNotMatch(caught.slice(0, caught.indexOf("type Ctx")), /NextResponse\.json/);
  }
});

test("reads that had to queue, in words", () => {
  assert.equal(queueText({ waited: 0, turned_away: 0, longest_ms: null }), "no read had to queue");
  assert.equal(queueText({ waited: 1, turned_away: 0, longest_ms: 140 }), "1 read queued, 140 ms at most");
  assert.equal(queueText({ waited: 212, turned_away: 9, longest_ms: 15000 }), "212 reads queued, 15.0 s at most, 9 turned away");
});
