import { test } from "node:test";
import assert from "node:assert/strict";

import { clientGeo } from "../lib/clientGeo.ts";
import { csrfClaims, csrfForSession, csrfTokenFor, sameToken } from "../lib/csrf.ts";
import { csrfFromCookie } from "../lib/csrfClient.ts";
import { b64u } from "../lib/session-cookie.ts";

function jwt(payload: object): string {
  const part = (o: object) => b64u(new TextEncoder().encode(JSON.stringify(o)));
  return `${part({ alg: "HS256", typ: "JWT" })}.${part(payload)}.c2lnbmF0dXJl`;
}

test("the CSRF token matches the control plane's derivation (backend tests/test_phase4_auth.py)", async () => {
  const token = await csrfTokenFor("test-secret", { sub: "sehej", dev: "abc123", at: "1700000000" });
  assert.equal(token, "v1.qXfJJXRmV0_lU3iZaD7W7SHNBH9MhcG4tLTmYWW0c-g");
});

test("the token is bound to the session's subject, device and sign-in time, not to renewals", async () => {
  const before = process.env.MERIDIAN_RELAY_SECRET;
  process.env.MERIDIAN_RELAY_SECRET = "test-secret";
  try {
    const first = await csrfForSession(jwt({ sub: "sehej", dev: "abc123", at: 1700000000, jti: "a", exp: 1 }));
    const renewed = await csrfForSession(jwt({ sub: "sehej", dev: "abc123", at: 1700000000, jti: "b", exp: 2 }));
    const other = await csrfForSession(jwt({ sub: "sehej", dev: "other", at: 1700000000 }));
    assert.equal(first, "v1.qXfJJXRmV0_lU3iZaD7W7SHNBH9MhcG4tLTmYWW0c-g");
    assert.equal(first, renewed);
    assert.notEqual(first, other);
  } finally {
    if (before === undefined) delete process.env.MERIDIAN_RELAY_SECRET;
    else process.env.MERIDIAN_RELAY_SECRET = before;
  }
});

test("no relay secret, or a token that is not a JWT: no CSRF token", async () => {
  const before = process.env.MERIDIAN_RELAY_SECRET;
  delete process.env.MERIDIAN_RELAY_SECRET;
  try {
    assert.equal(await csrfForSession(jwt({ sub: "x" })), null);
  } finally {
    if (before !== undefined) process.env.MERIDIAN_RELAY_SECRET = before;
  }
  assert.equal(csrfClaims("not-a-jwt"), null);
  assert.deepEqual(csrfClaims(jwt({ sub: "s", iat: 5 })), { sub: "s", dev: "", at: "5" });
});

test("comparison is exact", () => {
  assert.ok(sameToken("v1.abc", "v1.abc"));
  assert.ok(!sameToken("v1.abc", "v1.abd"));
  assert.ok(!sameToken("", ""));
  assert.ok(!sameToken(null, "v1.abc"));
});

test("the page reads its token from either cookie name", () => {
  assert.equal(csrfFromCookie("a=1; meridian_csrf=v1.xyz; b=2"), "v1.xyz");
  assert.equal(csrfFromCookie("__Host-meridian_csrf=v1.abc"), "v1.abc");
  assert.equal(csrfFromCookie("meridian_session=secret"), null);
});

test("a location comes only from the platform's headers, never guessed", () => {
  assert.equal(clientGeo(new Headers()), "");
  const h = new Headers({ "x-vercel-ip-city": "S%C3%A3o%20Paulo", "x-vercel-ip-country-region": "SP", "x-vercel-ip-country": "BR" });
  assert.equal(clientGeo(h), "São Paulo, SP, BR");
  assert.equal(clientGeo(new Headers({ "x-vercel-ip-city": "<script>" })), "script");
});
