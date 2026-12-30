/** Which Angel login an algorithm is given, in one phrase (lib/angelLogin.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { angelLoginText } from "../lib/angelLogin.ts";

test("its own, the shared one, and one that is not complete each read differently", () => {
  assert.equal(angelLoginText("own"), "Its own");
  assert.match(angelLoginText("server") ?? "", /shared/);
  assert.match(angelLoginText("incomplete") ?? "", /will not start/);
});

test("nothing is said when the server gives no login, or is an older one", () => {
  for (const login of ["none", undefined, null, "anything else"]) assert.equal(angelLoginText(login), null);
});
