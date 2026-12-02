/**
 * Folds what an `E2E_RECORD=1` run saw (e2e/.observed/*.json) into
 * e2e/known-issues.json: the union over the three widths of each route's serious or
 * critical axe rules and console errors. The "fixme" section is kept as it is.
 *
 *   E2E_RECORD=1 npx playwright test --project=w1280 --project=w820 --project=w390
 *   node e2e/record-baseline.cjs
 *
 * Only for taking stock (Phase 0) or after fixing something: a new entry in the list
 * is a finding, and it belongs in docs/ROADMAP.md with the route and the evidence.
 */
const fs = require("node:fs");
const path = require("node:path");

const dir = path.join(__dirname, ".observed");
const file = path.join(__dirname, "known-issues.json");
const known = JSON.parse(fs.readFileSync(file, "utf8"));
const a11y = {};
const consoleErrors = {};
// A console line carries a URL with a port and sometimes a timestamp: keep the stable part.
const stable = (line) => line.replace(/https?:\/\/[^\s)]+/g, "").replace(/\s+/g, " ").trim().slice(0, 120);

for (const name of fs.readdirSync(dir).filter((f) => f.endsWith(".json")).sort()) {
  const seen = JSON.parse(fs.readFileSync(path.join(dir, name), "utf8"));
  for (const id of seen.a11y) (a11y[seen.route] ??= new Set()).add(id);
  for (const line of seen.console) (consoleErrors[seen.route] ??= new Set()).add(stable(line));
}
const sorted = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, [...o[k]].sort()]));
fs.writeFileSync(file, `${JSON.stringify({ a11y: sorted(a11y), console: sorted(consoleErrors), fixme: known.fixme ?? {} }, null, 2)}\n`);
console.log(`known-issues.json: ${Object.keys(a11y).length} route(s) with axe findings, ${Object.keys(consoleErrors).length} with console errors`);
