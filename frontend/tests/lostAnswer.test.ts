/** A change that got no answer: the page says it may have been done, and what to do. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { answerWasLost, lostAnswerText } from "../lib/lostAnswer.ts";

test("only an answer that never came counts as lost: a refusal is an answer", () => {
  for (const status of [502, 504]) assert.ok(answerWasLost(status), `${status}`);
  for (const status of [200, 400, 401, 403, 404, 409, 413, 422, 429, 500, 503, 507]) assert.ok(!answerWasLost(status), `${status}`);
});

test("money, starts and sales: look first", () => {
  for (const path of ["/fund/transactions", "/fund/funds/3/crystallize", "/control/flatten", "/control/sell-now", "/control/resume", "/algos/gk50k/start", "/algos/gk50k/switch", "/algos/stop/start"]) {
    assert.match(lostAnswerText(`/api/proxy${path}`), /may or may not have been done\. Reload the page and look before you do it again\.$/, path);
  }
});

test("a stop can be pressed again at once, and nobody is told to wait", () => {
  for (const path of ["/control/nuke", "/control/halt", "/control/engine/stop", "/algos/my-algo/stop"]) {
    const text = lostAnswerText(`/api/proxy${path}`);
    assert.match(text, /safe to press it again/, path);
    assert.doesNotMatch(text, /Reload/, path);
  }
});

test("every change goes through it: a broken connection, and a 502 or 504 on the way", () => {
  const code = readFileSync(new URL("../lib/client-api.ts", import.meta.url), "utf8");
  assert.match(code, /: ask\(\)\.catch\(\(\) => \{ throw new ClientApiError\(504, lostAnswerText\(path\)\); \}\)/);
  assert.match(code, /if \(!isGet && answerWasLost\(res\.status\)\) detail = lostAnswerText\(path\);/);
});
