/**
 * Every control that can halt, sell or stop a running program, pressed in a real browser against a real API.
 *
 *   node scripts/controls-flow.cjs      (dashboard on :3100, the throwaway API on :8090)
 *
 * It uploads a small program that behaves like a trading one and never trades (it "holds" a made-up trade, reads
 * the desk's control file, sells and exits on Ctrl-C), runs it on paper, presses each button and checks three
 * things: the request names the program, the API accepts it, and the program did what the button says.
 *
 * Why it exists: Halt and Flatten on Today and Controls used to go out without the program's id and were refused,
 * with every unit test passing: each side was tested against its own idea of the other (22 Dec 2026).
 *
 * Everything is made up and local (backend/scripts/site_check_server.py); nothing reaches a broker.
 */
const { createHmac } = require("node:crypto");
const { chromium } = require("playwright");

const SECRET = (process.env.MERIDIAN_RELAY_SECRET ||= "site-check-relay-" + "r".repeat(32));
const BASE = process.env.CONTROLS_FLOW_BASE || "http://127.0.0.1:3100";
const API = process.env.CONTROLS_FLOW_API || "http://127.0.0.1:8090";
const DEVICE = "site-check-device-" + "c".repeat(32);
const OPERATOR = process.env.MERIDIAN_OPERATOR || "sehej";
const ID = "controls-check";

const PROGRAM = String.raw`"""Behaves like a trading program and never trades: made-up figures, no broker, no network."""
import json, os, signal, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
CONTROL_FILE = HERE / "gk50k_control.json"
stop = []


def control_state():
    try:
        data = json.loads(CONTROL_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def status(held, state="RUNNING"):
    now = datetime.now(IST).isoformat(timespec="milliseconds")
    d = {"ts": now, "pid": os.getpid(), "state": state, "equity": 50000.0, "day_start_equity": 50000.0,
         "peak_equity": 50000.0, "realised_today": 0.0, "spot": 25500.0}
    if held:
        d["position"] = {"right": "CE", "strike": 25500, "qty": 65, "lots": 1, "entry": 150.0, "live_premium": 151.0,
                         "stop_price": 120.0, "tsym": "NIFTY25500CE", "opened_ts": held}
    tmp = HERE / ".controls_status.json.tmp"
    tmp.write_text(json.dumps(d))
    os.replace(tmp, HERE / "controls_status.json")


def main():
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    held, halted, done = datetime.now(IST).isoformat(timespec="seconds"), False, []
    while not stop:
        c = control_state()
        if (c.get("entries") == "halt") != halted:
            halted = not halted
            print("FLOW halted" if halted else "FLOW entries allowed", flush=True)
        sell = (c.get("exit_now") or {}).get("id")
        if sell and sell not in done:
            done.append(sell)
            held = None
            print("FLOW sold on the desk's order, still running", flush=True)
        status(held)
        time.sleep(0.25)
    print("FLOW sold on the way out" if held else "FLOW flat on the way out", flush=True)


if __name__ == "__main__":
    print("FLOW started", "--live" if "--live" in sys.argv else "--paper", flush=True)
    main()
`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sign = (text) => createHmac("sha256", SECRET).update(text).digest("base64url");
function relayToken() {
  const ts = String(Math.floor(Date.now() / 1000));
  return `v1.${ts}.${sign(`meridian-relay-v1:${ts}`)}`;
}

async function main() {
  const common = { "Content-Type": "application/json", "X-Meridian-Device": DEVICE };
  const login = await fetch(`${API}/api/auth/login`, {
    method: "POST",
    headers: { ...common, "X-Meridian-Relay": relayToken() },
    body: JSON.stringify({ operator: OPERATOR, password: "site-check" }),
  });
  if (!login.ok) throw new Error(`sign-in to the check API failed: ${login.status}`);
  const { token } = await login.json();
  const c = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
  const csrf = `v1.${sign(`meridian-csrf-v1:${c.sub ?? ""}:${c.dev ?? ""}:${c.at ?? c.iat ?? ""}`)}`;
  const { sealSession } = await import("../lib/session-cookie.ts");
  const cookie = await sealSession(token, 1800);

  async function api(method, path, body) {
    const r = await fetch(API + path, {
      method,
      headers: { ...common, Authorization: `Bearer ${token}`, "X-Meridian-Relay": relayToken(), "X-Meridian-CSRF": csrf },
      body: body && JSON.stringify(body),
    });
    const text = await r.text();
    if (!r.ok) throw new Error(`${method} ${path} answered ${r.status}: ${text.slice(0, 200)}`);
    return JSON.parse(text);
  }
  const mine = async () => (await api("GET", "/api/status")).fleet.algos.find((a) => a.algo_id === ID);
  const said = async (after) => (await api("GET", `/api/events?limit=200&after_id=${after}`)).events.map((e) => e.message);
  const lastId = async () => (await api("GET", "/api/events?limit=1")).events[0]?.id ?? 0;
  /** Waits for something to become true; false when it has not in time. */
  async function until(what, ms = 8000) {
    for (const end = Date.now() + ms; Date.now() < end; await sleep(200)) if (await what()) return true;
    return false;
  }

  await api("POST", "/api/algos", { name: "Controls check", algo_id: ID, source: PROGRAM });
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  let failed = 0;

  /** Starts the program if it is not running (holding a made-up trade), then presses one button on one page. */
  async function press(where, button, { does, running, first, phrase, field = /type flatten/i }) {
    if (!(await mine()).running) {
      const from = await lastId();
      await api("POST", `/api/algos/${ID}/start`, { mode: "paper" });
      await until(async () => (await said(from)).some((m) => m.includes("FLOW started")) && (await mine()).running);
      await sleep(1200); // its first status, with the trade it holds
    }
    const phone = where === "/today";
    const context = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1366, height: 900 }, locale: "en-IN", bypassCSP: true });
    await context.addCookies([{ name: "meridian_session", value: cookie, domain: new URL(BASE).hostname, path: "/" }]);
    await context.addInitScript(() => {
      sessionStorage.setItem("meridian_tab_signed_in", "1");
      sessionStorage.setItem("meridian_signed_at", String(Date.now()));
    });
    const page = await context.newPage();
    const sent = [];
    page.on("response", async (r) => {
      if (r.request().method() === "POST" && /\/(control\/[a-z-]+|stop)$/.test(new URL(r.url()).pathname)) {
        sent.push({ body: r.request().postDataJSON() ?? {}, status: r.status(), id: r.headers()["x-request-id"], answer: await r.text().catch(() => "") });
      }
    });
    const from = await lastId();
    let trouble = "";
    try {
      await page.goto(BASE + where, { waitUntil: "domcontentloaded" });
      if (first) await page.getByRole("button", { name: first, exact: true }).click({ timeout: 15000 });
      if (phrase) await page.getByLabel(field).first().fill(phrase, { timeout: 15000 });
      await page.getByRole("button", { name: button, exact: true }).first().click({ timeout: 15000 });
      if (!(await until(async () => (await said(from)).some((m) => m.includes(does))))) trouble = `the program never said "${does}"`;
      if (!(await until(async () => Boolean((await mine()).running) === running, 4000))) trouble ||= `the program is ${running ? "not " : "still "}running`;
      // Selling and stopping is answered once the program has exited, after its last words are in the journal.
      if (!(await until(() => sent.length > 0))) trouble ||= "the control's request was never answered";
      else if (sent.at(-1).status !== 200) trouble ||= "the API refused it";
      const named = where.startsWith("/algos/") || first ? true : sent.at(-1)?.body.algo_id === ID;
      if (!named) trouble = `the request did not name the program: ${JSON.stringify(sent.at(-1)?.body)}`;
      if (sent.length && !sent.at(-1).id) trouble ||= "its answer carries no request id, so it cannot be followed in the logs";
    } catch (e) {
      trouble = String(e).split("\n")[0];
    }
    if (trouble) failed += 1;
    console.log(`${trouble ? "FAIL" : "ok  "} ${where}: ${button}${trouble ? `  (${trouble}; answered ${sent.map((s) => `${s.status} ${s.answer.slice(0, 160)}`)})` : ""}`);
    await context.close();
  }

  try {
    await press("/today", "Halt new entries", { does: "FLOW halted", running: true });
    await press("/today", "Allow entries again", { does: "FLOW entries allowed", running: true });
    await press("/controls", "Halt new entries", { does: "FLOW halted", running: true });
    await press("/controls", "Resume", { does: "FLOW entries allowed", running: true });
    await press("/today", "Sell now, keep running", { does: "FLOW sold on the desk's order", running: true, phrase: "FLATTEN", field: /type flatten/i });
    await press("/today", "Sell and stop", { does: "on the way out", running: false, phrase: "FLATTEN" });
    await press("/controls", "Sell now, keep running", { does: "FLOW sold on the desk's order", running: true, phrase: "FLATTEN" });
    await press("/controls", "Flatten now", { does: "on the way out", running: false, phrase: "FLATTEN" });
    await press(`/algos/${ID}`, "Stop", { does: "FLOW sold on the way out", running: false });
    await press("/controls", "Confirm", { does: "FLOW sold on the way out", running: false, first: "Stop everything", phrase: "NUKE ALL", field: "Confirmation phrase" });
  } finally {
    await browser.close();
    if ((await mine())?.running) await api("POST", `/api/algos/${ID}/stop`, {});
    await api("DELETE", `/api/algos/${ID}`);
  }
  console.log(failed ? `${failed} of 10 controls did not do what they say` : "all 10 controls do what they say");
  process.exitCode = failed ? 1 : 0;
}

main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
