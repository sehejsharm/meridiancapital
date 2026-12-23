/**
 * What the in-session controls do to each engine (lib/controlTargets.ts).
 * They used to reach only the built-in engine; an uploaded program now gets
 * Option A (7 Nov 2026): Flatten stops it (it sells), Halt stops it only while flat.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { appliesTo, controlTargets, defaultTarget } from "../lib/controlTargets.ts";
import type { FleetAlgo } from "../lib/types.ts";

const builtin: FleetAlgo = { algo_id: "gk50k", name: "GANESH KAVACH 50K", kind: "builtin", running: false, pid: null, mode: "paper" };
const program: FleetAlgo = { algo_id: "og", name: "ganesh_kavach_og_real (3)", kind: "uploaded", running: true, pid: 42, mode: "live" };

test("the controls open on the engine trading real money", () => {
  assert.equal(defaultTarget(controlTargets([builtin, program])), "og");
  assert.equal(defaultTarget(controlTargets([builtin, { ...program, running: false }])), "gk50k");
});

test("a program's controls say exactly what they do to it", () => {
  const og = controlTargets([builtin, program]).find((t) => t.algoId === "og")!;
  assert.match(og.flatten, /sells any open position/);
  assert.match(og.halt, /only while it is flat/);
  assert.equal(og.clearWeek, null, "not available for a program");
  const gk = controlTargets([builtin]).find((t) => t.algoId === "gk50k")!;
  assert.notEqual(gk.clearWeek, null);
});

test("the card names the engine it acts on", () => {
  const [gk, og] = controlTargets([builtin, program]);
  assert.equal(appliesTo(og), "Applies to: ganesh_kavach_og_real (3) (uploaded program) — running on real money");
  assert.equal(appliesTo(gk), "Applies to: GANESH KAVACH 50K (built-in engine) — not running");
});

test("a program is a program whatever word the API uses for its process", () => {
  // The API sent "program" (the process) where the types say "uploaded" (the algorithm), and every running
  // program was taken for the built-in: Halt and Flatten went out for an engine that is not on the desk.
  for (const word of ["uploaded", "program", "engine", "strategy"]) {
    const [t] = controlTargets([{ ...program, kind: word as FleetAlgo["kind"] }]);
    assert.equal(t.kind, "uploaded", word);
    assert.equal(t.clearWeek, null, word);
    assert.match(appliesTo(t), /uploaded program/);
  }
  for (const word of ["builtin", "engine"]) {
    assert.equal(controlTargets([{ ...builtin, kind: word as FleetAlgo["kind"] }])[0].kind, "builtin", word);
  }
});

test("Halt says what it does to this program, and Resume can always undo it", () => {
  const as = (over: Partial<FleetAlgo>) => controlTargets([{ ...program, ...over }])[0];
  // Reads the control file (v13 and later): halting keeps it running, and resuming allows entries again.
  const v13 = as({ control_file: true });
  assert.match(v13.halt, /keeps running/);
  assert.equal(v13.resumes, "entries");
  assert.equal(as({ control_file: true, entries_halted: true }).entriesHalted, true);
  assert.equal(as({ control_file: true, running: false }).resumes, "start");
  // Does not: halting stops it, so there is nothing to resume until it has.
  const v12 = as({ control_file: false });
  assert.match(v12.halt, /only while it is flat/);
  assert.equal(v12.resumes, null);
  assert.equal(as({ control_file: false, running: false }).resumes, "start");
  // An API that does not say (the VM is updated after the dashboard): Resume is offered, and the API decides.
  assert.equal(as({}).controlFile, null);
  assert.equal(as({}).entriesHalted, null, "not said is not the same as not halted");
  assert.equal(as({ control_file: true, entries_halted: false }).entriesHalted, false);
  assert.equal(as({}).resumes, "entries");
  assert.match(as({}).halt, /v13 and later/);
});

test("no control is sent without naming its algorithm", () => {
  for (const file of ["../components/TodayControls.tsx", "../app/(desk)/controls/page.tsx"]) {
    const code = readFileSync(new URL(file, import.meta.url), "utf8");
    const calls = [...code.matchAll(/"\/control\/(halt|resume|flatten|sell-now)"([^\n]*)/g)];
    assert.ok(calls.length >= 4, `${file}: ${calls.length} controls found`);
    for (const [, name, rest] of calls) assert.match(rest, /algo_id|algo\b/, `${file}: ${name}`);
  }
});
