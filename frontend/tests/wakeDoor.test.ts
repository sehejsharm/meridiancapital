import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { wakeDoor } from "../lib/wakeDoor.ts";

const read = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

test("the session check is knocked on once, without a cookie, and its answer is left alone", async () => {
  const asked: [string, RequestInit][] = [];
  wakeDoor("/operator", (async (url: string, init: RequestInit) => { asked.push([url, init]); throw new TypeError("offline"); }) as unknown as typeof fetch);
  await new Promise((r) => setTimeout(r, 5));                 // a failed knock is nobody's concern (no unhandled rejection)
  // With the cookies, the answer to a stale session clears it: late, it would clear the one just opened.
  assert.deepEqual(asked, [["/operator", { method: "HEAD", redirect: "manual", credentials: "omit", cache: "no-store" }]]);
});

test("both sign-in pages knock, on a page that is behind the check", () => {
  assert.match(read("app/login/page.tsx"), /const AFTER_SIGN_IN = "\/operator";/);
  assert.match(read("app/login/page.tsx"), /useEffect\(\(\) => wakeDoor\(AFTER_SIGN_IN\), \[\]\);/);
  assert.match(read("components/investor/LoginForm.tsx"), /useEffect\(\(\) => wakeDoor\("\/investor\/portal"\), \[\]\);/);
  const pattern = JSON.parse(/matcher: \[\s*("(?:[^"\\]|\\.)*"),?\s*\]/.exec(read("proxy.ts"))![1]) as string;
  for (const page of ["/operator", "/investor/portal"]) assert.match(page, new RegExp(`^${pattern}$`));
});
