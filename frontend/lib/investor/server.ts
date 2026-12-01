/**
 * Server-only pieces of the partners' session: reading, setting and clearing the
 * investor cookie, and the shared refusals of the investor route handlers.
 * The desk's helpers (lib/server-api.ts) never read this cookie.
 */

import "server-only";
import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import {
  investorCookieName,
  investorCookieOptions,
  openInvestorSession,
  sealInvestorSession,
  staleInvestorCookieNames,
} from "../session-cookie";

export const NO_STORE = { "Cache-Control": "no-store, private", Pragma: "no-cache" } as const;

/** The partner's control-plane token from this request's investor cookie, if genuine and current. */
export async function investorToken(): Promise<string | null> {
  const store = await cookies();
  return openInvestorSession(store.get(investorCookieName())?.value);
}

export async function setInvestorCookie(response: NextResponse, token: string, expiresIn: number): Promise<void> {
  response.cookies.set({ name: investorCookieName(), value: await sealInvestorSession(token, expiresIn), ...investorCookieOptions() });
  for (const stale of staleInvestorCookieNames()) clearCookie(response, stale);
}

export function clearInvestorCookie(response: NextResponse): void {
  clearCookie(response, investorCookieName());
  for (const stale of staleInvestorCookieNames()) clearCookie(response, stale);
}

function clearCookie(response: NextResponse, name: string): void {
  const { secure } = investorCookieOptions();
  response.cookies.set({ name, value: "", path: "/", maxAge: 0, httpOnly: true, secure: name.startsWith("__Host-") || secure, sameSite: "strict" });
}

export function foreign(): NextResponse {
  return NextResponse.json({ detail: "refused: this request did not come from the portal itself" }, { status: 403, headers: NO_STORE });
}
