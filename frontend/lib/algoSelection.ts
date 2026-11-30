/**
 * Which algorithm this browser has picked (the /operator picker). A plain
 * cookie, readable by the page: it is a preference, not a credential — the
 * control plane still decides what the session may do. Pure: tests import it.
 */

export const ALGO_COOKIE = "meridian_algo";
const ONE_YEAR = 365 * 24 * 3600;

/** The ids the control plane gives (its slugify): letters, digits, "-" and "_". */
export function validAlgoId(id: string | null | undefined): id is string {
  return typeof id === "string" && /^[A-Za-z0-9_-]{1,80}$/.test(id);
}

/** The picked id from a `document.cookie` string, or null. */
export function readAlgoCookie(cookieHeader: string | null | undefined): string | null {
  for (const part of (cookieHeader ?? "").split(";")) {
    const eq = part.indexOf("=");
    if (eq < 0) continue;
    if (part.slice(0, eq).trim() !== ALGO_COOKIE) continue;
    let value = part.slice(eq + 1).trim();
    try {
      value = decodeURIComponent(value);
    } catch {
      return null;
    }
    return validAlgoId(value) ? value : null;
  }
  return null;
}

/** The `document.cookie` assignment that picks an algorithm. */
export function algoCookieString(id: string, secure: boolean): string {
  if (!validAlgoId(id)) throw new Error(`not an algorithm id: ${id}`);
  return `${ALGO_COOKIE}=${encodeURIComponent(id)}; Path=/; Max-Age=${ONE_YEAR}; SameSite=Strict${secure ? "; Secure" : ""}`;
}

/**
 * The algorithm to use: the picked one while it still exists; the only one
 * when there is exactly one (picked automatically); otherwise none — the
 * operator chooses on /operator.
 */
export function chooseAlgo(
  algos: readonly { id: string }[],
  picked: string | null,
): { id: string | null; auto: boolean } {
  if (picked && algos.some((a) => a.id === picked)) return { id: picked, auto: false };
  if (algos.length === 1) return { id: algos[0].id, auto: true };
  return { id: null, auto: false };
}

/** Browser-side: read the picked id. */
export function pickedAlgo(): string | null {
  if (typeof document === "undefined") return null;
  return readAlgoCookie(document.cookie);
}

/** Browser-side: remember a pick. */
export function pickAlgo(id: string): void {
  if (typeof document === "undefined") return;
  document.cookie = algoCookieString(id, window.location.protocol === "https:");
}
