/**
 * The WCAG 2.2 AA findings F-1 … F-8 (docs/ROADMAP.md, "Phase 0 findings") and the Journal's
 * hydration error, held fixed at the source. The e2e suite (e2e/routes.spec.ts) runs axe on every
 * route at three widths with an empty known-issues list; these catch a regression without a browser.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = (p: string) => readFileSync(p, "utf8");

test("the known-issues lists are empty: the axe gate and the console gate are at zero", () => {
  const known = JSON.parse(src("e2e/known-issues.json")) as { a11y: Record<string, string[]>; console: Record<string, string[]> };
  assert.deepEqual(Object.values(known.a11y).flat(), []);
  assert.deepEqual(Object.values(known.console).flat(), []);
});

test("F-1: the header logo links carry no aria-label that hides their visible words", () => {
  for (const p of ["components/AppShell.tsx", "components/EntryShell.tsx", "components/investor/PortalShell.tsx"]) {
    const s = src(p);
    assert.doesNotMatch(s, /aria-label="Meridian Capital —/, p);
    assert.match(s, /<Wordmark [^>]*label="Meridian Capital, [a-z ]+"/, p);
  }
  // The name is read from text that begins with the visible words, and the mark is then decorative.
  const logo = src("components/Logo.tsx");
  assert.match(logo, /decorative=\{Boolean\(label\)\}/);
  assert.match(logo, /<span className="sr-only">\{label\}<\/span>/);
});

test("F-2: the decorative 'Last' tag is drawn by CSS, not as text", () => {
  const s = src("components/Entrance.tsx");
  assert.match(s, /before:content-\['Last'\]/);
  assert.doesNotMatch(s, />\s*Last\s*</);
});

test("F-3: the emergency stop is a solid button with plane-coloured text", () => {
  const s = src("components/EmergencyStop.tsx");
  assert.match(s, /bg-critical px-5[^"]*text-\[color:var\(--plane\)\]/);
  assert.doesNotMatch(s, /bg-critical\/15 px-5/);
});

test("F-4: a return beside a P&L is not dimmed with opacity", () => {
  assert.doesNotMatch(src("components/management/kit.tsx"), /text-\[0\.85em\] opacity-/);
});

test("F-5: the fees panel's read-outs are not inside a <dl>", () => {
  const s = src("components/management/overview.tsx");
  assert.doesNotMatch(s, /<dl[^>]*>\s*<Readout/);
});

test("F-6/F-7: the heatmap is a group of buttons, two lines of six months on a phone", () => {
  const s = src("components/management/charts.tsx");
  assert.doesNotMatch(s, /role="grid"\s+aria-label/);
  assert.match(s, /grid-cols-\[2\.25rem_repeat\(6,minmax\(0,1fr\)\)_minmax\(0,1\.6fr\)\][^"]*sm:grid-cols-\[2\.25rem_repeat\(12/);
  assert.match(s, /i === 6 \? "max-sm:col-start-2"/);
});

test("F-8: the scrolling event feed can be reached by keyboard", () => {
  const s = src("components/LiveTape.tsx");
  assert.match(s, /role="log"[\s\S]{0,200}tabIndex=\{0\}/);
});

test("Journal: no date read during the prerender (React #418)", () => {
  const s = src("app/(desk)/journal/page.tsx");
  assert.doesNotMatch(s, /useState<string>\(istToday\)/);
  assert.match(s, /useState<string>\(""\)/);
});

test("heatmap cells: the accessible name contains the one-decimal figure the cell shows", () => {
  const s = src("components/management/charts.tsx");
  assert.match(s, /signedPercent\(v, 1\)\}, exactly \$\{signedPercent\(v, 2\)\}/);
  assert.match(s, /signedPercent\(row\.total, 1\)\}, exactly \$\{signedPercent\(row\.total, 2\)\}/);
});
