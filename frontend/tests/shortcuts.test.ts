/** Keyboard shortcuts (lib/shortcuts.ts) and the role-aware palette (lib/commands.ts). */
import { test } from "node:test";
import assert from "node:assert/strict";

import { baseCommands, forRole } from "../lib/commands.ts";
import { HELP_KEY, RESERVED_KEYS, SEQUENCE_MS, SHORTCUTS, isTypingTarget, pressKey, shortcutsFor, type SeqState } from "../lib/shortcuts.ts";

const start: SeqState = { keys: [], at: 0 };

test("g then a letter goes to a page; the second key must come soon", () => {
  const a = pressKey(start, { key: "g" }, 1000, "operator");
  assert.equal(a.go, undefined);
  assert.equal(a.consumed, true);
  const b = pressKey(a.state, { key: "t" }, 1500, "operator");
  assert.equal(b.go?.href, "/trades");
  const late = pressKey(a.state, { key: "t" }, 1000 + SEQUENCE_MS + 1, "operator");
  assert.equal(late.go, undefined);
});

test("? opens the help; a chord with Ctrl, ⌘ or Alt is never ours", () => {
  assert.equal(pressKey(start, { key: HELP_KEY }, 10, null).help, true);
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    const r = pressKey(start, { key: "g", ...mod }, 10, "owner");
    assert.equal(r.consumed, false);
    assert.deepEqual(r.state.keys, []);
  }
});

test("no shortcut clashes with the browser or the system, and every one only navigates", () => {
  const seen = new Set<string>();
  for (const s of SHORTCUTS) {
    assert.ok(s.keys.length === 2 && s.keys[0] === "g", `${s.label}: a two-key g-sequence`);
    assert.ok(/^[a-z]$/.test(s.keys[1]), `${s.label}: a plain letter`);
    for (const k of s.keys) assert.ok(!RESERVED_KEYS.includes(k));
    assert.ok(s.href.startsWith("/") && !/start|stop|halt|flatten|nuke|sell/.test(s.href), s.href);
    const id = s.keys.join(" ");
    assert.ok(!seen.has(id), `duplicate ${id}`);
    seen.add(id);
  }
  // "/" and "'" are Firefox's quick find: pressing them does nothing here.
  assert.equal(pressKey(start, { key: "/" }, 1, "owner").consumed, false);
});

test("typing in a box is never a shortcut; a checkbox is not a box", () => {
  assert.equal(isTypingTarget({ tagName: "INPUT", type: "text" }), true);
  assert.equal(isTypingTarget({ tagName: "TEXTAREA" }), true);
  assert.equal(isTypingTarget({ tagName: "SELECT" }), true);
  assert.equal(isTypingTarget({ tagName: "DIV", isContentEditable: true }), true);
  assert.equal(isTypingTarget({ tagName: "INPUT", type: "checkbox" }), false);
  assert.equal(isTypingTarget({ tagName: "BUTTON" }), false);
  assert.equal(isTypingTarget(null), false);
});

test("role-aware: an operator is never offered (or sent by a key to) the owner's actions", () => {
  const ownerOnly = baseCommands("2026-12-02").filter((c) => c.role === "owner").map((c) => c.id);
  assert.ok(ownerOnly.includes("upload") && ownerOnly.includes("tune") && ownerOnly.includes("operators"));
  for (const role of ["operator", null] as const) {
    const ids = forRole(baseCommands("2026-12-02"), role).map((c) => c.id);
    for (const id of ownerOnly) assert.ok(!ids.includes(id), `${id} offered to ${role}`);
    assert.ok(!shortcutsFor(role).some((s) => s.role === "owner"));
    const g = pressKey(start, { key: "g" }, 1, role);
    assert.equal(pressKey(g.state, { key: "o" }, 2, role).go, undefined);
  }
  assert.ok(forRole(baseCommands("x"), "owner").some((c) => c.id === "upload"));
  const g = pressKey(start, { key: "g" }, 1, "owner");
  assert.equal(pressKey(g.state, { key: "o" }, 2, "owner").go?.href, "/admin");
});

test("the palette reaches the new pages", () => {
  const ids = baseCommands("x").map((c) => c.id);
  for (const id of ["alerts", "plan", "shortcuts"]) assert.ok(ids.includes(id));
});
