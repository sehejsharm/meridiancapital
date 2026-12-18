/** The 404 page speaks to the part of the site the visitor was in (lib/notFoundContext.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { notFoundContext } from "../lib/notFoundContext.ts";

test("a management address offers the way back to management, not the deck", () => {
  const c = notFoundContext("/management/xyz");
  assert.equal(c.primary.href, "/management");
  assert.doesNotMatch(c.message, /algorithm/);
});

test("a partner address offers the partner portal", () => {
  assert.equal(notFoundContext("/investor/xyz").primary.href, "/investor/portal");
});

test("anything else is the desk's", () => {
  assert.equal(notFoundContext("/algos/gone").primary.href, "/desk");
  assert.equal(notFoundContext(null).primary.href, "/desk");
  assert.equal(notFoundContext("/managementx").primary.href, "/desk", "a prefix is not a section");
});
