/** The password step-up (lib/stepUp.ts) and the Server card's encryption line (lib/server.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { isStepUp, requestStepUp, setStepUpHandler, withStepUp } from "../lib/stepUp.ts";
import { serverLines } from "../lib/server.ts";
import type { HostReport } from "../lib/types.ts";

class Refused extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}
const refusal = (e: unknown) => (e instanceof Refused ? { status: e.status, detail: e.detail } : null);

test("only a 403 'verify password' is a step-up; 'owner only' and 401 are not", () => {
  assert.equal(isStepUp(403, "verify password"), true);
  assert.equal(isStepUp(403, "owner only"), false);
  assert.equal(isStepUp(401, "verify password"), false);
});

test("asks once, then repeats the call once", async () => {
  let asked = 0;
  let calls = 0;
  setStepUpHandler(async () => {
    asked += 1;
    return true;
  });
  const out = await withStepUp(async () => {
    calls += 1;
    if (calls === 1) throw new Refused(403, "verify password");
    return "diff";
  }, refusal);
  assert.equal(out, "diff");
  assert.equal(asked, 1);
  assert.equal(calls, 2);
  setStepUpHandler(null);
});

test("cancelled, or no prompt mounted: the refusal stands and nothing is repeated", async () => {
  let calls = 0;
  const call = async () => {
    calls += 1;
    throw new Refused(403, "verify password");
  };
  setStepUpHandler(async () => false);
  await assert.rejects(withStepUp(call, refusal), /verify password/);
  setStepUpHandler(null);
  await assert.rejects(withStepUp(call, refusal), /verify password/);
  assert.equal(calls, 2);
  assert.equal(await requestStepUp(), false);
});

test("an operator's refusal is not turned into a password prompt", async () => {
  let asked = 0;
  setStepUpHandler(async () => {
    asked += 1;
    return true;
  });
  await assert.rejects(withStepUp(async () => {
    throw new Refused(403, "owner only");
  }, refusal), /owner only/);
  assert.equal(asked, 0);
  setStepUpHandler(null);
});

test("calls refused together share one prompt", async () => {
  let asked = 0;
  let release: (ok: boolean) => void = () => undefined;
  setStepUpHandler(() => {
    asked += 1;
    return new Promise<boolean>((resolve) => {
      release = resolve;
    });
  });
  const both = Promise.all([requestStepUp(), requestStepUp()]);
  release(true);
  assert.deepEqual(await both, [true, true]);
  assert.equal(asked, 1);
  setStepUpHandler(null);
});

function host(encryption?: HostReport["encryption"]): HostReport {
  return {
    machine: {
      cpu: { cores: 2, load_5m: 0.1, load_pct: 5 },
      memory: { total_mb: 1024, used_mb: 400, used_pct: 39 },
      disk: { total_gb: 40, free_gb: 30, free_pct: 75 },
      storage: { database_mb: 1, backups_mb: 1, archive_mb: 0, research_mb: 0 },
      uptime_hours: 10,
      warnings: [],
    },
    upkeep: null,
    encryption,
  };
}

test("the Server card says whether the code is encrypted at rest", () => {
  assert.equal(serverLines(host()).some((l) => l.key === "encryption"), false);
  const missing = serverLines(host({ key: "missing", sealed: 0, plaintext: 3, unreadable: 0,
    problems: [{ kind: "data_key_missing", level: "warning", text: "MERIDIAN_DATA_KEY is not set" }] }));
  const line = missing.find((l) => l.key === "encryption");
  assert.equal(line?.tone, "warning");
  assert.match(line?.text ?? "", /MERIDIAN_DATA_KEY/);
  const ok = serverLines(host({ key: "ok", sealed: 4, plaintext: 0, unreadable: 0, problems: [] }));
  assert.deepEqual(ok.find((l) => l.key === "encryption")?.text, "encrypted (4 versions)");
});
