/**
 * The splash plays at most once per browser session, never on a route change (lib/splash.ts).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { SPLASH_BOOT_SCRIPT, SPLASH_SEEN_ATTR, SPLASH_SEEN_KEY, markSplashSeen, shouldPlaySplash, splashSeen } from "../lib/splash.ts";

function memory(): Storage {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    clear: () => m.clear(),
    key: () => null,
    get length() {
      return m.size;
    },
  } as Storage;
}

test("once per session: plays when unseen, then only when asked for explicitly", () => {
  const s = memory();
  assert.equal(splashSeen(s), false);
  assert.equal(shouldPlaySplash(splashSeen(s), false), true);
  markSplashSeen(s);
  assert.equal(splashSeen(s), true);
  assert.equal(shouldPlaySplash(splashSeen(s), false), false, "sign-in after the first load: no second splash");
  assert.equal(shouldPlaySplash(splashSeen(s), true), true, "a tap on the sign-in logo replays it");
});

test("blocked storage: never throws", () => {
  const broken = {
    getItem: () => {
      throw new Error("blocked");
    },
    setItem: () => {
      throw new Error("blocked");
    },
  };
  assert.equal(splashSeen(broken), false);
  assert.doesNotThrow(() => markSplashSeen(broken));
});

test("the boot script marks <html> before paint only when the splash was seen in this tab", () => {
  for (const seen of [false, true]) {
    const attrs = new Map<string, string>();
    const sessionStorage = memory();
    if (seen) sessionStorage.setItem(SPLASH_SEEN_KEY, "1");
    const document = { documentElement: { setAttribute: (k: string, v: string) => void attrs.set(k, v) } };
    new Function("sessionStorage", "document", SPLASH_BOOT_SCRIPT)(sessionStorage, document);
    assert.equal(attrs.has(SPLASH_SEEN_ATTR), seen);
  }
  // and it survives storage that throws
  const document = { documentElement: { setAttribute: () => undefined } };
  assert.doesNotThrow(() => new Function("sessionStorage", "document", SPLASH_BOOT_SCRIPT)({ getItem: () => { throw new Error("x"); } }, document));
});

test("wired: the layout runs the script, CSS hides the boot overlay, no route change plays it", () => {
  assert.match(readFileSync("app/layout.tsx", "utf8"), /dangerouslySetInnerHTML=\{\{ __html: SPLASH_BOOT_SCRIPT \}\}/);
  assert.match(readFileSync("app/globals.css", "utf8"), /html\[data-splash-seen\] \.splash\[data-boot\]/);
  for (const p of ["components/AppShell.tsx", "app/(entry)/operator/page.tsx", "components/management/overview.tsx"]) {
    assert.doesNotMatch(readFileSync(p, "utf8"), /playSplash/, p);
  }
});

test("route changes show a page skeleton, not the splash", () => {
  for (const d of ["app/(desk)", "app/(entry)", "app/(entry)/management", "app/investor/portal"]) {
    assert.match(readFileSync(`${d}/loading.tsx`, "utf8"), /<PageSkeleton \/>/, d);
  }
});

test("a tap ends it, and presses nothing underneath", () => {
  const src = readFileSync(new URL("../components/Splash.tsx", import.meta.url), "utf8");
  assert.match(src, /className="splash"[^>]*onClick=\{\(\) => setShown\(false\)\}/);
  assert.ok(!/onPointerDown|onMouseDown|onTouchStart/.test(src), "a press would let the click fall through to the page");
});
