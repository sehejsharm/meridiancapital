/**
 * Contract check: does the API still answer what the dashboard says it answers?
 *
 * Every `apiGet<Type>("/path")` in the dashboard is a promise about the API that nothing checked:
 * the API returns plain objects (no response models) and the types here are written by hand, so a
 * renamed or newly empty field reached the page as `undefined`. This finds each of those calls in
 * the source, asks a throwaway API (backend/scripts/site_check_server.py, made-up data) for the real
 * answer, and has the TypeScript compiler decide whether the answer fits the type.
 *
 *   node scripts/contract-check.cjs <trade id>      (API on :8090; CONTRACT_API to change it)
 *
 * A field the API sends and the type does not name is fine. A field the type promises that is
 * missing, null or of another type fails, and so does a call this script has no sample path for.
 */
const { createHmac } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

const ROOT = path.resolve(__dirname, "..");
const API = process.env.CONTRACT_API || "http://127.0.0.1:8090";
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(API)) throw new Error("the contract check runs against a local throwaway API only");
// The same secret as the check API (site_check_server.py).
const RELAY_SECRET = process.env.MERIDIAN_RELAY_SECRET || "site-check-relay-" + "r".repeat(32);
const tradeId = process.argv[2] || "1";
const today = new Date(Date.now() + 5.5 * 3600_000).toISOString().slice(0, 10);

/** Calls whose path has a variable part: what to ask for. `*` stands for each `${…}`. */
const SAMPLES = {
  "/trades/*/detail": [`/trades/${tradeId}/detail`],
  "/trades/*/review": [`/trades/${tradeId}/review`],
  "/reliability?days=*": ["/reliability?days=30"],
  "/replay*": ["/replay", `/replay?day=${today}`],
  "/reports*": ["/reports", `/reports?period=${today.slice(0, 7)}`],
  "/tax*": ["/tax"],
  "/tearsheet?*": ["/tearsheet?algo=check"],
  "/logs?*": [`/logs?day=${today}`],
  "/premarket*": ["/premarket"],
  "/planner/week?start=*&days=7": [`/planner/week?start=${today}&days=7`],
  "/algos/*": ["/algos/check"],
  "/algos/*/shadow": ["/algos/check/shadow"],
  "/algos/*/removal": ["/algos/check/removal"],
  "/algos/*/versions/*": ["/algos/check/versions/1"],
  "/control/exit-settings?algo_id=*": ["/control/exit-settings?algo_id=check"],
  "/equity?limit=600&daily=0*": ["/equity?limit=600&daily=0", "/equity?limit=600&daily=0&algo=check"],
  "/trades?limit=80&summary=0*": ["/trades?limit=80&summary=0", "/trades?limit=80&summary=0&algo=check"],
  "/snapshot?algo=*": ["/snapshot?algo=check"],
  "/market/chain*": ["/market/chain", "/market/chain?algo=check"],
  "/market/expiry-outlook*": ["/market/expiry-outlook", "/market/expiry-outlook?algo=check"],
  "/views?page=*": ["/views?page=blotter"],
};
/** Not checked here, and why. */
const SKIPPED = {
  "/news": "outside news sites",
  "/market/nifty": "outside market data",
  "/desk/metrics": "outside market data",
  "/algos/*/diff?a=*&b=*&context=*": "needs two versions of one algorithm",
  "/backtests/*/compare": "needs an imported backtest",
};

const relayToken = () => {
  const at = String(Math.floor(Date.now() / 1000));
  return `v1.${at}.${createHmac("sha256", RELAY_SECRET).update(`meridian-relay-v1:${at}`).digest("base64url")}`;
};

function sources(dir) {
  return fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true }).flatMap((e) => {
    const rel = path.join(dir, e.name);
    return e.isDirectory() ? sources(rel) : /\.tsx?$/.test(e.name) ? [rel] : [];
  });
}

/** Every `apiGet<T>(path)`, `usePoll<T>(path)`, `usePolled<T>(path)` with a path written in place. */
function calls(file, text) {
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const found = [];
  const visit = (n) => {
    if (ts.isCallExpression(n) && n.typeArguments?.length === 1 && ts.isIdentifier(n.expression)
      && ["apiGet", "usePoll", "usePolled"].includes(n.expression.text) && n.arguments.length) {
      const a = n.arguments[0];
      const type = n.typeArguments[0].getText(sf);
      const shape = ts.isStringLiteralLike(a) ? a.text
        : ts.isTemplateExpression(a) ? a.head.text + a.templateSpans.map((s) => "*" + s.literal.text).join("") : null;
      if (shape && type !== "T" && type !== "unknown") {
        found.push({ file, type, shape, line: sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1 });
      }
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return found;
}

/** Long lists cut to one element of each shape, so the compiler sees every variant and not every row. */
function trim(v) {
  if (Array.isArray(v)) {
    const seen = new Map();
    for (const e of v) {
      const kind = JSON.stringify(e, (k, x) => (k && x !== null && typeof x !== "object" ? typeof x : x))?.slice(0, 4000);
      if (!seen.has(kind) && seen.size < 40) seen.set(kind, trim(e));
    }
    return [...seen.values()];
  }
  if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, trim(x)]));
  return typeof v === "string" && v.length > 200 ? v.slice(0, 200) : v;
}

(async () => {
  const login = await fetch(`${API}/api/auth/login`, { method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian-Device": "site-check-device-" + "c".repeat(32), "X-Meridian-Relay": relayToken() },
    body: JSON.stringify({ operator: process.env.MERIDIAN_OPERATOR || "sehej", password: "site-check" }) });
  if (!login.ok) { console.error("sign-in to the check API failed:", login.status); process.exit(1); }
  const { token } = await login.json();
  const get = async (p) => {
    const r = await fetch(`${API}/api${p}`, { headers: { Authorization: `Bearer ${token}`, "X-Meridian-Relay": relayToken() } });
    if (!r.ok) throw new Error(`answered ${r.status}`);
    return r.json();
  };

  const all = ["app", "components", "lib"].flatMap(sources).flatMap((f) => calls(f, fs.readFileSync(path.join(ROOT, f), "utf8")));
  const problems = [], extra = new Map();
  let checked = 0;
  for (const c of all) {
    if (SKIPPED[c.shape]) continue;
    const asks = c.shape.includes("*") ? SAMPLES[c.shape] : [c.shape];
    if (!asks) { problems.push(`${c.file}:${c.line} ${c.shape}: no sample path; add one to SAMPLES (or SKIPPED, with the reason)`); continue; }
    for (const p of asks) {
      try {
        const n = checked++;
        const answer = trim(await get(p));
        // The type is judged inside its own file, so a type that file does not export works too.
        const lines = extra.get(c.file) ?? [];
        lines.push({ c, p, text: `const __answer${n} = ${JSON.stringify(answer)} as const;\nexport const __contract${n}: ${c.type} = null as unknown as __Plain<typeof __answer${n}>;\n` });
        extra.set(c.file, lines);
      } catch (e) { problems.push(`${c.file}:${c.line} GET ${p}: ${e.message}`); }
    }
  }

  const cfg = ts.parseJsonConfigFileContent(ts.readConfigFile(path.join(ROOT, "tsconfig.json"), ts.sys.readFile).config, ts.sys, ROOT);
  const options = { ...cfg.options, incremental: false, noEmit: true };
  const host = ts.createCompilerHost(options, true);
  const readFile = host.readFile.bind(host), at = new Map();
  const PLAIN = "\ntype __Plain<T> = T extends object ? { -readonly [K in keyof T]: __Plain<T[K]> } : T;\n";
  const patched = new Map([...extra].map(([f, lines]) => {
    const text = fs.readFileSync(path.join(ROOT, f), "utf8") + PLAIN;
    let pos = text.length;
    at.set(path.join(ROOT, f), lines.map((l) => ({ ...l, from: pos, to: (pos += l.text.length) })));
    return [path.join(ROOT, f), text + lines.map((l) => l.text).join("")];
  }));
  host.readFile = (f) => patched.get(path.resolve(f)) ?? readFile(f);
  host.getSourceFile = (f, v) => { const t = host.readFile(f); return t === undefined ? undefined : ts.createSourceFile(f, t, v, true); };
  const program = ts.createProgram([...patched.keys(), path.join(ROOT, "next-env.d.ts")], options, host);
  for (const [f, spans] of at) {
    for (const d of program.getSemanticDiagnostics(program.getSourceFile(f))) {
      const s = spans.find((x) => d.start >= x.from && d.start < x.to);
      if (!s) continue;
      // The innermost line of the message names the field; the outer ones only restate the whole object.
      const lines = ts.flattenDiagnosticMessageText(d.messageText, "\n").split("\n").map((l) => l.trim());
      const trail = lines.filter((l) => /^The types of|^Types of property|is missing|not assignable to type/.test(l)).slice(-3).map((l) => l.slice(0, 220));
      problems.push(`${s.c.file}:${s.c.line} GET ${s.p} does not fit ${s.c.type.slice(0, 60)}:\n      ${trail.join("\n      ")}`);
    }
  }
  for (const p of problems) console.log("FAIL ", p);
  console.log(`${checked} answers checked against ${new Set(all.map((c) => c.type)).size} types from ${all.length} calls; ${problems.length} problem(s); ${all.filter((c) => SKIPPED[c.shape]).length} call(s) skipped`);
  process.exit(problems.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
