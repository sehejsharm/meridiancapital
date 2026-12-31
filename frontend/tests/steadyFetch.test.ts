/**
 * Calls to the control plane over kept connections (lib/steadyFetch.ts), with real sockets: a server that asks for its
 * connections to be kept for a minute, and a line to it that can forget them without telling the caller, who then gets a
 * reset for the next thing sent. That is what a paused function finds when it wakes up.
 */
import { after, before, beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import { join } from "node:path";

import { connectionDied, steadyFetch } from "../lib/steadyFetch.ts";

const got: string[] = [];
const server = http.createServer((q, r) => { let body = ""; q.on("data", (x) => (body += x)); q.on("end", () => { got.push(`${q.method} ${q.url} ${body}`.trim()); r.end("ok"); }); });
server.keepAliveTimeout = 60_000;                       // Node says so to the caller, as Caddy does on the VM
const lines = new Set<{ lost: boolean; a: net.Socket; b: net.Socket }>();
const wire = net.createServer((a) => {
  const line = { lost: false, a, b: net.connect((server.address() as net.AddressInfo).port, "127.0.0.1") };
  lines.add(line);
  a.on("data", (x) => (line.lost ? a.resetAndDestroy() : line.b.write(x)));
  line.b.on("data", (x) => { if (!line.lost) a.write(x); });
  a.on("error", () => line.b.destroy());
  line.b.on("error", () => undefined);
  a.on("close", () => { lines.delete(line); line.b.destroy(); });
});
let base = "";
let clock = 1_000_000;
const call = async (path: string, init: RequestInit = {}) => (await steadyFetch(`${base}${path}`, init, () => clock)).text();
const loseAll = () => { for (const l of lines) { l.lost = true; l.b.destroy(); } };
/** A page's worth of kept connections. */
const fill = async () => { await Promise.all(Array.from({ length: 12 }, (_, i) => call(`/fill${i}`))); assert.ok(lines.size >= 8, String(lines.size)); got.length = 0; };

before(async () => {
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  await new Promise<void>((r) => wire.listen(0, "127.0.0.1", r));
  base = `http://127.0.0.1:${(wire.address() as net.AddressInfo).port}`;
});
after(() => { for (const l of lines) { l.a.destroy(); l.b.destroy(); } wire.close(); server.closeAllConnections(); server.close(); });
beforeEach(fill);

test("without it, what is sent on a connection that has died fails", async () => {
  loseAll();
  const answers = await Promise.allSettled(Array.from({ length: 12 }, () => fetch(`${base}/x`)));
  const failed = answers.filter((a) => a.status === "rejected");
  assert.ok(failed.length >= 4 && failed.every((a) => connectionDied((a as PromiseRejectedResult).reason)), JSON.stringify(answers.length));
});

test("a page's reads all come back when every kept connection has died, also when more are left over than are asked", async () => {
  for (const asked of [12, 12, 5, 1, 12, 3, 12]) {
    loseAll();
    const answers = await Promise.all(Array.from({ length: asked }, (_, i) => call(`/r${i}`)));
    assert.deepEqual(answers, Array(asked).fill("ok"));
    await fill();
  }
});

test("an action is sent once, on a live connection, whatever has died in the meantime", async () => {
  for (let round = 0; round < 10; round++) {
    loseAll();
    clock += 4_100;
    assert.equal(await call("/stop", { method: "POST", body: "{}" }), "ok");
    assert.deepEqual(got, ["GET /health", "POST /stop {}"]);
    await fill();
  }
});

test("so are several at once", async () => {
  for (let round = 0; round < 10; round++) {
    loseAll();
    clock += 60_000;
    const sent = await Promise.all(["/stop?1", "/stop?2", "/stop?3"].map((p) => call(p, { method: "POST" })));
    assert.deepEqual(sent, ["ok", "ok", "ok"]);
    assert.deepEqual([...got].sort(), ["GET /health", "GET /health", "GET /health", "POST /stop?1", "POST /stop?2", "POST /stop?3"]);
    await fill();
  }
});

test("when something has just been answered, an action goes straight out", async () => {
  clock += 3_900;
  assert.equal(await call("/stop", { method: "POST" }), "ok");
  assert.deepEqual(got, ["POST /stop"]);
});

test("an action is never sent a second time", async () => {
  loseAll();
  await assert.rejects(call("/stop", { method: "POST" }), connectionDied);     // something was just answered, so no question before it
  assert.deepEqual(got, []);
});

test("a server that is down is said at once, and one that does not answer the question does not hold up an action for long", async () => {
  clock += 60_000;
  let t = performance.now();
  for (const method of ["GET", "POST"]) await assert.rejects(steadyFetch("http://127.0.0.1:9/x", { method }, () => clock), (e) => !connectionDied(e));
  assert.ok(performance.now() - t < 1_000);
  const mute = http.createServer((q, r) => { if (q.url !== "/health") r.end("done"); }).listen(0, "127.0.0.1");
  await new Promise((r) => mute.once("listening", r));
  t = performance.now();
  const answer = await steadyFetch(`http://127.0.0.1:${(mute.address() as net.AddressInfo).port}/stop`, { method: "POST" }, () => clock);
  assert.equal(await answer.text(), "done");
  assert.ok(performance.now() - t < 2_500);
  mute.closeAllConnections(); mute.close();
});

test("every call to the control plane goes through it", () => {
  const files = (dir: string): string[] => readdirSync(dir).flatMap((n) => { const p = join(dir, n); return statSync(p).isDirectory() ? files(p) : [p]; });
  for (const p of [...files("app/api"), "lib/server-api.ts", "lib/statusSource.ts", ...files("lib/investor")].filter((f) => /\.tsx?$/.test(f))) {
    const src = readFileSync(p, "utf8");
    if (/apiBase\(\)\}|controlPlane\(/.test(src)) assert.ok(!/(?<![\w.])fetch\(/.test(src), `${p} calls the control plane on its own`);
  }
});
