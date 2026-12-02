/**
 * The page's side of the CSRF token (lib/csrf.ts): read from its cookie and sent back in
 * X-Meridian-CSRF with every change relayed through /api/proxy. A page on another site
 * cannot read this cookie, so it cannot send the header.
 */

const NAMES = ["__Host-meridian_csrf", "meridian_csrf"];

export function csrfFromCookie(cookie: string): string | null {
  for (const part of cookie.split(";")) {
    const eq = part.indexOf("=");
    if (eq < 0) continue;
    const name = part.slice(0, eq).trim();
    if (NAMES.includes(name)) {
      const value = part.slice(eq + 1).trim();
      if (value) return value;
    }
  }
  return null;
}

/** The header to add to a change, or nothing (no cookie: the relay will say to reload). */
export function csrfHeaders(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const token = csrfFromCookie(document.cookie);
  return token ? { "X-Meridian-CSRF": token } : {};
}
