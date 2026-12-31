import { NextRequest, NextResponse } from "next/server";

import { csrfCookieName, csrfCookieOptions, csrfForSession } from "./lib/csrf";
import { INVESTOR_LOGIN_PATH, isInvestorZone, isPublicPath } from "./lib/publicPaths";
import {
  investorCookieName,
  openInvestorSession,
  openSession,
  sessionCookieName,
  staleInvestorCookieNames,
  staleSessionCookieNames,
} from "./lib/session-cookie";

// The public paths — the welcome, the investor landing, both sign-ins and what the
// browser fetches before anyone is signed in — are listed in lib/publicPaths.ts.

/**
 * The doors. No page, and no relayed call, is served without a session cookie this
 * deployment sealed and that has not expired — a made-up or altered cookie is
 * turned away here, before anything renders. (The control plane checks the token
 * inside again on every call.)
 *
 * Two audiences, two doors: the partners' portal and relay (/investor/portal,
 * /api/investor-proxy) open only with the investor cookie; everything else opens
 * only with the desk's. Each cookie is sealed under its own key, so neither opens
 * the other's door (lib/session-cookie.ts).
 */
export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (isPublicPath(pathname)) {
    return NextResponse.next();
  }

  if (isInvestorZone(pathname)) {
    const held = request.cookies.get(investorCookieName())?.value;
    if (await openInvestorSession(held)) return NextResponse.next();
    const response = pathname.startsWith("/api/") ? notSignedIn() : redirectTo(request, INVESTOR_LOGIN_PATH);
    for (const name of [investorCookieName(), ...staleInvestorCookieNames()]) {
      if (request.cookies.get(name)) dropCookie(response, request, name, "strict");
    }
    return response;
  }

  const held = request.cookies.get(sessionCookieName())?.value;
  const token = await openSession(held);
  if (token) {
    const response = NextResponse.next();
    // A page of a session that has no CSRF cookie yet (signed in before it existed) or a stale
    // one gets this session's, so its next change is not refused (lib/csrf.ts).
    if (!pathname.startsWith("/api/")) {
      const csrf = await csrfForSession(token);
      if (csrf && request.cookies.get(csrfCookieName())?.value !== csrf) {
        response.cookies.set({ name: csrfCookieName(), value: csrf, ...csrfCookieOptions() });
      }
    }
    return response;
  }

  // API relays answer with a status the client can act on; pages redirect.
  const response = pathname.startsWith("/api/") ? notSignedIn() : redirectToLogin(request, pathname);
  // A cookie that failed the check is worthless: drop it rather than send it again.
  for (const name of [sessionCookieName(), ...staleSessionCookieNames()]) {
    if (request.cookies.get(name)) dropCookie(response, request, name, "lax");
  }
  return response;
}

// A refusal is about this request's session, never about the address: no cache keeps it.
const NO_STORE = { headers: { "Cache-Control": "no-store" } };

function notSignedIn() {
  return NextResponse.json({ detail: "not signed in" }, { status: 401, ...NO_STORE });
}

function dropCookie(response: NextResponse, request: NextRequest, name: string, sameSite: "lax" | "strict") {
  response.cookies.set({ name, value: "", path: "/", maxAge: 0, httpOnly: true, secure: name.startsWith("__Host-") || request.nextUrl.protocol === "https:", sameSite });
}

function redirectTo(request: NextRequest, pathname: string) {
  const target = request.nextUrl.clone();
  target.pathname = pathname;
  target.search = "";
  return NextResponse.redirect(target, NO_STORE);
}

function redirectToLogin(request: NextRequest, pathname: string) {
  const target = request.nextUrl.clone();
  target.pathname = "/login";
  target.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname)}`;
  return NextResponse.redirect(target, NO_STORE);
}

// Everything a browser or home screen fetches *without* the session cookie has
// to bypass the sign-in redirect. A manifest is requested with credentials
// omitted, and iOS fetches the touch icon the same way — redirected to /login
// they receive HTML instead of an image, and the installed app shows a letter
// instead of the logo. iOS also probes /apple-touch-icon.png and
// /apple-touch-icon-precomposed.png at the root on its own, whatever the page
// declares, so any image, manifest or text file at the root is let through too.
// Only there: a page further down whose last part ends that way is a page.
//
// The public pages and the sign-in routes (lib/publicPaths.ts) are left out as well: all this function did for them
// was wave them through, but after a quiet spell it has to start first, about a second, and the welcome and sign-in
// pages are ready on the network's edge without it. Each is named whole: anything below or beside them comes through
// here (tests/proxyMatcher.test.ts holds this pattern against isPublicPath).
export const config = {
  matcher: [
    "/((?!_next/static|_next/image|icons/|[^/]*\\.(?:png|ico|svg|webmanifest|txt)$|(?:login|investor|investor/login|investor/activate|offline|status)?(?:\\.rsc|\\.segments/.+\\.segment\\.rsc)?$|sw\\.js$|api/(?:session|session/passkey|session/claim|investor/session|public-status)$).*)",
  ],
};
