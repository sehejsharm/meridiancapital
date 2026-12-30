/** The desk names a program by what its file says, never by the count of uploads (30 Dec 2026: v24 read "v27"). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describeFile, readProgramVersion, versionAndUpload, versionName } from "../lib/programVersion.ts";

const ROOT = join(import.meta.dirname, "..");
interface Case { why: string; source: string; program_version: string | null; program_label: string | null }
const CASES = JSON.parse(readFileSync(join(ROOT, "../backend/tests/program_versions.json"), "utf8")) as Case[];

test("the same answers as the server, on the same cases", () => {
  assert.ok(CASES.length >= 9);
  for (const c of CASES)
    assert.deepEqual(readProgramVersion(c.source), { program_version: c.program_version, program_label: c.program_label }, c.why);
});

const V24 = 'VERSION = "config5-v17-3L"\n# v23: a\n# v24: b\n';

test("putting v24 back after v25 says v24, and that it goes back", () => {
  const active = { version: 26, program_version: "v25", program_label: "Config #6 v1" };
  assert.equal(describeFile(V24, 27, active),
    "This file is v24 (Config #5 v17-3L), kept as upload 27. It is older than v25, the one on the desk now: this goes back.");
  assert.ok(!describeFile(V24, 27, { version: 26, program_version: "v23.10" }).includes("goes back"), "23.10 is below 24");
  assert.ok(!describeFile(V24, 27, { version: 26 }).includes("goes back"), "an older server does not say what is active");
});

test("a file that says nothing is called by its upload, never by a made-up version", () => {
  assert.equal(describeFile("print(1)", 27, null),
    "This file does not say which version it is, so the desk will call it upload 27.");
  assert.equal(versionName({ version: 27 }), "upload 27");
  assert.equal(versionAndUpload({ version: 27 }), "upload 27");
  assert.equal(versionName({ version: 3, program_version: null, program_label: "MyAlgo v1" }), "MyAlgo v1");
  assert.equal(versionAndUpload({ version: 27, program_version: "v24", program_label: "Config #5 v17-3L" }), "v24 · upload 27");
});

test("no page prints the upload count as a version", () => {
  const files = ["app", "components"].flatMap((d) =>
    readdirSync(join(ROOT, d), { recursive: true, encoding: "utf8" }).filter((f) => f.endsWith(".tsx")).map((f) => join(ROOT, d, f)));
  assert.ok(files.length > 50);
  const bad = files.filter((f) => !f.endsWith("TradeReview.tsx") && /(^|[^\w])v\$?\{[^}]*\bversion\b/m.test(readFileSync(f, "utf8")));
  assert.deepEqual(bad, []);
});
