/** The shared sign-in names the door the visitor came for (lib/signInDoor.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { signInDoor } from "../lib/signInDoor.ts";

test("from the management door it says management", () => {
  assert.deepEqual(signInDoor("/management"), { title: "Management sign-in", enter: "Enter management" });
  assert.equal(signInDoor("/management/investors/5?tab=x").title, "Management sign-in");
});

test("otherwise it is the desk's", () => {
  for (const next of [null, "", "/operator", "/desk", "/managementx", "//evil.example/management"]) {
    assert.equal(signInDoor(next).enter, "Enter the desk", String(next));
  }
});
