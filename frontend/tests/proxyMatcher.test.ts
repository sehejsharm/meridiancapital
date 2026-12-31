/**
 * What may skip the session check in front of every page (proxy.ts, `config.matcher`): the files a browser fetches
 * without a cookie, and the public pages and sign-in routes, which it only waved through. Everything else has to
 * come through it, however the address is written.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

import { EXACT_PUBLIC_PATHS, PUBLIC_PATHS, isPublicPath } from "../lib/publicPaths.ts";

const src = readFileSync(new URL("../proxy.ts", import.meta.url), "utf8");
const pattern = JSON.parse(/matcher: \[\s*("(?:[^"\\]|\\.)*"),?\s*\]/.exec(src)![1]) as string;
// As Next compiles it (.next/server/functions-config-manifest.json): with or without /_next/data and the RSC endings.
const compiled = new RegExp(`^(?:\\/(_next\\/data\\/[^/]{1,}))?(?:\\/(${pattern.slice(2, -1)}))(\\.json|\\.rsc|\\.segments\\/.+\\.segment\\.rsc)?[\\/#\\?]?$`);
const checked = (path: string) => compiled.test(path);

function pages(dir: string, at = ""): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return pages(p, name.startsWith("(") ? at : `${at}/${name.replace(/^\[\.\.\.(.+)\]$/, "x/y").replace(/^\[(.+)\]$/, "7")}`);
    return /^(page|route)\.tsx?$/.test(name) ? [at || "/"] : [];
  });
}
const ALL = pages("app");

test("every page and route of the app is checked, unless it is public", () => {
  assert.ok(ALL.length > 40 && ALL.includes("/desk") && ALL.includes("/api/proxy/x/y") && ALL.includes("/login"), String(ALL));
  for (const path of ALL) {
    if (isPublicPath(path)) continue;
    for (const p of [path, `${path}/`, `${path}.rsc`, `${path}.json`, `${path}.segments/_tree.segment.rsc`, `/_next/data/abc${path}.json`]) {
      assert.ok(checked(p), `${p} would open without a session`);
    }
  }
});

test("the public pages and the sign-in routes skip it", () => {
  for (const path of ["/", "/login", "/investor", "/investor/login", "/investor/activate", "/offline", "/status", "/sw.js",
    "/api/session", "/api/session/passkey", "/api/session/claim", "/api/investor/session", "/api/public-status",
    "/login.rsc", "/login.segments/_tree.segment.rsc", "/investor.segments/investor/__PAGE__.segment.rsc"]) {
    assert.equal(checked(path), false, `${path} waits for the check for nothing`);
  }
  for (const path of [...EXACT_PUBLIC_PATHS, ...PUBLIC_PATHS]) assert.equal(checked(path), false, path);
});

test("nothing beside, below or dressed up as a public page skips it", () => {
  for (const path of ["/loginx", "/login/desk", "/login-old", "/xlogin", "/x/login", "/desk/login", "/desk.login", "/investor/portal", "/investor/portal.rsc",
    "/investors", "/investor/login/x", "/investor/x", "/status/x", "/statusx", "/offline/desk", "/sw.js/x", "/swxjs", "/x/sw.js",
    "/api", "/api/", "/api/sessions", "/api/session/x", "/api/session/passkey/x", "/api/ws-ticket", "/api/proxy", "/api/proxy/status", "/api/proxy/session",
    "/api/investor-proxy/me", "/api/investor", "/api/investor/session/activate/x", "/api/public-status/x", "/api/public-statusx", "//desk", "/desk//", "/./desk", "/LOGIN",
    "/login%2Fdesk", "/%6Cogin", "/login;x", "/login.rscx", "/desk.segments/login.segment.rsc", "/login.segments", "/desk?x=/login", "/management", "/admin", "/today", "/metrics.txtx"]) {
    assert.ok(checked(path), `${path} would open without a session`);
  }
});

test("whatever skips it is a public address or a file, over many made-up ones", () => {
  const parts = ["login", "investor", "portal", "desk", "api", "session", "proxy", "status", "public-status", "offline", "sw.js", "passkey", "claim", "admin", "", ".", "..", "x"];
  const ends = ["", "/", ".rsc", ".json", ".segments/_tree.segment.rsc", ".segments/desk/__PAGE__.segment.rsc"];
  let skipped = 0;
  for (const a of parts) for (const b of [null, ...parts]) for (const c of [null, ...parts]) for (const e of ends) {
    const bare = `/${[a, b, c].filter((x) => x !== null).join("/")}`;
    const path = bare + e;
    if (checked(path)) continue;
    skipped += 1;
    assert.ok(isPublicPath(bare) || isPublicPath(bare.replace(/\/$/, "") || "/"), `${path} skips the check`);
  }
  assert.ok(skipped > 20, String(skipped));
});

test("the pattern is the one Next compiled, when there is a build to look at", () => {
  const manifest = ".next/server/functions-config-manifest.json";
  if (!existsSync(manifest)) return;
  const m = JSON.parse(readFileSync(manifest, "utf8")).functions["/_middleware"]?.matchers?.[0];
  if (!m || m.originalSource !== pattern) return;         // a build of older code
  const real = new RegExp(m.regexp);
  for (const p of [...ALL, "/login.rsc", "/desk.rsc", "/investor/portal", "/loginx", "/sw.js", "/"]) assert.equal(real.test(p), checked(p), p);
});
