/**
 * Shared by the end-to-end suite: where the servers are, how a browser is signed in,
 * and the route map. Runs only against the throwaway check API
 * (backend/scripts/site_check_server.py: made-up data, no broker, public demo
 * credentials) and a local production build of the dashboard. Never point it at a
 * real deployment.
 */
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

export const BASE_URL = process.env.E2E_BASE_URL || "http://127.0.0.1:3100";
export const API_URL = process.env.E2E_API_URL || "http://127.0.0.1:8090";
export const DATA_DIR = process.env.E2E_DATA_DIR || path.join(os.tmpdir(), "meridian-e2e");
export const STATE_FILE = path.join(__dirname, ".auth", "state.json");

// A test-only value shared by the check API, the dashboard under test and this suite.
// The session cookie is sealed under a key derived from it (lib/session-cookie.ts).
export const RELAY_SECRET = (process.env.MERIDIAN_RELAY_SECRET ||= "e2e-relay-secret-" + "e".repeat(32));

/** The relay's signature the check API demands on every call (lib/server-api.ts relayToken). */
export function relayToken(nowMs = Date.now()): string {
  const ts = String(Math.floor(nowMs / 1000));
  return `v1.${ts}.${createHmac("sha256", RELAY_SECRET).update(`meridian-relay-v1:${ts}`).digest("base64url")}`;
}

// The check API's demo partner and device (backend/scripts/site_check_server.py; made up, local only).
export const DEMO_DEVICE = "site-check-device-" + "c".repeat(32);
export const DEMO_DESK_PASSWORD = "site-check";
// The check API's owner account (backend MERIDIAN_OPERATOR default): a sign-in names its account.
export const DEMO_DESK_OPERATOR = process.env.MERIDIAN_OPERATOR || "sehej";
export const DEMO_PARTNER = { username: "demo.investor", password: "site-check-investor" };
export const DEMO_TOTP_SECRET = "MERIDIANSITECHECKDEMOTOTP234567A";

export function totp(base32: string, nowMs = Date.now()): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of base32.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(nowMs / 30000)));
  const mac = createHmac("sha1", key).update(counter).digest();
  const o = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}

/** What global-setup signed in and looked up, for every worker. */
export interface E2EState {
  deskCookie: string;
  partnerCookie: string | null;
  tradeId: string;
  fundId: string | null;
  investorId: string | null;
}

export function loadState(): E2EState {
  return JSON.parse(readFileSync(STATE_FILE, "utf8")) as E2EState;
}

export type Audience = "public" | "desk" | "partner";

export interface Route {
  /** Stable name: the snapshot file and the key in the baselines. */
  name: string;
  path: (s: E2EState) => string | null;
  audience: Audience;
}

const fixed = (p: string) => () => p;

/** Every page of the dashboard (docs/ARCHITECTURE.md, "Routes"). */
export const ROUTES: Route[] = [
  { name: "welcome", path: fixed("/"), audience: "public" },
  { name: "investor", path: fixed("/investor"), audience: "public" },
  { name: "investor-login", path: fixed("/investor/login"), audience: "public" },
  { name: "investor-activate", path: fixed("/investor/activate"), audience: "public" },
  { name: "investor-portal", path: fixed("/investor/portal"), audience: "partner" },
  { name: "login", path: fixed("/login"), audience: "public" },
  { name: "offline", path: fixed("/offline"), audience: "public" },
  { name: "status", path: fixed("/status"), audience: "public" },
  { name: "operator", path: fixed("/operator"), audience: "desk" },
  { name: "admin", path: fixed("/admin"), audience: "desk" },
  { name: "management", path: fixed("/management"), audience: "desk" },
  { name: "management-funds", path: fixed("/management/funds"), audience: "desk" },
  { name: "management-fund", path: (s) => (s.fundId ? `/management/funds/${encodeURIComponent(s.fundId)}` : null), audience: "desk" },
  { name: "management-investors", path: fixed("/management/investors"), audience: "desk" },
  {
    name: "management-investor",
    path: (s) => (s.investorId ? `/management/investors/${encodeURIComponent(s.investorId)}` : null),
    audience: "desk",
  },
  { name: "management-reports", path: fixed("/management/reports"), audience: "desk" },
  { name: "management-updates", path: fixed("/management/updates"), audience: "desk" },
  { name: "management-analytics", path: fixed("/management/analytics"), audience: "desk" },
  { name: "desk", path: fixed("/desk"), audience: "desk" },
  { name: "metrics", path: fixed("/metrics"), audience: "desk" },
  { name: "algos", path: fixed("/algos"), audience: "desk" },
  { name: "algo", path: fixed("/algos/check"), audience: "desk" },
  { name: "trades", path: fixed("/trades"), audience: "desk" },
  { name: "trade", path: (s) => `/trades/${encodeURIComponent(s.tradeId)}`, audience: "desk" },
  { name: "reports", path: fixed("/reports"), audience: "desk" },
  { name: "analytics", path: fixed("/analytics"), audience: "desk" },
  { name: "journal", path: fixed("/journal"), audience: "desk" },
  { name: "replay", path: fixed("/replay"), audience: "desk" },
  { name: "reliability", path: fixed("/reliability"), audience: "desk" },
  { name: "strategy", path: fixed("/strategy"), audience: "desk" },
  { name: "controls", path: fixed("/controls"), audience: "desk" },
  { name: "today", path: fixed("/today"), audience: "desk" },
  { name: "alerts", path: fixed("/alerts"), audience: "desk" },
  { name: "plan", path: fixed("/plan"), audience: "desk" },
];
