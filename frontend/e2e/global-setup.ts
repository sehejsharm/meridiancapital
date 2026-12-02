/**
 * Signs in once per run, the way scripts/site-check.cjs does, and leaves the result
 * in e2e/.auth/state.json (git-ignored) for every worker:
 *
 *  - desk: the check API's password sign-in from its pre-approved device, then the
 *    token sealed into the dashboard's own session cookie (lib/session-cookie.ts);
 *  - partner: the dashboard's own partner session route (/api/investor/session) with
 *    the demo partner's username, password and a TOTP code. Each code is accepted
 *    once, so this happens here and nowhere else.
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

import { sealSession } from "../lib/session-cookie";
import {
  API_URL,
  BASE_URL,
  DATA_DIR,
  DEMO_DESK_OPERATOR,
  DEMO_DESK_PASSWORD,
  DEMO_DEVICE,
  DEMO_PARTNER,
  DEMO_TOTP_SECRET,
  type E2EState,
  STATE_FILE,
  relayToken,
  totp,
} from "./support";

async function api<T>(p: string, token: string): Promise<T> {
  const res = await fetch(`${API_URL}${p}`, { headers: { Authorization: `Bearer ${token}`, "X-Meridian-Relay": relayToken() } });
  if (!res.ok) throw new Error(`${p} answered ${res.status}`);
  return (await res.json()) as T;
}

export default async function globalSetup(): Promise<void> {
  const login = await fetch(`${API_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian-Device": DEMO_DEVICE, "X-Meridian-Relay": relayToken() },
    body: JSON.stringify({ operator: DEMO_DESK_OPERATOR, password: DEMO_DESK_PASSWORD }),
  });
  if (!login.ok) throw new Error(`desk sign-in to the check API failed: ${login.status} (is site_check_server.py running with the same MERIDIAN_RELAY_SECRET?)`);
  const { token, expires_in: expiresIn } = (await login.json()) as { token: string; expires_in?: number };
  const deskCookie = await sealSession(token, expiresIn ?? 1800);

  const funds = await api<{ funds: { id: number | string }[] }>("/api/fund/funds", token);
  const investors = await api<{ investors: { id: number | string; name: string }[] }>("/api/fund/investors", token);
  const investor = investors.investors.find((i) => i.name === "Demo Investor A") ?? investors.investors[0];

  // The partner signs in through the dashboard, so the cookie is exactly what a browser would hold.
  let partnerCookie: string | null = null;
  const partnerSignIn = () =>
    fetch(`${BASE_URL}/api/investor/session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...DEMO_PARTNER, totp: totp(DEMO_TOTP_SECRET) }),
    });
  let partner = await partnerSignIn();
  if (partner.status === 401) {
    // A code is accepted once: a second run inside the same 30 seconds waits for the next one.
    await new Promise((r) => setTimeout(r, 30_000 - (Date.now() % 30_000) + 500));
    partner = await partnerSignIn();
  }
  if (partner.ok) {
    const set = partner.headers.getSetCookie().find((c) => /^(__Host-)?meridian_investor=/.test(c));
    if (set) partnerCookie = decodeURIComponent(set.split(";")[0].replace(/^(__Host-)?meridian_investor=/, ""));
  }
  if (!partnerCookie) throw new Error(`partner sign-in through /api/investor/session failed: ${partner.status}`);

  const state: E2EState = {
    deskCookie,
    partnerCookie,
    tradeId: readFileSync(path.join(DATA_DIR, "trade_id"), "utf8").trim(),
    fundId: funds.funds[0] ? String(funds.funds[0].id) : null,
    investorId: investor ? String(investor.id) : null,
  };
  mkdirSync(path.dirname(STATE_FILE), { recursive: true });
  writeFileSync(STATE_FILE, JSON.stringify(state), { mode: 0o600 });
}
